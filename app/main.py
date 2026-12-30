import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app.core.config import settings
from app.core.errors import Error, LoginRequired
from app.core.i18n import translator
from app.web import accounts, campaigns, people, public, results
from app.web.deps import HERE, back, flash, go, language, render

log = logging.getLogger("pulso")
MAX_BODY = 2_000_000
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

app = FastAPI(title="Pulso", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
for module in (accounts, campaigns, people, public, results):
    app.include_router(module.router)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return PlainTextResponse("Request from another site refused.", 403)
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            return PlainTextResponse("The data sent is too large.", 413)
    response = await call_next(request)
    response.headers.update(HEADERS)
    if not request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    if settings().base_url.startswith("https://"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.exception_handler(LoginRequired)
def login_required(request: Request, _: LoginRequired):
    return go("/login")


@app.exception_handler(Error)
def known_error(request: Request, error: Error):
    text = translator(language(request))(error.message, **error.values)
    if request.url.path.endswith(".json"):
        return JSONResponse({"error": text}, error.status)
    if request.method == "POST" and getattr(request.state, "session", None):
        return flash(go(back(request)), error.message, "error", **error.values)
    return render(request, "message.html", error.status, title=text)


@app.exception_handler(HTTPException)
def http_error(request: Request, error: HTTPException):
    known = {404: "Page not found.", 405: "Page not found."}
    return known_error(request, Error(known.get(error.status_code, "This request is not valid."), error.status_code))


@app.exception_handler(Exception)
def unexpected(request: Request, error: Exception):
    log.error("Unexpected error on %s", request.url.path, exc_info=error)
    return render(request, "message.html", 500, title=translator(language(request))("Something went wrong. Try again."))
