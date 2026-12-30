import secrets
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Error
from app.core.security import check_password, digest, hash_password, login_limiter
from app.models import LoginSession, User, now
from app.services.text import clean, clean_email

SESSION_LIFE = timedelta(hours=12)


def log_in(db: Session, email: str, password: str, address: str) -> str:
    email = email.strip().lower()[:254]
    keys = (f"email:{email}", f"address:{address}")
    login_limiter.check(*keys)
    user = db.scalar(select(User).where(User.email == email, User.active, User.role != "visitor"))
    if not check_password(password[:200], user.password_hash if user else None):
        login_limiter.fail(*keys)
        raise Error("Email or password is wrong.", 401)
    login_limiter.clear(keys[0])
    return start_session(db, user)


def start_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
    db.add(LoginSession(token_hash=digest(token), user_id=user.id, csrf=secrets.token_urlsafe(32),
                        expires_at=now() + SESSION_LIFE))
    db.commit()
    return token


def find_session(db: Session, token: str | None) -> LoginSession | None:
    if not token:
        return None
    session = db.get(LoginSession, digest(token))
    return session if session and session.expires_at > now() and session.user.active else None


def log_out(db: Session, session: LoginSession) -> None:
    db.delete(session)
    db.commit()


def new_user(name: str, email: str, password: str, role: str) -> User:
    if role not in ("admin", "editor"):
        raise Error("Choose a role.")
    return User(name=clean(name, "Name", 120), email=clean_email(email), password_hash=hash_password(password), role=role)


def create_user(db: Session, name: str, email: str, password: str, role: str) -> User:
    user = new_user(name, email, password, role)
    if db.scalar(select(User.id).where(User.email == user.email)):
        raise Error("This email already has an account.")
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Error("This email already has an account.") from None
    return user


def set_active(db: Session, user_id: int, active: bool, by: User) -> None:
    user = db.get(User, user_id)
    if not user or user.role == "visitor":
        raise Error("User not found.", 404)
    if user.id == by.id:
        raise Error("You cannot disable your own account.")
    user.active = active
    if not active:
        db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.commit()


def change_password(db: Session, session: LoginSession, current: str, new: str) -> None:
    user = session.user
    key = f"password:{user.id}"
    login_limiter.check(key)
    if not check_password(current[:200], user.password_hash):
        login_limiter.fail(key)
        raise Error("The current password is wrong.")
    user.password_hash = hash_password(new)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id,
                                          LoginSession.token_hash != session.token_hash))
    db.commit()


def has_users(db: Session) -> bool:
    return bool(db.scalar(select(func.count()).select_from(User)))
