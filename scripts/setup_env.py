"""Creates .env with random secrets. Never overwrites an existing file."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parent.parent
target = root / ".env"
if target.exists():
    print(".env already exists, nothing changed.")
else:
    text = (root / ".env.example").read_text(encoding="utf-8")
    text = text.replace("DB_PASSWORD=change-me", f"DB_PASSWORD={secrets.token_urlsafe(24)}")
    text = text.replace("change-me-to-a-long-random-value", secrets.token_urlsafe(48))
    target.write_text(text, encoding="utf-8")
    print(".env created.")
