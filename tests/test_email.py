"""Sends through real SMTP to Mailpit (docker compose) and answers using the link inside the email."""

import json
import re
import socket
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from app.core.config import settings
from tests.helpers import add_group, answers, launch

API = "http://127.0.0.1:8025/api/v1"


def running() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", 8025)) == 0


def call(path: str, method: str = "GET", body: dict | None = None) -> dict:
    request = Request(  # noqa: S310
        API + path, method=method, data=json.dumps(body).encode() if body else None,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:  # noqa: S310
        text = response.read().decode()
    return json.loads(text) if text.startswith("{") else {}


@pytest.mark.skipif(not running(), reason="Mailpit is not running")
def test_email_arrives_and_its_link_works(admin, visitor, db, monkeypatch):
    monkeypatch.setattr(settings(), "smtp_port", 1025)
    title = f"Opinião {uuid4().hex}"
    campaign = launch(admin, db, [add_group(db, "Sales", 5)], title=title, language="pt")
    inbox = call(f"/search?query={title.split()[1]}")["messages"]
    try:
        assert len(inbox) == 5 and inbox[0]["Subject"] == title
        message = call(f"/message/{inbox[0]['ID']}")
        assert "Responder à pesquisa" in message["HTML"] and "Suas respostas são anônimas" in message["Text"]
        link = re.search(r"http://testserver(/r/\S+)", message["Text"])[1]
        assert link in message["HTML"]
        assert "Obrigado!" in visitor.post(link, data=answers(campaign, 9, 4)).text
    finally:
        call("/messages", "DELETE", {"IDs": [message["ID"] for message in inbox]})
