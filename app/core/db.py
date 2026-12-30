from collections.abc import Iterator
from datetime import date, datetime
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import settings


@lru_cache
def engine() -> Engine:
    return create_engine(settings().database_url(), pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    with Session(engine(), expire_on_commit=False) as db:
        yield db


def today() -> date:
    return datetime.now(settings().tz).date()


def create_database() -> None:
    """Creates the configured database when it does not exist yet."""
    name = settings().database
    admin = create_engine(settings().database_url("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        if not connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}):
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
