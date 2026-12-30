import json
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.db import today
from app.core.errors import Error
from app.core.i18n import LANGUAGES
from app.core.security import digest, link_token
from app.models import (
    Campaign,
    CampaignGroup,
    CampaignSeries,
    Group,
    Invitation,
    Person,
    Question,
    QuestionOption,
    person_groups,
)
from app.services.text import clean, number

PAGE = 20
MIN_ANONYMOUS = 5
KINDS = ("recommend", "scale", "choice", "text")


@dataclass
class GroupCount:
    name: str
    invited: int
    answered: int


def close_due(db: Session) -> None:
    """Closes every open campaign whose last day has passed."""
    db.execute(update(Campaign).where(Campaign.status == "open", Campaign.closes_on < today())
               .values(status="closed", closed_on=Campaign.closes_on))
    db.commit()


def find(db: Session, campaign_id: object, lock: bool = False) -> Campaign:
    campaign = db.get(Campaign, number(campaign_id), with_for_update=lock, populate_existing=lock)
    if not campaign:
        raise Error("Campaign not found.", 404)
    return campaign


delivered = or_(Invitation.email_status == "sent", Invitation.responded)


def search(db: Session, text: str, page: int) -> tuple[list[tuple[Campaign, int, int, int]], int, int]:
    """Rows of (campaign, invited, answered, number of questions), the page and the number of pages."""
    query = select(Campaign)
    if text:
        query = query.where(or_(Campaign.title.icontains(text, autoescape=True),
                                Campaign.description.icontains(text, autoescape=True)))
    pages = max(1, -(-db.scalar(select(func.count()).select_from(query.subquery())) // PAGE))
    page = min(max(1, page), pages)
    order = (func.coalesce(Campaign.opened_on, date.max).desc(), Campaign.id.desc())
    campaigns = db.scalars(query.options(selectinload(Campaign.questions)).order_by(*order)
                           .limit(PAGE).offset((page - 1) * PAGE)).all()
    counts = {row[0]: row[1:] for row in db.execute(
        select(Invitation.campaign_id, func.count().filter(delivered), func.count().filter(Invitation.responded))
        .where(Invitation.campaign_id.in_([c.id for c in campaigns])).group_by(Invitation.campaign_id))}
    return [(c, *counts.get(c.id, (0, 0)), len(c.questions)) for c in campaigns], page, pages


def participation(db: Session, campaign: Campaign) -> list[GroupCount]:
    rows = db.execute(
        select(Invitation.group_name, func.count().filter(delivered), func.count().filter(Invitation.responded))
        .where(Invitation.campaign_id == campaign.id).group_by(Invitation.group_name).order_by(Invitation.group_name))
    return [GroupCount(*row) for row in rows]


def read_questions(raw: object) -> list[dict]:
    """Validates the question list the builder sends as JSON."""
    try:
        items = json.loads(str(raw))
        items = [{"kind": i["kind"], "text": i["text"], "required": bool(i["required"]), "options": list(i["options"])}
                 for i in items]
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Error("The questions could not be read. Load the page again.") from None
    if not 1 <= len(items) <= 30:
        raise Error("Add between 1 and 30 questions.")
    for position, item in enumerate(items, start=1):
        if item["kind"] not in KINDS:
            raise Error("The questions could not be read. Load the page again.")
        item["text"] = clean(item["text"], f"{position}", 300)
        item["options"] = [clean(o, f"{position}", 120) for o in item["options"]] if item["kind"] == "choice" else []
        if item["kind"] == "choice" and (not 2 <= len(item["options"]) <= 10
                                         or len({o.lower() for o in item["options"]}) != len(item["options"])):
            raise Error("Question {position} needs 2 to 10 different options.", position=position)
        if item["kind"] == "text":
            item["required"] = False
    if sum(item["kind"] == "recommend" for item in items) > 1:
        raise Error("Use only one recommendation question.")
    return items


def save_draft(db: Session, campaign_id: int, form: dict) -> Campaign:
    campaign = find(db, campaign_id, lock=True) if campaign_id else Campaign(status="draft")
    if campaign.status != "draft":
        raise Error("This campaign was already sent, so it can no longer be edited.", 409)
    campaign.title = clean(form.get("title"), "Title", 100)
    campaign.description = clean(form.get("description"), "Description", 500)
    campaign.language = form["language"] if form.get("language") in LANGUAGES else "en"
    campaign.anonymous = form.get("anonymous") == "1"
    try:
        campaign.closes_on = date.fromisoformat(str(form.get("closes_on")))
    except ValueError:
        raise Error("Choose the last day to answer.") from None
    if not today() <= campaign.closes_on <= today() + timedelta(days=366):
        raise Error("The last day to answer must be between today and one year from now.")
    questions = read_questions(form.get("questions"))
    group_ids = list(dict.fromkeys(form.get("groups", [])))
    existing = set(db.scalars(select(Group.id).where(Group.id.in_(group_ids))))
    if not campaign_id:
        series = CampaignSeries()
        db.add(series)
        db.flush()
        campaign.series_id = series.id
    campaign.questions = []
    campaign.groups = []
    db.add(campaign)
    db.flush()
    _fill(campaign, questions, [g for g in group_ids if g in existing])
    db.commit()
    return campaign


def _fill(campaign: Campaign, questions: list[dict], group_ids: list[int]) -> None:
    campaign.questions = [
        Question(position=i, kind=q["kind"], text=q["text"], required=q["required"],
                 options=[QuestionOption(position=j, text=text) for j, text in enumerate(q["options"])])
        for i, q in enumerate(questions)
    ]
    campaign.groups = [CampaignGroup(group_id=g, position=i) for i, g in enumerate(group_ids)]


def as_draft(campaign: Campaign) -> dict:
    """The campaign in the shape the builder edits."""
    return {
        "id": campaign.id, "title": campaign.title, "description": campaign.description,
        "language": campaign.language, "anonymous": campaign.anonymous, "closes_on": campaign.closes_on.isoformat(),
        "groups": [g.group_id for g in campaign.groups],
        "questions": [{"kind": q.kind, "text": q.text, "required": q.required, "options": [o.text for o in q.options]}
                      for q in campaign.questions],
    }


def duplicate(db: Session, campaign_id: object) -> Campaign:
    source = find(db, campaign_id)
    draft = as_draft(source)
    copy = Campaign(series_id=source.series_id, title=source.title, description=source.description,
                    language=source.language, anonymous=source.anonymous, closes_on=today() + timedelta(days=14))
    _fill(copy, draft["questions"], draft["groups"])
    db.add(copy)
    db.commit()
    return copy


def recipients(db: Session, campaign: Campaign) -> list[tuple[Group, list[int]]]:
    """Each person appears once, in the first chosen group they belong to."""
    chosen, taken = [], set()
    for item in campaign.groups:
        people = db.scalars(select(Person.id).join(person_groups).where(person_groups.c.group_id == item.group_id)
                            .order_by(Person.id))
        mine = [person for person in people if person not in taken]
        taken.update(mine)
        chosen.append((item.group, mine))
    return chosen


def send(db: Session, campaign_id: object) -> Campaign:
    campaign = find(db, campaign_id, lock=True)
    if campaign.status != "draft":
        raise Error("This campaign was already sent.", 409)
    if campaign.closes_on < today():
        raise Error("The last day to answer has passed. Edit the campaign first.")
    if not campaign.questions:
        raise Error("Add between 1 and 30 questions.")
    chosen = recipients(db, campaign)
    total = sum(len(people) for _, people in chosen)
    if not total:
        raise Error("Choose at least one group with people in it.")
    if campaign.anonymous and total < MIN_ANONYMOUS:
        raise Error("An anonymous campaign needs at least 5 people.")
    for group, people in chosen:
        for person_id in people:
            identifier = uuid4()
            db.add(Invitation(id=identifier, campaign_id=campaign.id, person_id=person_id, group_name=group.name,
                              token_hash=digest(link_token("invitation", str(identifier)))))
    campaign.status, campaign.opened_on = "open", today()
    db.commit()
    return campaign


def close(db: Session, campaign_id: object) -> None:
    campaign = find(db, campaign_id, lock=True)
    if campaign.status != "open":
        raise Error("Only an open campaign can be closed.", 409)
    campaign.status, campaign.closed_on = "closed", today()
    db.commit()


def start_reminder(db: Session, campaign_id: object) -> Campaign:
    campaign = find(db, campaign_id, lock=True)
    if campaign.status != "open":
        raise Error("Only an open campaign can send reminders.", 409)
    if campaign.reminded_on == today():
        raise Error("A reminder was already sent today.")
    if not db.scalar(select(func.count()).select_from(Invitation).where(waiting(campaign.id))):
        raise Error("There is nobody left to remind.")
    campaign.reminded_on = today()
    db.commit()
    return campaign


def waiting(campaign_id: int):
    return and_(Invitation.campaign_id == campaign_id, Invitation.email_status == "sent",
                ~Invitation.responded, ~Invitation.revoked)


def retry(db: Session, campaign_id: object) -> Campaign:
    campaign = find(db, campaign_id, lock=True)
    if campaign.status != "open":
        raise Error("Only an open campaign can send emails.", 409)
    db.execute(update(Invitation).where(Invitation.campaign_id == campaign.id, Invitation.email_status == "failed")
               .values(email_status="pending"))
    db.commit()
    return campaign


def delete(db: Session, campaign_id: object) -> None:
    campaign = find(db, campaign_id, lock=True)
    if campaign.status == "open":
        raise Error("Close the campaign before deleting it.", 409)
    db.delete(campaign)
    db.commit()
