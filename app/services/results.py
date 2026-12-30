import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import privacy, stats
from app.analytics.dataset import Dataset, Item
from app.analytics.privacy import OTHER, Released
from app.analytics.themes import theme_of
from app.core.errors import Error
from app.core.i18n import Translate, show_date
from app.models import Answer, Campaign, Invitation, Person, Response
from app.services.campaigns import participation


def visible(campaign: Campaign) -> bool:
    """Anonymous results wait for the end: watching a score move would reveal who just answered."""
    return campaign.status == "closed" or (campaign.status == "open" and not campaign.anonymous)


def load(db: Session, campaign: Campaign) -> Dataset:
    items = [Item(q.id, q.kind, q.text, {o.id: o.text for o in q.options}) for q in campaign.questions]
    people = db.execute(select(Response.id, Response.group_name, Person.name)
                        .outerjoin(Invitation, Invitation.id == Response.invitation_id)
                        .outerjoin(Person, Person.id == Invitation.person_id)
                        .where(Response.campaign_id == campaign.id).order_by(Response.id)).all()
    table = pd.DataFrame({"group": [row[1] for row in people], "person": [row[2] for row in people]},
                         index=[row[0] for row in people], dtype=object)
    names = {row[0]: (row[1], row[2]) for row in people}
    rows = db.execute(select(Answer.response_id, Answer.question_id, Answer.number, Answer.option_id, Answer.text)
                      .join(Response).where(Response.campaign_id == campaign.id).order_by(Answer.id)).all()
    values: dict[int, dict] = {item.id: {} for item in items}
    comments = []
    for response, question, number, option, text in rows:
        if text is not None:
            comments.append((response, question, *names[response], text))
        elif number is not None or option is not None:
            values[question][response] = number if number is not None else option
    for item in items:
        if item.kind != "text":
            table[item.id] = pd.Series(values[item.id], dtype=float).reindex(table.index)
    return Dataset(items, table, pd.DataFrame(comments, columns=["response", "question", "group", "person", "text"]))


def main_score(data: Dataset) -> tuple[pd.Series | None, int]:
    """The score that leads the page, and the top of its scale."""
    recommend, scales = data.of_kind("recommend"), data.of_kind("scale")
    if recommend:
        return data.table[recommend[0].id].dropna(), 10
    if scales:
        return data.table[[item.id for item in scales]].mean(axis=1).dropna(), 5
    return None, 0


def headline(scores: pd.Series, top: int) -> float | None:
    if scores.empty:
        return None
    return stats.nps(scores) if top == 10 else float(scores.mean())


def only(released: Released, group: str) -> Dataset:
    data = released.data
    if not group:
        return data
    table = data.table[data.table["group"] == group]
    return Dataset(data.items, table, data.comments[data.comments["response"].isin(table.index)])


def evolution(db: Session, campaign: Campaign, group: str, strict: bool, top: int) -> list[tuple[Campaign, float]]:
    series = db.scalars(select(Campaign).where(Campaign.series_id == campaign.series_id, Campaign.id != campaign.id,
                                               Campaign.status == "closed", Campaign.opened_on <= campaign.opened_on)
                        .order_by(Campaign.opened_on.desc(), Campaign.id.desc()).limit(7)).all()
    points = []
    for past in reversed(series):
        released = privacy.release(load(db, past), past.anonymous or strict)
        if not released.enough or (group and group not in released.groups):
            continue
        scores, past_top = main_score(only(released, group))
        if past_top == top and scores is not None and not scores.empty:
            points.append((past, headline(scores, top)))
    return points


def build(db: Session, campaign: Campaign, group_key: str, t: Translate, shared: bool = False) -> dict:
    """Everything the results page draws. Shared links follow the anonymous rules even in named campaigns."""
    if not visible(campaign):
        raise Error("Results appear after the campaign closes.", 409)
    strict = campaign.anonymous or shared
    raw = load(db, campaign)
    released = privacy.release(raw, strict)
    shown = lambda name: t("Other groups") if name == OTHER else name  # noqa: E731
    keys = {str(i): name for i, name in enumerate(released.groups)}
    if group_key and group_key not in keys:
        raise Error("This group has too few answers to show.", 404)
    group = keys.get(group_key, "")
    counts = participation(db, campaign)
    invited, answered = sum(c.invited for c in counts), sum(c.answered for c in counts)
    result = {
        "enough": released.enough, "left_out": released.left_out, "selected": group_key,
        "groups": [{"key": key, "name": shown(name), "answers": int((released.data.table["group"] == name).sum())}
                   for key, name in keys.items()],
        "locked": [c.name for c in counts if strict and c.answered < privacy.MINIMUM],
        "participation": {"invited": invited, "answered": answered, "daily": _daily(db, campaign, t)},
    }
    chosen = next((c for c in counts if c.name == group), None)
    if chosen:
        result["participation"].update(invited=chosen.invited, answered=chosen.answered)
    elif group == OTHER:
        small = [c for c in counts if c.answered < privacy.MINIMUM]
        result["participation"].update(invited=sum(c.invited for c in small), answered=sum(c.answered for c in small))
    if not released.enough:
        return result

    data = only(released, group)
    everyone, top = main_score(released.data)
    scores, _ = main_score(data)
    if scores is not None and not scores.empty:
        bottom = 0 if top == 10 else 1
        result["main"] = _main(data, scores, bottom, top)
        past = evolution(db, campaign, group, strict, top)
        result["main"]["over_time"] = [
            {"label": show_date(c.opened_on, t.language, year=False) + f" {c.opened_on:%y}", "value": round(value, 1)}
            for c, value in [*past, (campaign, headline(scores, top))]]
        result["attention"] = _attention(released.data, everyone, top, shown, t)
        scales = [item.id for item in data.of_kind("scale")]
        found = stats.drivers(data.table[scales], scores if top == 10 else None) if scales else []
        text = {item.id: item.text for item in data.items}
        result["drivers"] = [{"question": text[column], "value": round(value, 2)} for column, value in found]
    result["heatmap"] = _heatmap(released, shown)
    result["choices"] = [{"question": item.text, "options": [
        {"text": label, "count": int((data.table[item.id] == option).sum())} for option, label in item.options.items()]}
        for item in data.of_kind("choice")]
    result["comments"] = [] if strict and group else _comments(data, top, scores, strict)
    result["comments_hidden"] = bool(strict and group)
    return result


def _main(data: Dataset, scores: pd.Series, bottom: int, top: int) -> dict:
    recommend = top == 10
    value = headline(scores, top)
    margin = stats.nps_margin(scores) if recommend else stats.mean_margin(scores, bottom, top)
    mean = stats.mean_margin(scores, bottom, top)
    rounded = (scores + 1e-9).round() if not recommend else scores
    bands = scores.map(lambda s: privacy.band(s, top)).value_counts()
    return {
        "kind": "nps" if recommend else "mean", "value": round(value, 1), "margin": _round(margin),
        "question": data.of_kind("recommend")[0].text if recommend else "",
        "counts": [{"score": s, "count": int((rounded == s).sum()), "band": privacy.band(s, top)}
                   for s in range(bottom, top + 1)],
        "bands": {name: int(bands.get(name, 0)) for name in ("low", "middle", "high")},
        "n": len(scores), "mean": round(float(scores.mean()), 1), "mean_margin": _round(mean), "top": top,
        "median": round(float(scores.median()), 1), "spread": round(float(scores.std(ddof=1)), 1) if len(scores) > 1 else 0,
    }


def _round(margin: tuple[float, float] | None) -> list[float] | None:
    return [round(value, 1) for value in margin] if margin else None


def _daily(db: Session, campaign: Campaign, t: Translate) -> list[dict]:
    rows = dict(db.execute(select(Response.answered_on, func.count()).where(Response.campaign_id == campaign.id)
                           .group_by(Response.answered_on)).all())
    if not rows:
        return []
    total, points = 0, []
    for day in pd.date_range(campaign.opened_on, max(rows)):
        total += rows.get(day.date(), 0)
        points.append({"label": show_date(day.date(), t.language, year=False), "value": total})
    return points


def _attention(data: Dataset, scores: pd.Series, top: int, shown, t: Translate) -> dict:
    gaps = stats.compare_groups(scores, data.table.loc[scores.index, "group"])
    if not gaps:
        return {"status": "single", "title": t("One group only"),
                "text": [t("Comparing groups needs at least two with enough answers.")]}
    gap = stats.needs_attention(gaps, top)
    if not gap:
        return {"status": "clear", "title": t("No group stands out"),
                "text": [t("The differences between groups are small, or could easily be chance.")]}
    times = max(1, round(gap.p * 1000))
    text = [t("It averages {mean}, against {others} for everyone else.", mean=f"{gap.mean:.1f}", others=f"{gap.others:.1f}"),
            t("If groups made no difference, a gap this big would appear in about {times} of 1,000 surveys.", times=times)]
    scales = data.of_kind("scale")
    means = data.table.loc[data.table["group"] == gap.group, [item.id for item in scales]].mean().dropna()
    if len(means):
        lowest = next(item for item in scales if item.id == means.idxmin())
        text.append(t("Its lowest topic is “{topic}”, with {mean} out of 5.", topic=lowest.text, mean=f"{means.min():.1f}"))
    return {"status": "alert", "title": t("{group} needs attention", group=shown(gap.group)), "text": text}


def _heatmap(released: Released, shown) -> dict:
    table = released.data.table
    rows = []
    for item in released.data.of_kind("scale"):
        means = table.groupby("group")[item.id].mean()
        rows.append({"question": item.text, "values": [
            None if pd.isna(means.get(name)) else round(float(means[name]), 1) for name in released.groups]})
    return {"groups": [shown(name) for name in released.groups], "rows": rows}


def _comments(data: Dataset, top: int, scores: pd.Series | None, strict: bool) -> list[dict]:
    listed = []
    for row in data.comments.head(500).itertuples():
        score = None if scores is None else scores.get(row.response)
        listed.append({"text": row.text, "theme": theme_of(row.text), "band": privacy.band(score, top),
                       "who": "" if strict else ", ".join(filter(None, (row.person, row.group)))})
    return listed
