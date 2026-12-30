"""Fills the demo database with a fictional company. Same seed, same company, every time."""

import secrets
from datetime import date, timedelta
from uuid import uuid4

import numpy as np
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import today
from app.core.errors import Error
from app.core.security import digest, hash_password, link_token
from app.models import (
    Answer,
    Base,
    Campaign,
    CampaignGroup,
    CampaignSeries,
    Group,
    Invitation,
    Person,
    Question,
    QuestionOption,
    Response,
    User,
)
from app.services.campaigns import find, waiting
from app.services.mailer import fictional

VISITOR = "visitor@demo.example"
MAX_AGE = timedelta(days=8)

FIRST = ["Aoife", "Ciarán", "Niamh", "Seán", "Orla", "Declan", "Saoirse", "Eoin", "Maeve", "Pádraig", "Róisín", "Conor", "Ana", "Bruno", "Carla", "Diego", "Marta", "Tomasz", "Elena", "Kofi", "Priya", "Liam", "Grace", "Omar", "Yuki", "Ingrid", "Pavel", "Chloe", "Hugo", "Zanele"]
LAST = ["Murphy", "Byrne", "Walsh", "O'Connor", "Doyle", "Kelly", "Santos", "Lima", "Costa", "Nowak", "Kowalska", "Mensah", "Patel", "Rossi", "Larsen", "Tanaka", "Novak", "Dubois", "Moreau", "Dlamini"]
STAFF = {"Sales": 24, "Operations": 26, "Support": 24, "Finance": 6}
TOPICS = ["Leadership listens to us", "My workload is fair", "I have the right tools", "Communication is clear",
          "I can grow here"]
BASE = {"Sales": [4.2, 3.9, 4.3, 4.0, 4.1], "Operations": [3.9, 3.8, 3.6, 3.8, 3.8],
        "Support": [3.7, 3.7, 3.7, 3.6, 3.5], "Finance": [4.0, 3.8, 4.2, 3.9, 3.7]}
SUPPORT_WORKLOAD = [0.0, 0.0, -0.3, -0.7, -1.5]
COMMENTS = {
    "low": ["Tickets doubled since the summer and the team is the same size.", "We work overtime almost every week now.",
            "I would like to know what my next step is after two years here.", "We hear about schedule changes too late.",
            "The pressure at the end of the month is not sustainable.", "My manager is rarely available for a talk.",
            "The ticket system freezes several times a day."],
    "middle": ["The new scanner helps, but it stops working most afternoons.", "More notice before meetings, please.",
               "Good colleagues. The salary could be reviewed.", "I would take a training course if we had one.",
               "Priorities change often, and we find out by email.", "Fine overall, a second monitor would help."],
    "high": ["My manager asks for our opinion before changing targets.", "The training budget made a real difference.",
             "Great team, we help each other.", "The new software saves me an hour a day.",
             "I was promoted this year and felt supported.", "Clear goals, and meetings that end on time."],
}
COMMENTS_PT = {
    "low": ["O trabalho aumentou e a equipe continua do mesmo tamanho.", "Os avisos chegam tarde demais.",
            "Falta treinamento para as novas tarefas.", "É difícil conseguir uma conversa com o gestor."],
    "middle": ["Bons colegas. O salário poderia ser revisto.", "No geral está bom, mas as prioridades mudam muito.",
               "Mais aviso antes das reuniões, por favor."],
    "high": ["Ótima equipe, todos se ajudam.", "As metas são claras.", "O treinamento deste ano fez diferença."],
}
CLIENT_COMMENTS = {
    "low": ["The delivery was a week late and nobody told us.", "It took three calls to solve a simple problem."],
    "middle": ["Good product, slow support on Mondays.", "The quality is fine. The invoice was confusing."],
    "high": ["Fast answers and friendly service.", "Exactly what we asked for, on time.", "The best supplier we have."],
}


def seed(db: Session) -> bool:
    """Returns False, touching nothing, when the database already has people in it.
    Demo data older than MAX_AGE is written again, so its dates never look abandoned."""
    if db.scalar(select(func.count()).select_from(Person)):
        newest = db.scalar(select(func.max(Campaign.opened_on)))
        only_visitor = db.scalars(select(User.email)).all() == [VISITOR]
        if not (settings().demo_mode and only_visitor and newest and newest < today() - MAX_AGE):
            return False
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
    rng = np.random.default_rng(2026)
    db.add(User(name="Visitor", email=VISITOR, role="visitor",
                password_hash=hash_password(secrets.token_urlsafe(32))))
    names = _names(rng)
    groups = {name: _group(db, name, size, names, "pulso-demo.example") for name, size in STAFF.items()}
    clients = _group(db, "Clients", 32, names, "client.example")
    newcomers = Group(name="New hires")
    for people in groups.values():
        for person in people[:3]:
            person.groups.append(newcomers)
    db.flush()

    series = CampaignSeries()
    for months, quarter in zip((12, 9, 6, 3, 0), range(5), strict=True):
        start = today() - timedelta(days=21 + round(months * 30.4))
        campaign = _campaign(db, series, "Team climate", "How it feels to work here, every three months.", start, 11,
                             [("recommend", "How likely are you to recommend working here?"),
                              *(("scale", topic) for topic in TOPICS), ("text", "What should we improve first?")], groups)
        base = {name: list(values) for name, values in BASE.items()}
        base["Support"][1] += SUPPORT_WORKLOAD[quarter]
        for name, people in groups.items():
            _answer(db, rng, campaign, name, people, base[name], 4 if name == "Finance" else None, COMMENTS)

    start = today() - timedelta(days=50)
    satisfaction = _campaign(db, CampaignSeries(), "Client satisfaction", "What our clients think of the last six months.",
                             start, 14, [("recommend", "How likely are you to recommend us to another company?"),
                                         ("scale", "Orders arrive on time"), ("scale", "Problems are solved quickly"),
                                         ("scale", "The price is fair"), ("choice", "How do you prefer to talk to us?"),
                                         ("text", "Anything we should know?")], {"Clients": clients}, anonymous=False)
    _answer(db, rng, satisfaction, "Clients", clients, [4.1, 3.6, 3.9], None, CLIENT_COMMENTS)

    arrivals = [person for people in groups.values() for person in people[:3]]
    onboarding = _campaign(db, CampaignSeries(), "Onboarding feedback", "Your first weeks with us.",
                           today() - timedelta(days=3), 14, [("scale", "I knew what to do in my first week"),
                                                             ("scale", "Someone helped when I had questions"),
                                                             ("text", "What was missing?")],
                           {"New hires": arrivals}, status="open", group_ids=[newcomers.id])
    _answer(db, rng, onboarding, "New hires", arrivals, [3.9, 4.2], 7, COMMENTS)
    _campaign(db, CampaignSeries(), "Office move", "Help us choose what matters in the new office.", None, 14,
              [("choice", "How many days would you come in?"), ("scale", "The new location works for me"),
               ("text", "What must the new office have?")], groups, status="draft")
    db.commit()
    return True


def _names(rng: np.random.Generator) -> list[tuple[str, str]]:
    pairs = [(first, last) for first in FIRST for last in LAST]
    return [pairs[i] for i in rng.permutation(len(pairs))]


def _group(db: Session, name: str, size: int, names: list[tuple[str, str]], domain: str) -> list[Person]:
    group, people = Group(name=name), []
    for _ in range(size):
        first, last = names.pop()
        handle = f"{first}.{last}".lower().translate(str.maketrans("áéíóúã'", "aeioua-"))
        people.append(Person(name=f"{first} {last}", email=f"{handle}@{domain}", groups=[group]))
    db.add_all(people)
    return people


OPTIONS = {"How do you prefer to talk to us?": ["Email", "Phone", "Chat", "In person"],
           "How many days would you come in?": ["None", "One or two", "Three or more"]}


def _campaign(db: Session, series: CampaignSeries, title: str, description: str, start: date | None, days: int,
              questions: list[tuple[str, str]], groups: dict[str, list[Person]], anonymous: bool = True,
              status: str = "closed", group_ids: list[int] | None = None) -> Campaign:
    db.add(series)
    db.flush()
    ids = group_ids or [people[0].groups[0].id for people in groups.values()]
    campaign = Campaign(
        series_id=series.id, title=title, description=description, anonymous=anonymous, status=status, opened_on=start,
        closes_on=(start or today()) + timedelta(days=days),
        closed_on=start + timedelta(days=days) if status == "closed" else None,
        questions=[Question(position=i, kind=kind, text=text, required=kind != "text", options=[
            QuestionOption(position=j, text=option) for j, option in enumerate(OPTIONS.get(text, []))])
            for i, (kind, text) in enumerate(questions)],
        groups=[CampaignGroup(group_id=group_id, position=i) for i, group_id in enumerate(ids)])
    db.add(campaign)
    db.flush()
    return campaign


def _answer(db: Session, rng: np.random.Generator, campaign: Campaign, group: str, people: list[Person],
            base: list[float], total: int | None, comments: dict[str, list[str]]) -> None:
    """Each person has a mood that shifts all their scores, so the topics move together as in real surveys."""
    order = rng.permutation(len(people))
    total = total or round(len(people) * rng.uniform(0.72, 0.86))
    length = ((campaign.closed_on or today()) - campaign.opened_on).days
    pools = {band: list(rng.permutation(texts)) for band, texts in comments.items()}
    scales = [q for q in campaign.questions if q.kind == "scale"]
    for rank, index in enumerate(order):
        identifier, answered = uuid4(), rank < total
        db.add(Invitation(id=identifier, campaign_id=campaign.id, person_id=people[index].id, group_name=group,
                          token_hash=digest(link_token("invitation", str(identifier))), email_status="sent",
                          responded=answered))
        if not answered:
            continue
        db.flush()
        mood = rng.normal(0, 0.5)
        scores = [int(np.clip(round(mean + mood + rng.normal(0, 0.7)), 1, 5)) for mean in base]
        weights = [0.2, 0.6, 0.15, 0.15, 0.45] if len(scores) == 5 else [1.55 / len(scores)] * len(scores)
        recommend = int(np.clip(round(2 + 0.98 * float(np.dot(weights, scores)) + rng.normal(0, 0.8)), 0, 10))
        day = campaign.opened_on + timedelta(days=min(length, int(abs(rng.normal(0, 3.5)))))
        response = Response(id=uuid4(), campaign_id=campaign.id, group_name=group, answered_on=day,
                            invitation_id=None if campaign.anonymous else identifier)
        db.add(response)
        db.flush()
        values = iter(scores)
        for question in campaign.questions:
            answer = Answer(response_id=response.id, question_id=question.id)
            if question.kind == "recommend":
                answer.number = recommend
            elif question.kind == "scale" and scales:
                answer.number = next(values)
            elif question.kind == "choice":
                answer.option_id = question.options[int(rng.integers(len(question.options)))].id
            else:
                pool = pools["low" if recommend < 7 else "middle" if recommend < 9 else "high"]
                if not pool or rng.random() > 0.25:
                    continue
                answer.text = str(pool.pop())
            db.add(answer)


def _missing(campaign: Campaign):
    """Who can be answered for. People who really got the email keep their own turn."""
    condition = waiting(campaign.id)
    return condition & fictional if settings().mail_webhook else condition


def one_per_group(db: Session, campaign: Campaign) -> list[Invitation]:
    """Someone who has not answered yet in each group, so a visitor can answer in their place."""
    return list(db.scalars(select(Invitation).where(_missing(campaign)).distinct(Invitation.group_name)
                           .order_by(Invitation.group_name, Invitation.id).limit(6)))


def fill(db: Session, campaign_id: object) -> int:
    """Invents answers for most of the people still missing, since the demo sends no email to anyone."""
    campaign = find(db, campaign_id, lock=True)
    if campaign.status != "open":
        raise Error("This survey is closed.", 409)
    missing = list(db.scalars(select(Invitation).where(_missing(campaign)).limit(500)))
    if not missing:
        raise Error("No fictional person is left to answer.")
    rng = np.random.default_rng()
    chosen = [missing[i] for i in rng.permutation(len(missing))[:max(5, round(len(missing) * 0.85))]]
    unhappy = str(rng.choice(sorted({invitation.group_name for invitation in missing})))
    comments = COMMENTS_PT if campaign.language == "pt" else COMMENTS
    answers = []
    for invitation in chosen:
        mood = rng.normal(-0.9 if invitation.group_name == unhappy else 0.2, 0.6)
        response = Response(id=uuid4(), campaign_id=campaign.id, group_name=invitation.group_name, answered_on=today(),
                            invitation_id=None if campaign.anonymous else invitation.id)
        db.add(response)
        for question in campaign.questions:
            if not question.required and rng.random() > (0.3 if question.kind == "text" else 0.85):
                continue
            answer = Answer(response_id=response.id, question_id=question.id)
            if question.kind == "recommend":
                answer.number = int(np.clip(round(7.8 + 1.7 * mood + rng.normal(0, 1)), 0, 10))
            elif question.kind == "scale":
                answer.number = int(np.clip(round(3.8 + mood + rng.normal(0, 0.7)), 1, 5))
            elif question.kind == "choice":
                answer.option_id = question.options[int(rng.integers(len(question.options)))].id
            else:
                answer.text = str(rng.choice(comments["low" if mood < -0.5 else "middle" if mood < 0.4 else "high"]))
            answers.append(answer)
    db.flush()
    db.add_all(answers)
    db.execute(update(Invitation).where(Invitation.id.in_([i.id for i in chosen])).values(responded=True))
    db.commit()
    return len(chosen)
