from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, String, Table, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


def now() -> datetime:
    return datetime.now(UTC)


def cascade(target: str) -> ForeignKey:
    return ForeignKey(target, ondelete="CASCADE")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('admin', 'editor', 'visitor')", name="user_role"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(cascade("users.id"), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship()


person_groups = Table(
    "person_groups",
    Base.metadata,
    Column("person_id", cascade("people.id"), primary_key=True),
    Column("group_id", cascade("groups.id"), primary_key=True, index=True),
)


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))


Index("groups_name", func.lower(Group.name), unique=True)


class Person(Base):
    __tablename__ = "people"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    groups: Mapped[list[Group]] = relationship(secondary=person_groups, order_by=Group.name)


class CampaignSeries(Base):
    """Campaigns copied from one another. Feeds the "over time" chart."""

    __tablename__ = "campaign_series"
    id: Mapped[int] = mapped_column(primary_key=True)


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (CheckConstraint("status IN ('draft', 'open', 'closed')", name="campaign_status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("campaign_series.id"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500))
    language: Mapped[str] = mapped_column(String(2), default="en")
    anonymous: Mapped[bool]
    status: Mapped[str] = mapped_column(String(10), default="draft")
    closes_on: Mapped[date]
    opened_on: Mapped[date | None]
    closed_on: Mapped[date | None]
    reminded_on: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    questions: Mapped[list["Question"]] = relationship(
        order_by="Question.position", cascade="all, delete-orphan", passive_deletes=True
    )
    groups: Mapped[list["CampaignGroup"]] = relationship(
        order_by="CampaignGroup.position", cascade="all, delete-orphan", passive_deletes=True
    )


class CampaignGroup(Base):
    __tablename__ = "campaign_groups"
    campaign_id: Mapped[int] = mapped_column(cascade("campaigns.id"), primary_key=True)
    group_id: Mapped[int] = mapped_column(cascade("groups.id"), primary_key=True)
    position: Mapped[int]
    group: Mapped[Group] = relationship()


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (CheckConstraint("kind IN ('recommend', 'scale', 'choice', 'text')", name="question_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(cascade("campaigns.id"), index=True)
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(String(300))
    required: Mapped[bool]
    options: Mapped[list["QuestionOption"]] = relationship(
        lazy="selectin", order_by="QuestionOption.position", cascade="all, delete-orphan", passive_deletes=True
    )


class QuestionOption(Base):
    __tablename__ = "question_options"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(cascade("questions.id"), index=True)
    position: Mapped[int]
    text: Mapped[str] = mapped_column(String(120))


class Invitation(Base):
    """The group name is copied, so later changes to groups never rewrite old results."""

    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("campaign_id", "person_id"),
        CheckConstraint("email_status IN ('pending', 'sent', 'failed')", name="invitation_status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    campaign_id: Mapped[int] = mapped_column(cascade("campaigns.id"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"), index=True)
    group_name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    email_status: Mapped[str] = mapped_column(String(10), default="pending")
    responded: Mapped[bool] = mapped_column(default=False)
    revoked: Mapped[bool] = mapped_column(default=False)
    campaign: Mapped[Campaign] = relationship()
    person: Mapped[Person | None] = relationship(passive_deletes=True)


class Response(Base):
    """In anonymous campaigns `invitation_id` stays empty: nothing links the answers to a person."""

    __tablename__ = "responses"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    campaign_id: Mapped[int] = mapped_column(cascade("campaigns.id"), index=True)
    invitation_id: Mapped[UUID | None] = mapped_column(ForeignKey("invitations.id", ondelete="SET NULL"), unique=True)
    group_name: Mapped[str] = mapped_column(String(80))
    answered_on: Mapped[date]


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("response_id", "question_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    response_id: Mapped[UUID] = mapped_column(cascade("responses.id"))
    question_id: Mapped[int] = mapped_column(cascade("questions.id"), index=True)
    number: Mapped[int | None]
    option_id: Mapped[int | None] = mapped_column(cascade("question_options.id"))
    text: Mapped[str | None] = mapped_column(String(2000))


class ShareLink(Base):
    __tablename__ = "share_links"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    campaign_id: Mapped[int] = mapped_column(cascade("campaigns.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked: Mapped[bool] = mapped_column(default=False)
