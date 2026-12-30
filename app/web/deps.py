import base64
import json
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import Error, LoginRequired
from app.core.i18n import LANGUAGES, show_date, translator
from app.models import LoginSession
from app.services import accounts, visits

HERE = Path(__file__).parent
# Cookies are shared between ports, so the demo needs its own name to run beside the real system.
COOKIE = "pulso_session_demo" if settings().demo_mode else "pulso_session"
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.trim_blocks = templates.env.lstrip_blocks = True


async def form_data(request: Request) -> FormData:
    return await request.form(max_files=1, max_fields=2000)


def current_session(request: Request, db: Session) -> LoginSession | None:
    if settings().demo_mode and not request.state.area:
        return None  # the original fictional data is only a mould: nobody works in it
    return accounts.find_session(db, request.cookies.get(COOKIE))


def logged_in(request: Request, db: Session = Depends(get_db)) -> LoginSession:
    session = current_session(request, db)
    if not session:
        raise LoginRequired
    request.state.session = session
    return session


def editor(request: Request, session: LoginSession = Depends(logged_in),
           form: FormData = Depends(form_data), db: Session = Depends(get_db)) -> LoginSession:
    """Every change goes through here: valid form token and an account that may write."""
    if not secrets.compare_digest(str(form.get("csrf", "")).encode(), session.csrf.encode()):
        raise Error("This page expired. Load it again and repeat.", 403)
    if request.state.area:
        visits.changing(db, request.state.area)
    return session


def admin(session: LoginSession = Depends(editor)) -> LoginSession:
    if session.user.role != "admin":
        raise Error("Only administrators can do this.", 403)
    return session


def client_address(request: Request) -> str:
    """On Render the visitor's address comes in a header that its network always overwrites."""
    seen = request.headers.get("cf-connecting-ip") if settings().hosted_database else None
    return seen or (request.client.host if request.client else "")


def language(request: Request) -> str:
    chosen = request.cookies.get("lang", "en")
    return chosen if chosen in LANGUAGES else "en"


def cookie(response: Response, name: str, value: str, age: int) -> None:
    response.set_cookie(name, value, max_age=age, httponly=True, samesite="lax",
                        secure=settings().base_url.startswith("https://"))


def flash(response: Response, message: str, kind: str = "ok", **values: Any) -> Response:
    data = base64.urlsafe_b64encode(json.dumps([kind, message, values]).encode()).decode()
    cookie(response, "flash", data, 60)
    return response


def go(path: str, message: str = "", **values: Any) -> Response:
    response = RedirectResponse(path, status_code=303)
    return flash(response, message, **values) if message else response


def back(request: Request, default: str = "/campaigns") -> str:
    """The page the person came from, if it is ours."""
    origin = urlsplit(request.headers.get("referer", ""))
    if origin.netloc != request.headers.get("host") or not origin.path.startswith("/") or origin.path.startswith("//"):
        return default
    return origin.path + (f"?{origin.query}" if origin.query else "")


def _read_flash(request: Request) -> tuple[str, str] | None:
    try:
        kind, message, values = json.loads(base64.urlsafe_b64decode(request.cookies["flash"]))
        translate = translator(language(request))
        return ("error" if kind == "error" else "ok"), translate(message, **values)
    except (KeyError, ValueError, TypeError, IndexError):
        return None


def render(request: Request, template: str, status: int = 200, lang: str | None = None, **context: Any) -> Response:
    lang = lang or language(request)
    message = context.pop("message", None) or _read_flash(request)
    session = getattr(request.state, "session", None)
    response = templates.TemplateResponse(request, template, {
        "t": translator(lang), "lang": lang, "session": session, "user": session.user if session else None,
        "demo": settings().demo_mode,
        "demo_emails": settings().demo_mode and bool(settings().mail_webhook), "message": message,
        "day": lambda value, year=True: show_date(value, lang, year), **context,
    }, status_code=status)
    if "flash" in request.cookies:
        response.delete_cookie("flash")
    return response
