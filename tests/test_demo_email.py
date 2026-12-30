"""The hosted demo sends to real addresses only, through a web address instead of SMTP."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.db import open_session
from app.main import app
from app.models import Group, Person
from app.services import mailer
from tests.conftest import Browser
from tests.helpers import draft


@pytest.fixture
def inbox(monkeypatch):
    """A small web server in the place of the Gmail script. Like Google, it answers through a redirect."""
    received = []

    class Script(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(302)
            self.send_header("Location", "/" if "broken" in received[-1]["to"] else "/done")
            self.end_headers()

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"sent" if self.path == "/done" else b"<html>Error</html>")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Script)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings(), "mail_webhook", f"http://127.0.0.1:{server.server_port}/exec")
    mailer.demo_sent.clear()
    yield received
    server.shutdown()
    server.server_close()


def send(tour, *emails: str):
    with open_session(tour.area) as mine:
        group = mine.scalar(select(Group).where(Group.name == "Finance"))
        mine.add_all(Person(name="Real", email=email, groups=[group]) for email in emails)
        mine.commit()
        page = tour.act("/campaigns/save", draft([group], title="Opinião"))
    path = page.url.path
    assert "To receive this survey yourself" in page.text
    assert "The emails are on their way" in tour.act(f"{path}/send").text
    return path


def test_a_real_person_gets_the_email_and_answers(tour, inbox):
    path = send(tour, "real@mail.test")
    assert [mail["to"] for mail in inbox] == ["real@mail.test"], "fictional people must not get email"
    assert inbox[0]["subject"] == "Opinião"
    link = re.search(r"http://testserver(/r/visit_\S+)", inbox[0]["text"])[1]
    assert link in inbox[0]["html"] and "Opinião" in Browser(app).get(link).text
    tour.act(f"{path}/simulate")
    assert "Opinião" in Browser(app).get(link).text and "already" not in Browser(app).get(link).text, "keeps their turn"
    tour.act(f"{path}/remind")
    assert len(inbox) == 2 and "Reminder" in inbox[1]["subject"]


def test_failures_and_the_daily_limit(tour, inbox, monkeypatch):
    path = send(tour, "broken@mail.test")
    assert "Try missing emails again" in tour.get(path).text
    monkeypatch.setattr(mailer, "DEMO_LIMIT", 2)
    tour.act(f"{path}/retry")
    tour.act(f"{path}/retry")
    assert len(inbox) == 2 and "Try missing emails again" in tour.get(path).text
