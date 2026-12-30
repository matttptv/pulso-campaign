import contextlib

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.core.area import LIFE, kind_of
from app.core.config import settings
from app.core.db import get_db, open_session
from app.core.errors import Error
from app.core.i18n import LANGUAGES, translator
from app.core.security import login_limiter
from app.models import LoginSession, User
from app.services import accounts, visits
from app.services.text import number
from app.web.deps import (
    COOKIE,
    admin,
    back,
    client_address,
    cookie,
    current_session,
    editor,
    form_data,
    go,
    language,
    logged_in,
    render,
)

router = APIRouter()


@router.get("/")
def home():
    return go("/campaigns")


@router.get("/lang/{code}")
def change_language(code: str, request: Request):
    response = go(back(request))
    if code in LANGUAGES:
        cookie(response, "lang", code, 31_536_000)
    return response


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    if current_session(request, db):
        return go("/campaigns")
    return render(request, "login.html", email="")


@router.post("/login")
def log_in(request: Request, form: FormData = Depends(form_data)):
    email = str(form.get("email", ""))
    address = client_address(request)
    try:
        area = visits.find_account(email) if settings().demo_mode else None
        with open_session(area) as db:
            token = accounts.log_in(db, email, str(form.get("password", "")), address)
    except Error as error:
        text = translator(language(request))(error.message)
        return render(request, "login.html", error.status, email=email, message=("error", text))
    response = go("/campaigns")
    cookie(response, COOKIE, f"{area}.{token}" if area else token, int(accounts.SESSION_LIFE.total_seconds()))
    return response


def demo_only() -> None:
    if not settings().demo_mode:
        raise Error("Page not found.", 404)


@router.get("/signup", dependencies=[Depends(demo_only)])
def signup_page(request: Request, db: Session = Depends(get_db)):
    if current_session(request, db):
        return go("/campaigns")
    return render(request, "login.html", signup=True, name="", email="")


@router.post("/signup", dependencies=[Depends(demo_only)])
def sign_up(request: Request, form: FormData = Depends(form_data)):
    """Whoever creates an account in the demo is the administrator of their own fictional company."""
    name, email = str(form.get("name", "")), str(form.get("email", ""))
    key = f"signup:{client_address(request)}"
    try:
        login_limiter.check(key)
        token = visits.create(accounts.new_user(name, email, str(form.get("password", "")), "admin"))
    except Error as error:
        text = translator(language(request))(error.message, **error.values)
        return render(request, "login.html", error.status, signup=True, name=name, email=email, message=("error", text))
    login_limiter.fail(key)
    response = go("/campaigns", "Account created. You are the administrator.")
    cookie(response, COOKIE, token, int(accounts.SESSION_LIFE.total_seconds()))
    return response


@router.post("/demo", dependencies=[Depends(demo_only)])
def enter_demo(request: Request):
    key = f"demo:{client_address(request)}"
    login_limiter.check(key)
    login_limiter.fail(key)
    response = go("/campaigns")
    cookie(response, COOKIE, visits.create(), LIFE["visit"])
    return response


@router.post("/logout")
def log_out(request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    accounts.log_out(db, session)
    if request.state.area and kind_of(request.state.area) == "visit":
        with contextlib.suppress(Error):  # still in use: it is erased when it expires
            visits.erase(request.state.area)
    response = go("/login")
    response.delete_cookie(COOKIE)
    return response


@router.get("/settings")
def settings_page(request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    users = db.scalars(select(User).where(User.role != "visitor").order_by(User.name)).all()
    return render(request, "settings.html", users=users if session.user.role == "admin" else [], page="settings")


@router.post("/settings/erase", dependencies=[Depends(demo_only)])
def erase_account(request: Request, session: LoginSession = Depends(admin), db: Session = Depends(get_db)):
    db.close()
    visits.erase(request.state.area)
    response = go("/login", "Account erased.")
    response.delete_cookie(COOKIE)
    return response


@router.post("/settings/password")
def change_password(session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
                    db: Session = Depends(get_db)):
    accounts.change_password(db, session, str(form.get("current", "")), str(form.get("new", "")))
    return go("/settings", "Password changed. Other devices were signed out.")


@router.post("/settings/users")
def create_user(session: LoginSession = Depends(admin), form: FormData = Depends(form_data),
                db: Session = Depends(get_db)):
    if settings().demo_mode and visits.find_account(str(form.get("email", "")), db):
        raise Error("This email already has an account.")
    accounts.create_user(db, form.get("name"), form.get("email"), str(form.get("password", "")), str(form.get("role")))
    return go("/settings", "User created.")


@router.post("/settings/users/{user_id}/active")
def set_active(user_id: str, session: LoginSession = Depends(admin), form: FormData = Depends(form_data),
               db: Session = Depends(get_db)):
    active = form.get("active") == "1"
    accounts.set_active(db, number(user_id), active, session.user)
    return go("/settings", "Account enabled." if active else "Account disabled.")
