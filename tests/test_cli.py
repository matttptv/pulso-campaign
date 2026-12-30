import socket

import pytest

from app import cli
from app.core.config import Settings


def test_busy_port_is_explained():
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        with pytest.raises(SystemExit, match="already in use"):
            cli.check_port(f"http://localhost:{port}")
    assert cli.check_port(f"http://localhost:{port}") == port


def test_short_password_only_asks_for_the_password_again(monkeypatch):
    typed = iter(["short", "long enough 1"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: next(typed))
    assert cli.ask_password() == "long enough 1"


def test_only_the_demo_uses_the_hosted_database():
    address = "postgresql://user:p%40ss@host.example/base?sslmode=require"
    assert "host.example" not in Settings(DATABASE_URL=address, demo_mode=False).database_url()
    hosted = Settings(DATABASE_URL=address, demo_mode=True)
    assert hosted.database_url() == "postgresql+psycopg://user:p%40ss@host.example/base?sslmode=require"
