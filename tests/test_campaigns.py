import json
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import today
from app.models import Answer, Campaign, Invitation, Person, Response
from app.services import mailer
from tests.helpers import QUESTIONS, add_group, answers, draft, launch, paths


class FakeServer:
    sent: list = []
    refuse: set = set()

    def send_message(self, message):
        if message["To"] in self.refuse:
            raise smtplib.SMTPRecipientsRefused({})
        self.sent.append(message)

    def quit(self):
        pass


@pytest.fixture(autouse=True)
def mail(monkeypatch):
    FakeServer.sent, FakeServer.refuse = [], set()
    monkeypatch.setattr(mailer, "connect", FakeServer)
    return FakeServer


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_draft_validation_keeps_what_was_typed(admin, db):
    group = add_group(db, "Sales", 2)
    bad = [
        ({"title": " "}, "Fill in: Title"),
        ({"closes_on": (today() - timedelta(days=1)).isoformat()}, "last day to answer must be"),
        ({"closes_on": "x"}, "Choose the last day"),
        ({"questions": "[]"}, "between 1 and 30"),
        ({"questions": "not json"}, "could not be read"),
        ({"questions": json.dumps([QUESTIONS[0], QUESTIONS[0]])}, "only one recommendation"),
        ({"questions": json.dumps([{**QUESTIONS[2], "options": ["Same", "same"]}])}, "2 to 10 different"),
        ({"questions": json.dumps([{**QUESTIONS[1], "text": ""}])}, "Question 1"),
    ]
    for change, message in bad:
        page = admin.act("/campaigns/save", draft([group], **change))
        assert page.status_code == 400 and message in page.text, message
        assert "How are we doing?" in page.text
    assert count(db, Campaign) == 0


def test_edit_review_and_lock_after_sending(admin, db):
    group = add_group(db, "Sales", 5)
    page = admin.act("/campaigns/save", draft([group], title="<script>x</script>"))
    assert "&lt;script&gt;x" in page.text and "<script>x" not in page.text
    campaign_id = int(page.url.path.rsplit("/", 1)[1])
    assert admin.get(f"/campaigns/{campaign_id}/preview").status_code == 200
    assert "Draft saved" in admin.act("/campaigns/save", draft([group], id=campaign_id, action="save")).text
    admin.act(f"/campaigns/{campaign_id}/send")
    assert "already sent" in admin.act(f"/campaigns/{campaign_id}/send").text
    assert admin.act("/campaigns/save", draft([group], id=campaign_id)).status_code == 409
    assert "Close the campaign before" in admin.act(f"/campaigns/{campaign_id}/delete").text


def test_sending_rules(admin, db):
    small = add_group(db, "Small", 4)
    page = admin.act("/campaigns/save", draft([small]))
    assert "at least 5 people" in admin.act(f"{page.url.path}/send").text
    page = admin.act("/campaigns/save", draft([]))
    assert "at least one group" in page.text


def test_person_in_two_groups_gets_one_email(admin, db, mail):
    first, second = add_group(db, "First", 5), add_group(db, "Second", 5)
    shared = db.scalar(select(Person).where(Person.email == "second0@test.local"))
    shared.groups.append(first)
    db.commit()
    campaign = launch(admin, db, [first, second])
    assert len(mail.sent) == 10
    groups = db.scalars(select(Invitation.group_name).where(Invitation.person_id == shared.id)).all()
    assert groups == ["First"]
    message = next(m for m in mail.sent if m["To"] == shared.email)
    assert "/r/" in message.get_body(("plain",)).get_content() and message["Subject"] == campaign.title


def test_failed_emails_can_be_retried(admin, db, mail):
    mail.refuse = {"sales1@test.local"}
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    assert "of 4 answered" in admin.get(f"/campaigns/{campaign.id}").text
    mail.refuse = set()
    admin.act(f"/campaigns/{campaign.id}/retry")
    assert "of 5 answered" in admin.get(f"/campaigns/{campaign.id}").text
    assert len(mail.sent) == 5


def test_reminder_only_to_who_is_missing_once_a_day(admin, visitor, db, mail):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    visitor.post(paths(db, campaign)[0], data=answers(campaign, 9, 4))
    mail.sent.clear()
    assert "Reminder sent" in admin.act(f"/campaigns/{campaign.id}/remind").text
    assert len(mail.sent) == 4 and mail.sent[0]["Subject"].startswith("Reminder")
    assert "already sent today" in admin.act(f"/campaigns/{campaign.id}/remind").text
    assert len(mail.sent) == 4


def test_answering(admin, visitor, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    link, other = paths(db, campaign)[:2]
    assert "Your answers are anonymous" in visitor.get(link).text
    for values in ((), ("11", 3), ("-1", 3), ("x", 3), (5, 0), (5, 6), (5, 3, 999)):
        assert visitor.post(link, data=answers(campaign, *values)).status_code == 400, values
    page = visitor.post(link, data=answers(campaign, "", 3, "", "keep this comment"))
    assert page.status_code == 400 and "keep this comment" in page.text
    assert count(db, Response) == 0
    option = campaign.questions[2].options[1].id
    assert "Thank you!" in visitor.post(link, data=answers(campaign, 0, 5, option, "Olá 'x'; --")).text
    assert "already answered" in visitor.get(link).text
    assert "already answered" in visitor.post(link, data=answers(campaign, 1, 1)).text
    assert count(db, Response) == 1 and count(db, Answer) == 4
    assert visitor.post(other, data=answers(campaign, 3, 3, "", "y" * 2001)).status_code == 400
    assert visitor.get("/r/unknown").status_code == 404


def test_two_answers_at_once_store_one(admin, visitor, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    link = paths(db, campaign)[0]
    with ThreadPoolExecutor(6) as pool:
        pages = list(pool.map(lambda _: visitor.post(link, data=answers(campaign, 8, 4)).text, range(6)))
    assert sum("Thank you!</h1>" in page and "already" not in page for page in pages) == 1
    assert count(db, Response) == 1


def test_anonymous_answers_have_no_link_to_the_person(admin, visitor, db):
    group = add_group(db, "Sales", 5)
    campaign = launch(admin, db, [group])
    visitor.post(paths(db, campaign)[0], data=answers(campaign, 8, 4))
    assert db.scalar(select(Response.invitation_id)) is None
    page = admin.get(f"/campaigns/{campaign.id}").text
    assert "sales0@test.local" not in page and "Copy link" not in page
    named = launch(admin, db, [group], anonymous="0")
    path = paths(db, named)[0]
    assert "saved with your name" in visitor.get(path).text
    visitor.post(path, data=answers(named, 8, 4))
    assert db.scalar(select(Response.invitation_id).where(Response.campaign_id == named.id))
    assert "sales0@test.local" in admin.get(f"/campaigns/{named.id}").text


def test_closing_refuses_new_answers(admin, visitor, db):
    group = add_group(db, "Sales", 5)
    campaign = launch(admin, db, [group])
    link = paths(db, campaign)[0]
    admin.act(f"/campaigns/{campaign.id}/close")
    assert "closed" in visitor.post(link, data=answers(campaign, 8, 4)).text
    assert "Only an open campaign" in admin.act(f"/campaigns/{campaign.id}/close").text
    late = launch(admin, db, [group])
    link = paths(db, late)[0]
    visitor.get(link)
    late.closes_on = today() - timedelta(days=1)
    db.commit()
    assert "closed" in visitor.post(link, data=answers(late, 8, 4)).text
    assert count(db, Response) == 0


def test_deleting_a_person_during_a_campaign(admin, visitor, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)], anonymous="0")
    answered, pending = paths(db, campaign)[:2]
    visitor.post(answered, data=answers(campaign, 8, 4, "", "my secret comment"))
    for name in ("Sales 0", "Sales 1"):
        admin.act("/people/delete", {"id": db.scalar(select(Person.id).where(Person.name == name))})
    assert visitor.get(pending).status_code == 404
    db.expire_all()
    assert db.scalar(select(Response.invitation_id)) is None
    assert not db.scalar(select(func.count()).where(Answer.text.is_not(None)))
    assert db.scalar(select(func.count()).where(Answer.number.is_not(None))) == 2
    assert "1 of 5 answered" in admin.get(f"/campaigns/{campaign.id}").text


def test_duplicate_stays_in_the_series_and_delete(admin, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    page = admin.act(f"/campaigns/{campaign.id}/duplicate")
    assert "Copy created" in page.text
    copy = db.scalar(select(Campaign).where(Campaign.id != campaign.id))
    assert copy.series_id == campaign.series_id and len(copy.questions) == 4 and copy.status == "draft"
    admin.act(f"/campaigns/{campaign.id}/close")
    admin.act(f"/campaigns/{campaign.id}/delete")
    assert count(db, Campaign) == 1 and count(db, Invitation) == 0


def test_portuguese_survey(admin, visitor, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)], language="pt")
    assert '<html lang="pt">' in visitor.get(paths(db, campaign)[0]).text


def test_list_and_search(admin, db):
    launch(admin, db, [add_group(db, "Sales", 5)])
    assert "0 of 5 answered" in admin.get("/campaigns").text
    assert "No campaign matches" in admin.get("/campaigns?q=%25").text
    assert admin.get("/campaigns/abc").status_code == 404
    assert admin.get("/campaigns/99999999999999").status_code == 404
