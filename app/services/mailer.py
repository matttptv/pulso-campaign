import contextlib
import json
import logging
import smtplib
import ssl
import time
from collections import defaultdict, deque
from email.message import EmailMessage
from html import escape
from http.client import HTTPException
from urllib.request import Request, urlopen

from sqlalchemy import select, true, update
from sqlalchemy.orm import object_session

from app.core.config import settings
from app.core.db import open_session
from app.core.i18n import show_date, translator
from app.models import Campaign, Invitation, Person
from app.services.campaigns import waiting
from app.services.links import address

log = logging.getLogger("pulso.mail")
DEMO_LIMIT = 30  # real emails a day for each demo visitor, so one person cannot use up the daily quota
demo_sent: dict[str, deque] = defaultdict(deque)
# The fictional people use .example, an ending that never has a real inbox.
fictional = Invitation.person.has(Person.email.endswith(".example"))


def link(invitation: Invitation) -> str:
    return address(object_session(invitation), "r", "invitation", invitation.id)


def compose(campaign: Campaign, invitation: Invitation, reminder: bool) -> EmailMessage:
    t = translator(campaign.language)
    person, url = invitation.person, link(invitation)
    day = show_date(campaign.closes_on, campaign.language)
    hello = t("Hello, {name}.", name=person.name)
    intro = (t("Your opinion is still missing in this survey.") if reminder
             else t("We would like to hear your opinion."))
    until = t("You can answer until {day}.", day=day)
    privacy = (t("Your answers are anonymous. Results for a group only appear when at least 5 people answer.")
               if campaign.anonymous else t("Your name is shown next to your answers."))
    message = EmailMessage()
    message["From"], message["To"] = settings().mail_from, person.email
    message["Subject"] = t("Reminder: {title}", title=campaign.title) if reminder else campaign.title
    message.set_content("\n\n".join([hello, intro, campaign.title, campaign.description, until, url, privacy]))
    message.add_alternative(f"""\
<div style="background:#f1f5fb;padding:32px 16px;font-family:Arial,sans-serif;color:#14213d;font-size:16px;line-height:1.5">
<div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #d5deeb;border-radius:12px;padding:28px">
<p style="margin:0 0 12px">{escape(hello)} {escape(intro)}</p>
<h1 style="font-size:24px;line-height:1.2;margin:0 0 8px">{escape(campaign.title)}</h1>
<p style="margin:0 0 22px;color:#4a5875">{escape(campaign.description)}</p>
<p style="margin:0 0 22px"><a href="{escape(url)}" style="background:#1746d1;color:#ffffff;text-decoration:none;\
font-weight:bold;padding:12px 22px;border-radius:8px;display:inline-block">{escape(t("Answer the survey"))}</a></p>
<p style="margin:0;color:#4a5875;font-size:14px">{escape(until)} {escape(privacy)}</p>
</div></div>""", subtype="html")
    return message


def connect() -> smtplib.SMTP:
    config = settings()
    server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=15)
    try:
        if config.smtp_tls:
            server.starttls(context=ssl.create_default_context())
        if config.smtp_user:
            server.login(config.smtp_user, config.smtp_password)
    except Exception:
        server.close()
        raise
    return server


class Outbox:
    """Keeps one connection for the whole batch and gives up after three connection failures in a row."""

    full = False

    def __init__(self) -> None:
        self.server: smtplib.SMTP | None = None
        self.failures = 0

    def send(self, message: EmailMessage) -> bool:
        if self.failures >= 3:
            return False
        try:
            self.server = self.server or connect()
            self.failures = 0
            self.server.send_message(message)
            return True
        except smtplib.SMTPRecipientsRefused:
            log.warning("The server refused one recipient")
        except (OSError, smtplib.SMTPException) as error:
            log.warning("Email not sent: %s", type(error).__name__)
            self.failures += self.server is None
            self.server = None
        return False

    def close(self) -> None:
        if self.server:
            with contextlib.suppress(OSError, smtplib.SMTPException):
                self.server.quit()


class Webhook:
    """Sends the demo's emails over HTTPS."""

    def __init__(self, area: str) -> None:
        self.recent = demo_sent[area]

    @property
    def full(self) -> bool:
        while self.recent and self.recent[0] < time.monotonic() - 86400:
            self.recent.popleft()
        return len(self.recent) >= DEMO_LIMIT

    def send(self, message: EmailMessage) -> bool:
        self.recent.append(time.monotonic())
        body = {"to": message["To"], "subject": message["Subject"],
                "text": message.get_body(("plain",)).get_content(), "html": message.get_body(("html",)).get_content()}
        request = Request(settings().mail_webhook, json.dumps(body).encode(),  # noqa: S310
                          {"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=30) as response:  # noqa: S310
                return response.read(100).strip() == b"sent"
        except (OSError, HTTPException) as error:
            log.warning("Email not sent: %s", type(error).__name__)
            return False

    def close(self) -> None:
        pass


def pretend(area: str | None, campaign_id: int) -> None:
    """Marks the invitations of fictional people as sent, or all of them when the demo cannot send."""
    who = fictional if settings().mail_webhook else true()
    with open_session(area) as db:
        db.execute(update(Invitation).where(Invitation.campaign_id == campaign_id, Invitation.email_status == "pending", who)
                   .values(email_status="sent").execution_options(synchronize_session=False))
        db.commit()


def deliver(campaign_id: int, reminder: bool = False, area: str | None = None) -> None:
    """Runs in the background. Each invitation is locked while it is sent, so two runs never send it twice."""
    condition = waiting(campaign_id) if reminder else (
        (Invitation.campaign_id == campaign_id) & (Invitation.email_status == "pending") & ~Invitation.revoked)
    if settings().demo_mode:
        if not settings().mail_webhook:
            return
        condition = condition & ~fictional
    outbox = Webhook(area) if settings().demo_mode else Outbox()
    with open_session(area) as db:
        for identifier in db.scalars(select(Invitation.id).where(condition)).all():
            if outbox.full:
                if not reminder:
                    db.execute(update(Invitation).where(condition).values(email_status="failed")
                               .execution_options(synchronize_session=False))
                    db.commit()
                break
            invitation = db.scalar(select(Invitation).where(Invitation.id == identifier, condition)
                                   .with_for_update(skip_locked=True))
            if invitation and invitation.person and invitation.campaign.status == "open":
                sent = outbox.send(compose(invitation.campaign, invitation, reminder))
                if not reminder:
                    invitation.email_status = "sent" if sent else "failed"
            db.commit()
    outbox.close()
