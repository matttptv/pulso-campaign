import re

from app.core.errors import Error

EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")


def clean(value: object, label: str, limit: int) -> str:
    # Half characters, possible inside JSON, cannot be saved.
    value = value.encode("utf-8", "ignore").decode() if isinstance(value, str) else ""
    text = " ".join(value.replace("\x00", "").split())
    if not text:
        raise Error("Fill in: {field}.", field=label)
    if len(text) > limit:
        raise Error("{field} can have up to {limit} characters.", field=label, limit=limit)
    return text


def clean_email(value: object) -> str:
    email = clean(value, "Email", 254).lower()
    if not EMAIL.fullmatch(email):
        raise Error("This email address is not valid: {email}", email=email)
    return email


def number(value: object) -> int:
    """Reads an id from a form. Anything else becomes 0, which no row has."""
    text = str(value)
    return int(text) if text.isascii() and text.isdigit() and len(text) < 10 else 0
