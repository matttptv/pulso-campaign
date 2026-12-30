import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings
from app.core.errors import Error

_hasher = PasswordHasher()
_unknown_user = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    if not 10 <= len(password) <= 200:
        raise Error("Use a password with at least 10 characters.")
    return _hasher.hash(password)


def check_password(password: str, hashed: str | None) -> bool:
    """Takes the same time whether or not the user exists."""
    try:
        return _hasher.verify(hashed or _unknown_user, password) and hashed is not None
    except (VerificationError, InvalidHashError):
        return False


def digest(token: str) -> str:
    """In the demo, the visitor's area comes before a dot and is not part of the secret."""
    return hashlib.sha256(token.rpartition(".")[2].encode()).hexdigest()


def link_token(purpose: str, nonce: str) -> str:
    """Rebuilds a link token from its nonce, so the database only needs to keep the hash."""
    mac = hmac.new(settings().secret_key.encode(), f"{purpose}:{nonce}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


class LoginLimiter:
    """Blocks a key after too many failures. In memory: enough for the single process this app runs in."""

    def __init__(self, limit: int = 10, window: int = 900):
        self.limit, self.window = limit, window
        self.failures: dict[str, list[float]] = defaultdict(list)

    def _recent(self, key: str) -> list[float]:
        limit = time.monotonic() - self.window
        recent = [t for t in self.failures.get(key, []) if t > limit]
        if recent:
            self.failures[key] = recent
        else:
            self.failures.pop(key, None)
        return recent

    def check(self, *keys: str) -> None:
        if any(len(self._recent(key)) >= self.limit for key in keys):
            raise Error("Too many attempts. Try again in 15 minutes.", 429)

    def fail(self, *keys: str) -> None:
        if len(self.failures) > 10_000:
            for key in list(self.failures):
                self._recent(key)
        for key in keys:
            self.failures[key].append(time.monotonic())

    def clear(self, key: str) -> None:
        self.failures.pop(key, None)


login_limiter = LoginLimiter()
