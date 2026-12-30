"""Strange data and many people at once must end in a clear message, never in an internal error."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import Invitation
from tests.conftest import PASSWORD
from tests.helpers import add_group, draft, launch

IDS = ("0", "-1", "99999999999", "abc", "%00", "²", "1.5")
PAGES = ("/campaigns/{}", "/campaigns/{}/edit", "/campaigns/{}/results", "/campaigns/{}/results.json",
         "/campaigns/{}/export.xlsx", "/campaigns?page={}", "/campaigns?q={}", "/people?page={}", "/people?group={}",
         "/r/{}", "/s/{}", "/s/{}/results.json")


def test_strange_addresses(admin):
    for page in PAGES:
        for value in IDS:
            assert admin.get(page.format(value)).status_code in (200, 404), (page, value)


@pytest.mark.parametrize("questions", [
    '[{"kind":"text","text":"half \\ud800 character","required":false,"options":[]}]',
    '[{"kind":"choice","text":"a","required":true,"options":["\\ud800","b"]}]', "[" * 100_000, "5", '{"a":1}', "NaN"])
def test_strange_questions(admin, db, questions):
    assert admin.act("/campaigns/save", draft([add_group(db, "Sales", 5)], questions=questions)).status_code in (200, 400)


@pytest.mark.parametrize("content", [
    b"name,email\n" + b"a" * 200_000 + b",a@b.co\n", b'name,email\n"a,b@c.co\n', b"\x00\x01", b"",
    "name,email,group\nA,a@b.co,\u0130zmir\nB,b@b.co,i\u0307zmir\n".encode(), "name,email\nA,a@b.co\n".encode("utf-16")])
def test_strange_files(admin, content):
    page = admin.post("/people/import", data={"csrf": admin.csrf}, files={"file": ("people.csv", content)})
    assert page.status_code == 200 and "Something went wrong" not in page.text


def test_strange_emails_do_not_stop_the_others(admin, db, monkeypatch):
    monkeypatch.setattr(settings(), "smtp_port", 1025)
    group = add_group(db, "Sales", 5)
    for email in ("a(b@x.test", "a..b@x.test", "[a@x.test", "a:b@x.test", "josé@x.test", "a@[1.2.3.4]"):
        admin.act("/people/save", {"id": "", "name": "Someone", "email": email, "groups": group.id})
    launch(admin, db, [group])
    assert "pending" not in db.scalars(select(Invitation.email_status)).all()


def test_double_click_on_new_user(admin):
    data = {"name": "Liam", "email": "liam@test.local", "password": PASSWORD, "role": "editor"}
    with ThreadPoolExecutor(6) as pool:
        pages = list(pool.map(lambda _: admin.act("/settings/users", data).status_code, range(6)))
    assert set(pages) == {200}


def test_many_changes_at_once(tour):
    """Each request must need a single database connection, or they end up waiting for one another."""
    with ThreadPoolExecutor(35) as pool:
        pages = list(pool.map(lambda i: tour.act("/people/groups/save", {"name": f"Group {i}"}).status_code, range(35)))
    assert set(pages) == {200}
