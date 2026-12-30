"""Each demo visitor works in an area: a PostgreSQL schema of their own, copied from the fictional data.
Quick visits use "visit_…" and people who create an account use "acct_…", which lasts longer.
The name travels in front of the cookie and of every link created there, as in "visit_….token"."""

import re
import secrets
import time

from app.core.config import settings

LIFE = {"visit": 3 * 3600, "acct": 7 * 86400}
NAME = re.compile(r"(visit|acct)_([0-9a-f]{8})_[0-9a-f]{16}")


def new_name(kind: str) -> str:
    return f"{kind}_{int(time.time()):08x}_{secrets.token_hex(8)}"


def kind_of(area: str) -> str:
    return area.partition("_")[0]


def age(area: str) -> float:
    return time.time() - int(NAME.fullmatch(area)[2], 16)


def expired(area: str) -> bool:
    return age(area) > LIFE[kind_of(area)]


def area_of(path: str, cookie: str | None) -> str | None:
    """Survey and shared links carry their own area, so they also open on another device."""
    if not settings().demo_mode:
        return None
    parts = path.split("/")
    token = parts[2] if len(parts) > 2 and parts[1] in ("r", "s") else cookie or ""
    name = token.partition(".")[0]
    return name if NAME.fullmatch(name) else None
