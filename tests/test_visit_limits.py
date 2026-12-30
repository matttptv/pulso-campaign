"""Temporary copies end, are limited in number and size, and never get in the way of other visitors."""

from sqlalchemy import text

from app.core.area import LIFE
from app.core.db import engine
from app.main import app
from app.services import visits
from tests.conftest import Browser
from tests.helpers import exists


def test_copies_end(tour, monkeypatch):
    other, area = Browser(app).start_demo(), tour.area
    assert "Sign out" not in tour.post("/logout").text and not exists(area)
    late = Browser(app)
    late.cookies.set("pulso_session", f"{area}.anything", domain="testserver.local", path="/")
    page = late.get("/campaigns")
    assert page.url.path == "/login" and "Your test copy has ended" in page.text
    assert tour.get(f"/r/{area}.anything").status_code == 404
    old = other.area
    monkeypatch.setitem(LIFE, "visit", -1)
    assert other.get("/campaigns").url.path == "/login"
    visits.create()
    assert not exists(old)


def test_copies_are_limited(tour, monkeypatch):
    monkeypatch.setitem(visits.MAX_AREAS, "visit", 1)
    assert "Too many people" in Browser(app).post("/demo").text
    monkeypatch.setitem(visits.BUSY_AFTER, "visit", -1)
    first = tour.area
    Browser(app).start_demo()
    assert not exists(first)


def test_a_full_copy_stops_growing(tour, monkeypatch):
    monkeypatch.setattr(visits, "MAX_BYTES", 1)
    assert "This test copy is full" in tour.act("/people/groups/save", {"name": "One more"}).text


def test_a_copy_in_use_does_not_block_anyone(tour, monkeypatch):
    other = Browser(app).start_demo()
    area = other.area
    with engine().connect() as busy:
        busy.execute(text(f'SELECT 1 FROM "{area}".people LIMIT 1 FOR UPDATE'))  # noqa: S608
        assert other.post("/logout").url.path == "/login" and exists(area)
        monkeypatch.setitem(LIFE, "visit", -1)
        visits.create()
        assert exists(area) and not exists(tour.area)
    visits.create()
    assert not exists(area)


def test_too_many_visits_from_one_place(tour):
    codes = [Browser(app).post("/demo", follow_redirects=False).status_code for _ in range(10)]
    assert codes == [303] * 9 + [429]
