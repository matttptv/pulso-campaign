"""python -m app.cli start    the real system, on port 8012
python -m app.cli demo     the demo with fictional data, on port 8011
python -m app.cli admin    creates another administrator"""

import getpass
import os
import socket
import sys
from pathlib import Path
from urllib.parse import urlsplit


def prepare() -> None:
    from alembic.command import upgrade
    from alembic.config import Config
    from sqlalchemy.exc import OperationalError

    from app.core.db import create_database

    try:
        create_database()
    except OperationalError:
        sys.exit("The database did not answer. Open Docker Desktop and run: docker compose up -d --wait")
    upgrade(Config(str(Path(__file__).resolve().parent.parent / "alembic.ini")), "head")


def check_port(url: str, chosen: int | None = None) -> int:
    port = chosen or urlsplit(url).port or 8012
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(f"Port {port} is already in use. If Pulso is already running, just open {url}\n"
                     "Otherwise choose another port in BASE_URL, in the .env file.")
    return port


def ask_password() -> str:
    while len(password := getpass.getpass("Password (10+ characters, hidden while you type): ")) < 10:
        print("Use a password with at least 10 characters.")
    return password


def create_admin() -> None:
    from sqlalchemy.orm import Session

    from app.core.db import engine
    from app.core.errors import Error
    from app.services.accounts import create_user

    print("Create an administrator.")
    while True:
        try:
            with Session(engine()) as db:
                create_user(db, input("Name: "), input("Email: "), ask_password(), "admin")
            return print("Administrator created.")
        except Error as error:
            print(error.message.format(**error.values))


def main() -> None:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command not in ("start", "demo", "admin"):
        sys.exit(__doc__)
    os.chdir(Path(__file__).resolve().parent.parent)
    if command == "demo":
        # Render sets PORT and RENDER_EXTERNAL_URL. On your computer the demo stays on localhost.
        os.environ.update(DEMO_MODE="true", BASE_URL=os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:8011"))
        os.environ.setdefault("HOST", "127.0.0.1")

    from app.core.config import settings

    port = check_port(settings().base_url, settings().port) if command != "admin" else 0
    prepare()

    import uvicorn
    from sqlalchemy.orm import Session

    from app.core.db import engine
    from app.services import accounts, demo

    with Session(engine()) as db:
        if settings().demo_mode:
            demo.seed(db)
        missing_admin = not settings().demo_mode and not accounts.has_users(db)
    if command == "admin" or missing_admin:
        create_admin()
    if command != "admin":
        url = settings().base_url
        print(f"Pulso is running at {url}  (Ctrl+C stops it)")
        uvicorn.run("app.main:app", host=settings().host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
