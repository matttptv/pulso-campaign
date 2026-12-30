import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.i18n import translator
from app.models import Campaign, LoginSession
from app.services import export, results, sharing, visits
from app.services.campaigns import close_due, find
from app.services.text import number
from app.web.deps import editor, go, language, logged_in, render

router = APIRouter()
demo_results: dict[tuple, dict] = {}


@router.get("/results")
def latest(request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    """The menu opens the most recent campaign that has results to show."""
    close_due(db)
    ready = or_(Campaign.status == "closed", (Campaign.status == "open") & ~Campaign.anonymous)
    campaign = db.scalar(select(Campaign.id).where(ready).order_by(Campaign.opened_on.desc(), Campaign.id.desc()).limit(1))
    if campaign:
        return go(f"/campaigns/{campaign}/results")
    return render(request, "no_results.html", page="results")


@router.get("/campaigns/{campaign_id}/results")
def page(campaign_id: str, request: Request, session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    close_due(db)
    campaign = find(db, campaign_id)
    if not results.visible(campaign):
        return go(f"/campaigns/{campaign.id}")
    others = db.scalars(select(Campaign).where(or_(Campaign.status == "closed", (Campaign.status == "open")
                        & ~Campaign.anonymous)).order_by(Campaign.opened_on.desc(), Campaign.id.desc()).limit(100)).all()
    return render(request, "results.html", campaign=campaign, others=others, links=sharing.active(db, campaign),
                  data_url=f"/campaigns/{campaign.id}/results.json", page="results")


@router.get("/campaigns/{campaign_id}/results.json")
def data(campaign_id: str, request: Request, group: str = "", session: LoginSession = Depends(logged_in),
         db: Session = Depends(get_db)):
    campaign, lang = find(db, campaign_id), language(request)
    if not settings().demo_mode or campaign.status != "closed":
        return results.build(db, campaign, group, translator(lang))
    # Free hosting has little processing power. Copies nobody has changed yet share the same results.
    area = request.state.area
    version = visits.versions.setdefault(area, 1)
    key = (area if version else "", version, campaign.id, group, lang)
    if key not in demo_results:
        if len(demo_results) > 300:
            demo_results.clear()
        demo_results[key] = results.build(db, campaign, group, translator(lang))
    return demo_results[key]


@router.get("/campaigns/{campaign_id}/export.{kind}")
def download(campaign_id: str, kind: str, request: Request, session: LoginSession = Depends(logged_in),
             db: Session = Depends(get_db)):
    campaign, t = find(db, campaign_id), translator(language(request))
    sheets = export.tables(db, campaign, t)
    if kind == "xlsx":
        content, media = export.as_excel(sheets), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        kind, media = "csv", "text/csv; charset=utf-8"
        content = export.as_csv(sheets[t("Questions") if campaign.anonymous else t("Answers")])
    name = re.sub(r"[^a-z0-9]+", "-", campaign.title.lower()).strip("-") or "campaign"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{kind}"'})


@router.post("/campaigns/{campaign_id}/share")
def share(campaign_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    sharing.create(db, campaign_id)
    return go(f"/campaigns/{number(campaign_id)}/results", "Link created. Open “Share results” to copy it.")


@router.post("/campaigns/{campaign_id}/share/{link_id}/cancel")
def cancel(campaign_id: str, link_id: str, session: LoginSession = Depends(editor), db: Session = Depends(get_db)):
    sharing.cancel(db, campaign_id, link_id)
    return go(f"/campaigns/{number(campaign_id)}/results", "Link cancelled.")


@router.get("/s/{token}")
def shared_page(token: str, request: Request, db: Session = Depends(get_db)):
    campaign = sharing.open_link(db, token)
    return render(request, "shared.html", campaign=campaign, data_url=f"/s/{token}/results.json")


@router.get("/s/{token}/results.json")
def shared_data(token: str, request: Request, group: str = "", db: Session = Depends(get_db)):
    return results.build(db, sharing.open_link(db, token), group, translator(language(request)), shared=True)
