from collections.abc import Mapping

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import today
from app.core.errors import Error
from app.core.security import digest
from app.models import Answer, Campaign, Invitation, Question, Response
from app.services.text import number

RANGES = {"recommend": range(11), "scale": range(1, 6)}


class Unavailable(Exception):
    """The link works but cannot be answered any more."""


def open_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == digest(token)))
    if not invitation or invitation.revoked:
        raise Error("This link is not valid.", 404)
    if invitation.responded:
        raise Unavailable("You already answered this survey. Thank you!")
    if invitation.campaign.status != "open":
        raise Unavailable("This survey is closed.")
    return invitation


def read_answer(question: Question, raw: str) -> Answer | None:
    raw = raw.replace("\x00", "").strip()
    if not raw:
        if question.required:
            raise Error("Answer all the required questions.")
        return None
    if question.kind == "text":
        if len(raw) > 2000:
            raise Error("Comments can have up to 2,000 characters.")
        return Answer(question_id=question.id, text=raw)
    value = number(raw) if raw != "0" else 0
    if question.kind == "choice":
        if value not in {option.id for option in question.options}:
            raise Error("Answer all the required questions.")
        return Answer(question_id=question.id, option_id=value)
    if value not in RANGES[question.kind] or (value == 0 and raw != "0"):
        raise Error("Answer all the required questions.")
    return Answer(question_id=question.id, number=value)


def submit(db: Session, invitation: Invitation, form: Mapping[str, object]) -> None:
    answers = [read_answer(q, str(form.get(f"q{q.id}", ""))) for q in invitation.campaign.questions]
    answers = [answer for answer in answers if answer]
    if not answers:
        raise Error("Answer at least one question.")
    status = db.scalar(select(Campaign.status).where(Campaign.id == invitation.campaign_id).with_for_update(read=True))
    claimed = db.execute(update(Invitation).where(Invitation.id == invitation.id, ~Invitation.responded,
                                                  ~Invitation.revoked).values(responded=True)).rowcount
    if status != "open" or not claimed:
        db.rollback()
        raise Unavailable("This survey is closed." if status != "open"
                          else "You already answered this survey. Thank you!")
    response = Response(campaign_id=invitation.campaign_id, group_name=invitation.group_name, answered_on=today(),
                        invitation_id=None if invitation.campaign.anonymous else invitation.id)
    db.add(response)
    db.flush()
    for answer in answers:
        answer.response_id = response.id
        db.add(answer)
    db.commit()


def language_of(db: Session, token: str) -> str:
    query = select(Campaign.language).join(Invitation).where(Invitation.token_hash == digest(token))
    return db.scalar(query) or "en"
