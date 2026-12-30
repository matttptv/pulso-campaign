import json
from datetime import timedelta

from sqlalchemy import func, select

from app.core.db import engine, today
from app.models import Base, Campaign, Group, Invitation, Person
from app.services.mailer import link

QUESTIONS = [
    {"kind": "recommend", "text": "Recommend us?", "required": True, "options": []},
    {"kind": "scale", "text": "Workload is fair", "required": True, "options": []},
    {"kind": "choice", "text": "Where do you work?", "required": False, "options": ["Office", "Home"]},
    {"kind": "text", "text": "Anything else?", "required": False, "options": []},
]


def add_group(db, name: str, size: int) -> Group:
    group = Group(name=name)
    db.add(group)
    db.add_all(Person(name=f"{name} {i}", email=f"{name.lower()}{i}@test.local", groups=[group]) for i in range(size))
    db.commit()
    return group


def draft(groups, **changes) -> dict:
    return {"id": "", "title": "Team climate", "description": "How are we doing?", "language": "en", "anonymous": "1",
            "closes_on": (today() + timedelta(days=7)).isoformat(), "groups": [g.id for g in groups],
            "questions": json.dumps(QUESTIONS), "action": "review", **changes}


def launch(browser, db, groups, **changes) -> Campaign:
    page = browser.act("/campaigns/save", draft(groups, **changes))
    campaign_id = int(page.url.path.rsplit("/", 1)[1])
    assert "Campaign sent" in browser.act(f"/campaigns/{campaign_id}/send").text
    db.expire_all()
    return db.get(Campaign, campaign_id)


def paths(db, campaign, group: str | None = None) -> list[str]:
    query = select(Invitation).join(Person).where(Invitation.campaign_id == campaign.id).order_by(Person.id)
    if group:
        query = query.where(Invitation.group_name == group)
    return [link(i).removeprefix("http://testserver") for i in db.scalars(query)]


def answers(campaign, *values) -> dict:
    return {f"q{q.id}": v for q, v in zip(campaign.questions, values, strict=False)}


def exists(area: str) -> bool:
    with engine().connect() as connection:
        return connection.scalar(select(func.to_regnamespace(area))) is not None


def snapshot(db) -> dict[str, int]:
    return {table.name: db.scalar(select(func.count()).select_from(table)) for table in Base.metadata.sorted_tables}
