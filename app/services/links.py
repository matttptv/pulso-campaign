from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import link_token


def address(db: Session, page: str, purpose: str, identifier: object) -> str:
    """The public address of a survey ("r") or of shared results ("s")."""
    area = db.info.get("area")
    token = link_token(purpose, str(identifier))
    return f"{settings().base_url.rstrip('/')}/{page}/{f'{area}.' if area else ''}{token}"
