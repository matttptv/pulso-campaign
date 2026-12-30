from collections.abc import Iterator
from datetime import date, datetime
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import settings


@lru_cache
def engine() -> Engine:
    # Hosted databases often sit behind a connection pooler, where prepared statements can fail.
    options = {"prepare_threshold": None} if settings().hosted_database else {}
    return create_engine(settings().database_url(), pool_pre_ping=True, connect_args=options)


def get_db() -> Iterator[Session]:
    with Session(engine(), expire_on_commit=False) as db:
        yield db


def today() -> date:
    return datetime.now(settings().tz).date()


def create_database() -> None:
    """Creates the configured database when it does not exist yet. A hosted one always exists."""
    if settings().hosted_database:
        return
    name = settings().database
    admin = create_engine(settings().database_url("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        if not connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}):
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
