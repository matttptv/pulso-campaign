import os
import re

os.environ.update(DB_NAME=f"pulso_test_{os.environ.get('SUITE', 'all')}", DEMO_MODE="false", DATABASE_URL="",
                  MAIL_WEBHOOK="",
                  SECRET_KEY="only-for-tests", BASE_URL="http://testserver", SMTP_HOST="127.0.0.1", SMTP_PORT="1",
                  SMTP_USER="", SMTP_PASSWORD="", SMTP_TLS="false")

import pytest
from alembic.command import upgrade
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import create_database, engine
from app.core.security import login_limiter
from app.main import app
from app.models import Base
from app.services import accounts, demo, visits
from app.web.results import demo_results

PASSWORD = "a-test-password"


class Browser(TestClient):
    """A test client that sends the form token by itself, like a real page would."""

    csrf = ""

    def act(self, path: str, data: dict | None = None, **options):
        options["headers"] = {"referer": "http://testserver/people", **options.get("headers", {})}
        return self.post(path, data={"csrf": self.csrf, **(data or {})}, **options)

    def start_demo(self) -> "Browser":
        assert "This copy is yours" in self.post("/demo").text
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', self.get("/campaigns/1").text)[1]
        return self

    @property
    def area(self) -> str:
        return self.cookies["pulso_session"].partition(".")[0]

    def sign_up(self, email: str) -> "Browser":
        page = self.post("/signup", data={"name": "Aoife", "email": email, "password": PASSWORD})
        assert "Account created" in page.text
        return self.enter_page()

    def enter(self, email: str = "admin@test.local") -> "Browser":
        assert self.post("/login", data={"email": email, "password": PASSWORD}).status_code == 200
        return self.enter_page()

    def enter_page(self) -> "Browser":
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', self.get("/settings").text)[1]
        return self


@pytest.fixture(scope="session", autouse=True)
def schema():
    create_database()
    with engine().begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean():
    login_limiter.failures.clear()
    with engine().begin() as connection:
        names = ", ".join(table.name for table in Base.metadata.sorted_tables)
        connection.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    with Session(engine(), expire_on_commit=False) as session:
        yield session


@pytest.fixture
def visitor():
    return Browser(app)


@pytest.fixture
def admin(db):
    accounts.create_user(db, "Admin", "admin@test.local", PASSWORD, "admin")
    return Browser(app).enter()


@pytest.fixture
def editor(admin, db):
    accounts.create_user(db, "Editor", "editor@test.local", PASSWORD, "editor")
    return Browser(app).enter("editor@test.local")


@pytest.fixture
def tour(visitor, db, monkeypatch):
    monkeypatch.setattr(settings(), "demo_mode", True)
    demo_results.clear()
    assert demo.seed(db) and not demo.seed(db)
    yield visitor.start_demo()
    with engine().begin() as connection:
        for area in visits._areas(connection):
            visits._drop(connection, area)
