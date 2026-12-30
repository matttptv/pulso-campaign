"""People who try the demo can create an account and come back to it."""

from app.core.area import LIFE
from app.main import app
from app.services import visits
from tests.conftest import PASSWORD, Browser
from tests.helpers import exists, snapshot


def test_an_account_can_leave_and_come_back(tour, db):
    before = snapshot(db)
    mine = Browser(app).sign_up("aoife@example.com")
    mine.act("/people/groups/save", {"name": "Only mine"})
    mine.post("/logout")
    assert mine.get("/people").url.path == "/login"

    laptop = Browser(app).enter(" AOIFE@example.com")
    assert "Only mine" in laptop.get("/people").text and "Only mine" not in tour.get("/people").text
    wrong = Browser(app).post("/login", data={"email": "aoife@example.com", "password": "not-the-password"})
    assert wrong.status_code == 401 and "Email or password is wrong" in wrong.text
    assert Browser(app).post("/login", data={"email": "visitor@demo.example", "password": PASSWORD}).status_code == 401
    assert snapshot(db) == before, "accounts must not touch the original data"


def test_an_account_has_the_complete_system(tour):
    boss = Browser(app).sign_up("boss@example.com")
    assert "Administrator" in boss.get("/campaigns").text
    colleague = {"name": "Liam", "email": "liam@example.com", "password": PASSWORD, "role": "editor"}
    assert "User created" in boss.act("/settings/users", colleague).text
    liam = Browser(app).enter("liam@example.com")
    assert liam.area == boss.area and "Add user" not in liam.get("/settings").text
    assert "Password changed" in boss.act("/settings/password", {"current": PASSWORD, "new": "another-password"}).text

    other = Browser(app).sign_up("other@example.com")
    assert "liam@example.com" not in other.get("/settings").text
    assert "already has an account" in other.act("/settings/users", colleague).text
    assert "Only administrators" in liam.act("/settings/erase").text
    assert "Only administrators" in tour.act("/settings/erase").text


def test_sign_up_refuses_bad_data(tour, monkeypatch):
    Browser(app).sign_up("taken@example.com")
    good = {"name": "Aoife", "email": "new@example.com", "password": PASSWORD}
    for change, message in (({"email": "Taken@example.com"}, "already has an account"), ({"email": "nope"}, "email"),
                            ({"email": "visitor@demo.example"}, "already has an account"),
                            ({"password": "short"}, "at least 10"), ({"name": " "}, "Name")):
        page = Browser(app).post("/signup", data=good | change)
        assert page.status_code == 400 and message in page.text and 'action="/signup"' in page.text
    monkeypatch.setitem(visits.MAX_AREAS, "acct", 1)
    assert "No room for new accounts" in Browser(app).post("/signup", data=good).text


def test_accounts_end(tour, monkeypatch):
    first, second = Browser(app).sign_up("one@example.com"), Browser(app).sign_up("two@example.com")
    erased, old = first.area, second.area
    assert "Account erased" in first.act("/settings/erase").text and not exists(erased)
    assert Browser(app).post("/login", data={"email": "one@example.com", "password": PASSWORD}).status_code == 401
    monkeypatch.setitem(LIFE, "acct", -1)
    assert second.get("/campaigns").url.path == "/login"
    assert Browser(app).post("/login", data={"email": "two@example.com", "password": PASSWORD}).status_code == 401
    Browser(app).start_demo()
    assert not exists(old)
