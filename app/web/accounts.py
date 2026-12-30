from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import Error
from app.core.i18n import LANGUAGES, translator
from app.models import LoginSession, User
from app.services import accounts
from app.services.text import number
from app.web.deps import COOKIE, admin, back, cookie, editor, form_data, go, language, logged_in, render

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
    if accounts.find_session(db, request.cookies.get(COOKIE)):
        return go("/campaigns")
    return render(request, "login.html", email="")


@router.post("/login")
def log_in(request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    email = str(form.get("email", ""))
    address = request.client.host if request.client else ""
    try:
        token = accounts.log_in(db, email, str(form.get("password", "")), address)
    except Error as error:
        text = translator(language(request))(error.message)
        return render(request, "login.html", error.status, email=email, message=("error", text))
    response = go("/campaigns")
    cookie(response, COOKIE, token, int(accounts.SESSION_LIFE.total_seconds()))
    return response


@router.post("/demo")
def enter_demo(db: Session = Depends(get_db)):
    visitor = db.scalar(select(User).where(User.role == "visitor", User.active)) if settings().demo_mode else None
    if not visitor:
        raise Error("Page not found.", 404)
    response = go("/campaigns")
    cookie(response, COOKIE, accounts.start_session(db, visitor), int(accounts.SESSION_LIFE.total_seconds()))
    return response


@router.post("/logout")
def log_out(session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    accounts.log_out(db, session)
    response = go("/login")
    response.delete_cookie(COOKIE)
    return response


@router.get("/settings")
def settings_page(request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    users = db.scalars(select(User).where(User.role != "visitor").order_by(User.name)).all()
    return render(request, "settings.html", users=users if session.user.role == "admin" else [], page="settings")


@router.post("/settings/password")
def change_password(session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
                    db: Session = Depends(get_db)):
    accounts.change_password(db, session, str(form.get("current", "")), str(form.get("new", "")))
    return go("/settings", "Password changed. Other devices were signed out.")


@router.post("/settings/users")
def create_user(session: LoginSession = Depends(admin), form: FormData = Depends(form_data),
                db: Session = Depends(get_db)):
    accounts.create_user(db, form.get("name"), form.get("email"), str(form.get("password", "")), str(form.get("role")))
    return go("/settings", "User created.")


@router.post("/settings/users/{user_id}/active")
def set_active(user_id: str, session: LoginSession = Depends(admin), form: FormData = Depends(form_data),
               db: Session = Depends(get_db)):
    active = form.get("active") == "1"
    accounts.set_active(db, number(user_id), active, session.user)
    return go("/settings", "Account enabled." if active else "Account disabled.")
