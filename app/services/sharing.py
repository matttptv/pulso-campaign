from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import Error
from app.core.security import digest, link_token
from app.models import Campaign, ShareLink, now
from app.services.campaigns import find

LIFE = timedelta(days=30)


def create(db: Session, campaign_id: object) -> None:
    campaign = find(db, campaign_id)
    if campaign.status != "closed":
        raise Error("Close the campaign before sharing its results.", 409)
    identifier = uuid4()
    db.add(ShareLink(id=identifier, campaign_id=campaign.id, token_hash=digest(link_token("share", str(identifier))),
                     expires_at=now() + LIFE))
    db.commit()


def active(db: Session, campaign: Campaign) -> list[tuple[ShareLink, str]]:
    links = db.scalars(select(ShareLink).where(ShareLink.campaign_id == campaign.id, ~ShareLink.revoked,
                                               ShareLink.expires_at > now()).order_by(ShareLink.expires_at))
    return [(item, f"{settings().base_url.rstrip('/')}/s/{link_token('share', str(item.id))}") for item in links]


def cancel(db: Session, campaign_id: object, link_id: str) -> None:
    campaign = find(db, campaign_id)
    try:
        item = db.get(ShareLink, UUID(link_id))
    except ValueError:
        item = None
    if not item or item.campaign_id != campaign.id:
        raise Error("This link is not valid.", 404)
    item.revoked = True
    db.commit()


def open_link(db: Session, token: str) -> Campaign:
    item = db.scalar(select(ShareLink).where(ShareLink.token_hash == digest(token), ~ShareLink.revoked,
                                             ShareLink.expires_at > now()))
    if not item:
        raise Error("This link has expired or was cancelled.", 404)
    return db.get(Campaign, item.campaign_id)
