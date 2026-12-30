from datetime import timedelta

import pytest
from sqlalchemy import delete, event, func, select

from app.core.config import settings
from app.core.db import engine, today
from app.models import Campaign, Person, User
from app.services import demo
from app.web.results import demo_results


@pytest.fixture
def tour(visitor, db, monkeypatch):
    monkeypatch.setattr(settings(), "demo_mode", True)
    demo_results.clear()
    assert demo.seed(db) and not demo.seed(db)
    page = visitor.post("/demo")
    assert "Demo with fictional data" in page.text
    return visitor


def test_every_page_opens(tour, db):
    for campaign in db.scalars(select(Campaign)):
        for path in ("", "/edit", "/preview", "/results"):
            assert tour.get(f"/campaigns/{campaign.id}{path}").status_code == 200
        ready = campaign.status == "closed"
        assert tour.get(f"/campaigns/{campaign.id}/results.json").status_code == (200 if ready else 409)
        if ready:
            for kind in ("xlsx", "csv"):
                assert tour.get(f"/campaigns/{campaign.id}/export.{kind}").status_code == 200
    for path in ("/people", "/settings", "/campaigns/new", "/results"):
        assert tour.get(path).status_code == 200


def test_the_story_is_there(tour, db):
    latest = db.scalar(select(Campaign).where(Campaign.title == "Team climate").order_by(Campaign.opened_on.desc()))
    page = tour.get(f"/campaigns/{latest.id}/results.json").json()
    assert page["attention"]["status"] == "alert" and "Support" in page["attention"]["title"]
    assert "My workload is fair" in page["attention"]["text"][2]
    assert page["locked"] == ["Finance"] and page["left_out"] == 4
    assert len(page["main"]["over_time"]) == 5 and len(page["comments"]) >= 6
    assert page["drivers"][0]["question"] == "My workload is fair"
    assert all(c.opened_on is None or c.opened_on <= today() for c in db.scalars(select(Campaign)))


def test_visitor_changes_nothing(tour, db):
    import re
    tour.csrf = re.search(r'name="csrf" value="([^"]+)"', tour.get("/settings").text)[1]
    before = db.scalar(select(func.count()).select_from(Person))
    for path in ("/people/delete", "/people/groups/delete", "/campaigns/1/delete", "/campaigns/1/share", "/campaigns/save",
                 "/settings/password", "/settings/users", "/people/import"):
        assert "read-only" in tour.act(path, {"id": 1}).text, path
    assert db.scalar(select(func.count()).select_from(Person)) == before


def test_language_switch(tour):
    page = tour.get("/lang/pt", headers={"referer": "http://testserver/people"})
    assert page.url.path == "/people" and "Adicionar pessoa" in page.text
    assert "Preencha" not in page.text
    assert tour.get("/lang/en", headers={"referer": "https://evil.test/x"}).url.path == "/campaigns"


def test_old_demo_data_is_renewed_but_real_data_never(tour, db, admin):
    later = today() + timedelta(days=30)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(demo, "today", lambda: later)
        assert not demo.seed(db), "a database with another account must be left alone"
        db.execute(delete(User).where(User.email != demo.VISITOR))
        db.commit()
        patch.setattr(settings(), "demo_mode", False)
        assert not demo.seed(db)
        patch.setattr(settings(), "demo_mode", True)
        assert demo.seed(db) and not demo.seed(db)
    assert db.scalar(select(func.max(Campaign.opened_on))) == later - timedelta(days=3)
    assert db.scalar(select(func.count()).select_from(User)) == 1


def test_results_read_all_options_at_once(tour, db):
    """One query for each question would make the page slow with a distant database."""
    campaign = db.scalars(select(Campaign).where(Campaign.status == "closed").order_by(Campaign.opened_on.desc())).first()
    queries = []

    def count(connection, cursor, statement, *_):
        queries.append(statement)

    event.listen(engine(), "before_cursor_execute", count)
    try:
        assert tour.get(f"/campaigns/{campaign.id}/results.json").status_code == 200
    finally:
        event.remove(engine(), "before_cursor_execute", count)
    assert 0 < len(queries) <= 30
