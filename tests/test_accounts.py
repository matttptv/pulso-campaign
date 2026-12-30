from sqlalchemy import select

from app.models import LoginSession, User
from tests.conftest import PASSWORD, Browser


def test_private_pages_need_login(visitor):
    for path in ("/campaigns", "/people", "/settings"):
        assert visitor.get(path).url.path == "/login"


def test_login_cookie_and_password_are_protected(admin, visitor, db):
    response = visitor.post("/login", data={"email": "ADMIN@test.local", "password": PASSWORD}, follow_redirects=False)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert db.scalar(select(User.password_hash)).startswith("$argon2")
    assert visitor.cookies["pulso_session"] not in db.scalars(select(LoginSession.token_hash)).all()


def test_wrong_password_and_limit(admin, visitor):
    for _ in range(10):
        assert visitor.post("/login", data={"email": "admin@test.local", "password": "nope"}).status_code == 401
    assert visitor.post("/login", data={"email": "admin@test.local", "password": PASSWORD}).status_code == 429


def test_logout_ends_the_session(admin):
    token = admin.cookies["pulso_session"]
    admin.post("/logout")
    admin.cookies.set("pulso_session", token)
    assert admin.get("/people").url.path == "/login"


def test_forms_need_token_and_same_site(admin):
    assert "expired" in admin.act("/people/groups/save", {"csrf": "wrong", "name": "X"}).text
    assert admin.act("/people/groups/save", {"name": "X"}, headers={"origin": "https://evil.test"}).status_code == 403


def test_roles(editor, admin):
    data = {"name": "New", "email": "new@test.local", "password": PASSWORD, "role": "admin"}
    assert "Only administrators" in editor.act("/settings/users", data).text
    assert "Add user" not in editor.get("/settings").text
    assert "User created" in admin.act("/settings/users", data).text


def test_disabling_a_user_signs_them_out(editor, admin, db):
    user = db.scalar(select(User).where(User.role == "editor"))
    admin.act(f"/settings/users/{user.id}/active", {"active": "0"})
    assert editor.get("/people").url.path == "/login"
    me = db.scalar(select(User).where(User.role == "admin"))
    assert "cannot disable your own" in admin.act(f"/settings/users/{me.id}/active", {"active": "0"}).text


def test_changing_password_signs_out_other_devices(admin):
    from app.main import app
    other = Browser(app).enter()
    assert "current password is wrong" in admin.act("/settings/password", {"current": "x", "new": "another-password"}).text
    assert "at least 10" in admin.act("/settings/password", {"current": PASSWORD, "new": "short"}).text
    assert "Password changed" in admin.act("/settings/password", {"current": PASSWORD, "new": "another-password"}).text
    assert other.get("/people").url.path == "/login"
    assert admin.get("/people").url.path == "/people"


def test_errors_and_headers(admin, visitor):
    assert visitor.get("/nothing").status_code == 404
    assert "default-src 'self'" in visitor.get("/login").headers["content-security-policy"]
    assert visitor.post("/demo").status_code == visitor.get("/signup").status_code == 404
    assert visitor.post("/signup").status_code == 404
    assert visitor.post("/login", content=b"x" * 2_100_000).status_code == 413
