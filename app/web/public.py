from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import Error
from app.core.i18n import translator
from app.services import responses
from app.services.campaigns import close_due
from app.web.deps import form_data, render


def reachable(request: Request) -> None:
    """In the demo only visitors' copies can be answered, never the original data they are made from."""
    if settings().demo_mode and not request.state.area:
        raise Error("This link is not valid.", 404)


router = APIRouter(dependencies=[Depends(reachable)])


@router.get("/r/{token}")
def form(token: str, request: Request, db: Session = Depends(get_db)):
    close_due(db)
    try:
        campaign = responses.open_invitation(db, token).campaign
    except responses.Unavailable as reason:
        return ended(request, db, token, str(reason))
    return render(request, "survey.html", lang=campaign.language, campaign=campaign, values={}, preview=False)


@router.post("/r/{token}")
def submit(token: str, request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    close_due(db)
    try:
        invitation = responses.open_invitation(db, token)
        campaign = invitation.campaign
        responses.submit(db, invitation, form)
    except responses.Unavailable as reason:
        return ended(request, db, token, str(reason))
    except Error as error:
        if error.status == 404:
            raise
        t = translator(campaign.language)
        return render(request, "survey.html", 400, lang=campaign.language, campaign=campaign, values=dict(form),
                      preview=False, message=("error", t(error.message)))
    t = translator(campaign.language)
    return render(request, "message.html", lang=campaign.language, title=t("Thank you!"),
                  text=t("Your answers were saved. You can close this page."))


def ended(request: Request, db: Session, token: str, reason: str):
    language = responses.language_of(db, token)
    return render(request, "message.html", lang=language, title=translator(language)(reason))
