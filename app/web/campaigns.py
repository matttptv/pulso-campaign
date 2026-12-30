from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import FormData

from app.core.config import settings
from app.core.db import get_db, today
from app.core.errors import Error
from app.core.i18n import translator
from app.models import Invitation, LoginSession
from app.services import campaigns, demo, mailer, people
from app.services.text import number
from app.web.deps import editor, form_data, go, language, logged_in, render

router = APIRouter(prefix="/campaigns")


@router.get("")
def page(request: Request, q: str = "", page: str = "1", session: LoginSession = Depends(logged_in),
         db: Session = Depends(get_db)):
    campaigns.close_due(db)
    q = q.replace("\x00", "").strip()[:100]
    rows, current, pages = campaigns.search(db, q, number(page))
    link = lambda n: "/campaigns?" + urlencode({"q": q, "page": n})  # noqa: E731
    return render(request, "campaigns.html", rows=rows, q=q, current=current, pages=pages, link=link, page="campaigns")


def builder(request: Request, db: Session, draft: dict, status: int = 200, message=None):
    return render(request, "builder.html", status, draft=draft, message=message, page="campaigns",
                  groups=people.groups_with_totals(db), first=today(), last=today() + timedelta(days=366))


@router.get("/new")
def new(request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    t = translator(language(request))
    return builder(request, db, {
        "id": "", "title": "", "description": "", "language": t.language, "anonymous": True, "groups": [],
        "closes_on": (today() + timedelta(days=14)).isoformat(),
        "questions": [
            {"kind": "recommend", "text": t("How likely are you to recommend working here?"), "required": True,
             "options": []},
            {"kind": "scale", "text": "", "required": True, "options": []},
            {"kind": "text", "text": t("What should we improve first?"), "required": False, "options": []},
        ],
    })


@router.get("/{campaign_id}/edit")
def edit(campaign_id: str, request: Request, session: LoginSession = Depends(logged_in),
         db: Session = Depends(get_db)):
    campaign = campaigns.find(db, campaign_id)
    if campaign.status != "draft":
        return go(f"/campaigns/{campaign.id}")
    return builder(request, db, campaigns.as_draft(campaign))


@router.post("/save")
def save(request: Request, session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
         db: Session = Depends(get_db)):
    data = {**{k: v for k, v in form.items() if isinstance(v, str)}, "groups": [number(g) for g in form.getlist("groups")]}
    try:
        campaign = campaigns.save_draft(db, number(form.get("id")), data)
    except Error as error:
        db.rollback()
        t = translator(language(request))
        values = dict(error.values)
        if str(values.get("field", "")).isdigit():
            values["field"] = t("Question {position}", position=values["field"])
        try:
            questions = campaigns.json.loads(data.get("questions", "[]"))
        except (ValueError, RecursionError):
            questions = []
        questions = [q for q in questions if isinstance(q, dict)] if isinstance(questions, list) else []
        draft = {"id": data.get("id", ""), "title": data.get("title", ""), "description": data.get("description", ""),
                 "language": data.get("language"), "anonymous": data.get("anonymous") == "1", "groups": data["groups"],
                 "closes_on": data.get("closes_on", ""), "questions": questions}
        return builder(request, db, draft, error.status, ("error", t(error.message, **values)))
    if form.get("action") == "review":
        return go(f"/campaigns/{campaign.id}")
    return go(f"/campaigns/{campaign.id}/edit", "Draft saved.")


@router.get("/{campaign_id}")
def follow(campaign_id: str, request: Request, session: LoginSession = Depends(logged_in),
           db: Session = Depends(get_db)):
    campaigns.close_due(db)
    campaign = campaigns.find(db, campaign_id)
    if campaign.status == "draft":
        chosen = [(group, len(ids)) for group, ids in campaigns.recipients(db, campaign)]
        small = [group.name for group, size in chosen if 0 < size < campaigns.MIN_ANONYMOUS]
        return render(request, "review.html", campaign=campaign, chosen=chosen, page="campaigns",
                      total=sum(size for _, size in chosen), small=small if campaign.anonymous else [])
    states = dict(db.execute(select(Invitation.email_status, func.count()).where(
        Invitation.campaign_id == campaign.id).group_by(Invitation.email_status)).all())
    invitations = [] if campaign.anonymous else db.scalars(
        select(Invitation).where(Invitation.campaign_id == campaign.id).options(selectinload(Invitation.person))
        .order_by(Invitation.group_name, Invitation.id)).all()
    counts = campaigns.participation(db, campaign)
    try_links = demo.one_per_group(db, campaign) if settings().demo_mode and campaign.status == "open" else []
    return render(request, "follow.html", campaign=campaign, counts=counts, states=states, invitations=invitations,
                  invited=sum(c.invited for c in counts), answered=sum(c.answered for c in counts), today=today(),
                  mail_link=mailer.link, try_links=try_links, page="campaigns")


@router.get("/{campaign_id}/preview")
def preview(campaign_id: str, request: Request, session: LoginSession = Depends(logged_in),
            db: Session = Depends(get_db)):
    campaign = campaigns.find(db, campaign_id)
    return render(request, "survey.html", lang=campaign.language, campaign=campaign, values={}, preview=True)


@router.post("/{campaign_id}/send")
def send(campaign_id: str, tasks: BackgroundTasks, session: LoginSession = Depends(editor),
         db: Session = Depends(get_db)):
    campaign = campaigns.send(db, campaign_id)
    if settings().demo_mode:
        mailer.pretend(db.info["area"], campaign.id)
        if not settings().mail_webhook:
            return go(f"/campaigns/{campaign.id}", "Campaign opened. The demo sends no email: answer it from this page.")
    tasks.add_task(mailer.deliver, campaign.id, area=db.info["area"])
    return go(f"/campaigns/{campaign.id}", "Campaign sent. The emails are on their way.")


@router.post("/{campaign_id}/simulate")
def simulate(campaign_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    if not settings().demo_mode:
        raise Error("Page not found.", 404)
    count = demo.fill(db, campaign_id)
    return go(f"/campaigns/{number(campaign_id)}", "{count} fictional answers added.", count=count)


@router.post("/{campaign_id}/remind")
def remind(campaign_id: str, tasks: BackgroundTasks, session: LoginSession = Depends(editor),
           db: Session = Depends(get_db)):
    campaign = campaigns.start_reminder(db, campaign_id)
    tasks.add_task(mailer.deliver, campaign.id, True, area=db.info["area"])
    return go(f"/campaigns/{campaign.id}", "Reminder sent to everyone who has not answered.")


@router.post("/{campaign_id}/retry")
def retry(campaign_id: str, tasks: BackgroundTasks, session: LoginSession = Depends(editor),
          db: Session = Depends(get_db)):
    campaign = campaigns.retry(db, campaign_id)
    if settings().demo_mode:
        mailer.pretend(db.info["area"], campaign.id)
    tasks.add_task(mailer.deliver, campaign.id, area=db.info["area"])
    return go(f"/campaigns/{campaign.id}", "Trying the missing emails again.")


@router.post("/{campaign_id}/close")
def close(campaign_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    campaigns.close(db, campaign_id)
    return go(f"/campaigns/{number(campaign_id)}", "Campaign closed.")


@router.post("/{campaign_id}/duplicate")
def duplicate(campaign_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    copy = campaigns.duplicate(db, campaign_id)
    return go(f"/campaigns/{copy.id}/edit", "Copy created. Its results will appear next to the original ones.")


@router.post("/{campaign_id}/delete")
def delete(campaign_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    campaigns.delete(db, campaign_id)
    return go("/campaigns", "Campaign deleted.")
