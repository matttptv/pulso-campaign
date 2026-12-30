"""Each demo visitor works in a temporary copy."""

import re

import pytest
from sqlalchemy import func, select

from app.core.db import engine, open_session
from app.core.security import link_token
from app.main import app
from app.models import Answer, Base, Campaign, Group, Invitation, Response, User
from app.services import accounts, mailer, visits
from tests.conftest import Browser
from tests.helpers import draft


def exists(area: str) -> bool:
    with engine().connect() as connection:
        return connection.scalar(select(func.to_regnamespace(area))) is not None


def snapshot(db) -> dict[str, int]:
    return {table.name: db.scalar(select(func.count()).select_from(table)) for table in Base.metadata.sorted_tables}


def test_visitors_work_in_separate_copies(tour, db):
    other = Browser(app).start_demo()
    before = snapshot(db)
    tour.act("/people/groups/save", {"name": "Only mine"})
    for path in ("/campaigns/1/delete", "/campaigns/1/duplicate", "/campaigns/2/share"):
        tour.act(path)
    assert "Only mine" in tour.get("/people").text and "Only mine" not in other.get("/people").text
    assert tour.get("/campaigns/1").status_code == 404 and other.get("/campaigns/1/results").status_code == 200
    assert snapshot(db) == before, "the original data must stay as it was"


def test_a_visitor_goes_from_draft_to_results(tour, db, monkeypatch):
    monkeypatch.setattr(mailer, "connect", lambda: pytest.fail("the demo tried to send email"))
    with open_session(tour.area) as mine:
        groups = mine.scalars(select(Group).where(Group.name.in_(["Sales", "Support"]))).all()
    page = tour.act("/campaigns/save", draft(groups))
    path = page.url.path
    page = tour.act(f"{path}/send")
    assert "The demo sends no email" in page.text and "Someone from Sales" in page.text
    link = re.search(r'href="http://testserver(/r/visit_[^"]+)"', page.text)[1]

    phone = Browser(app)
    survey = phone.get(link)
    assert "Do not write personal data" in survey.text
    names = dict.fromkeys(re.findall(r'type="radio" name="(q\d+)" value="(\d+)"', survey.text))
    form = {name: value for name, value in names}
    assert "Thank you" in phone.post(link, data=form).text
    assert "already answered" in phone.get(link).text
    assert phone.get(link.replace(tour.area + ".", "")).status_code == 404

    assert "fictional answers added" in tour.act(f"{path}/simulate").text
    assert "Campaign closed" in tour.act(f"{path}/close").text
    result = tour.get(f"{path}/results.json").json()
    assert result["enough"] and result["participation"]["answered"] >= 30
    shared = re.search(r"http://testserver(/s/visit_[\w.-]+)", tour.act(f"{path}/share").text)[1]
    assert phone.get(shared).status_code == 200 and phone.get(f"{shared}/results.json").json()["main"]


def test_changed_copies_do_not_share_results(tour):
    other = Browser(app).start_demo()
    path = "/campaigns/5/results.json"
    before = tour.get(path).json()
    assert other.get(path).json() == before
    with open_session(tour.area) as mine:
        named = next(c.id for c in mine.scalars(select(Campaign)) if not c.anonymous)
    comments = len(tour.get(f"/campaigns/{named}/results.json").json()["comments"])
    with open_session(tour.area) as mine:
        wrote = mine.scalar(select(Invitation.person_id).join(Response, Response.invitation_id == Invitation.id)
                            .join(Answer).where(Answer.text.is_not(None), Invitation.campaign_id == named))
    assert wrote
    tour.act("/people/delete", {"id": wrote})
    assert len(tour.get(f"/campaigns/{named}/results.json").json()["comments"]) == comments - 1
    assert len(other.get(f"/campaigns/{named}/results.json").json()["comments"]) == comments


def test_copies_end(tour, monkeypatch):
    other, area = Browser(app).start_demo(), tour.area
    assert "Sign out" not in tour.post("/logout").text and not exists(area)
    late = Browser(app)
    late.cookies.set("pulso_session", f"{area}.anything", domain="testserver.local", path="/")
    page = late.get("/campaigns")
    assert page.url.path == "/login" and "Your test copy has ended" in page.text
    assert tour.get(f"/r/{area}.anything").status_code == 404
    old = other.area
    monkeypatch.setattr("app.core.area.LIFE", -1)
    assert other.get("/campaigns").url.path == "/login"
    monkeypatch.setattr(visits, "LIFE", -1)
    visits.create()
    assert not exists(old)


def test_copies_are_limited(tour, monkeypatch):
    monkeypatch.setattr(visits, "MAX_AREAS", 1)
    assert "Too many people" in Browser(app).post("/demo").text
    monkeypatch.setattr(visits, "BUSY_AFTER", -1)
    first = tour.area
    Browser(app).start_demo()
    assert not exists(first)


def test_a_full_copy_stops_growing(tour, monkeypatch):
    monkeypatch.setattr(visits, "MAX_BYTES", 1)
    assert "This test copy is full" in tour.act("/people/groups/save", {"name": "One more"}).text


def test_the_original_data_cannot_be_reached(tour, visitor, db):
    invitation = db.scalar(select(Invitation).join(Campaign).where(Campaign.status == "open", ~Invitation.responded))
    assert Browser(app).get(f"/r/{link_token('invitation', str(invitation.id))}").status_code == 404
    session = accounts.start_session(db, db.scalar(select(User)))
    outsider = Browser(app)
    outsider.cookies.set("pulso_session", session)
    assert outsider.get("/campaigns").url.path == "/login"
