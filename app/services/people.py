import csv
import io

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import Error
from app.models import Answer, Group, Invitation, Person, Response, person_groups
from app.services.text import clean, clean_email

PAGE = 20


def groups_with_totals(db: Session) -> list[tuple[Group, int]]:
    total = func.count(person_groups.c.person_id)
    rows = db.execute(select(Group, total).outerjoin(person_groups).group_by(Group.id).order_by(func.lower(Group.name)))
    return [(group, count) for group, count in rows]


def search(db: Session, text: str, group_id: int, page: int) -> tuple[list[Person], int, int, int]:
    """Returns the page of people, the total, the page number and the number of pages."""
    query = select(Person)
    if text:
        query = query.where(or_(Person.name.icontains(text, autoescape=True), Person.email.icontains(text, autoescape=True)))
    if group_id:
        query = query.where(Person.groups.any(Group.id == group_id))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    pages = max(1, -(-total // PAGE))
    page = min(max(1, page), pages)
    query = query.options(selectinload(Person.groups)).order_by(func.lower(Person.name), Person.id)
    return list(db.scalars(query.limit(PAGE).offset((page - 1) * PAGE))), total, page, pages


def save_group(db: Session, group_id: int, name: str) -> Group:
    group = db.get(Group, group_id) if group_id else Group()
    if not group:
        raise Error("Group not found.", 404)
    group.name = clean(name, "Name", 80)
    db.add(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Error("There is already a group with this name.") from None
    return group


def delete_group(db: Session, group_id: int) -> None:
    group = db.get(Group, group_id)
    if not group:
        raise Error("Group not found.", 404)
    db.delete(group)
    db.commit()


def save_person(db: Session, person_id: int, name: str, email: str, group_ids: list[int]) -> Person:
    person = db.get(Person, person_id) if person_id else Person()
    if not person:
        raise Error("Person not found.", 404)
    person.name, person.email = clean(name, "Name", 120), clean_email(email)
    person.groups = list(db.scalars(select(Group).where(Group.id.in_(group_ids)))) if group_ids else []
    db.add(person)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Error("This email is already registered.") from None
    return person


def delete_person(db: Session, person_id: int) -> None:
    """Erases the person. Their scores stay as numbers without a name; their comments are erased."""
    person = db.get(Person, person_id)
    if not person:
        raise Error("Person not found.", 404)
    invitations = select(Invitation.id).where(Invitation.person_id == person_id)
    responses = select(Response.id).where(Response.invitation_id.in_(invitations))
    db.execute(update(Answer).where(Answer.response_id.in_(responses)).values(text=None))
    db.execute(update(Response).where(Response.invitation_id.in_(invitations)).values(invitation_id=None))
    db.execute(update(Invitation).where(Invitation.person_id == person_id).values(revoked=True, person_id=None))
    db.delete(person)
    db.commit()


def import_csv(db: Session, content: bytes) -> tuple[int, int]:
    """Adds or updates people from name, email and group columns. One bad line stops everything."""
    try:
        return _import(db, content)
    except (csv.Error, IntegrityError):
        db.rollback()
        raise Error("The file could not be read. Nothing was imported.") from None


def _import(db: Session, content: bytes) -> tuple[int, int]:
    if len(content) > 1_000_000:
        raise Error("The file can have up to 1 MB.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    header = text.split("\n", 1)[0]
    rows = csv.DictReader(io.StringIO(text, newline=""), delimiter=";" if header.count(";") > header.count(",") else ",")
    names = {(name or "").strip().lower(): name for name in rows.fieldnames or []}
    columns = [next((names[n] for n in options if n in names), None)
               for options in (("name", "nome"), ("email", "e-mail"), ("group", "grupo"))]
    if None in columns[:2]:
        raise Error("The file needs the columns name and email. The column group is optional.")
    groups = {group.name.lower(): group for group in db.scalars(select(Group))}
    people = {person.email: person for person in db.scalars(select(Person).options(selectinload(Person.groups)))}
    created = updated = 0
    seen: set[str] = set()
    try:
        for line, row in enumerate(rows, start=2):
            values = [str(row.get(column) or "").strip() if column else "" for column in columns]
            if not any(values):
                continue
            try:
                name, email = clean(values[0], "Name", 120), clean_email(values[1])
                group_name = clean(values[2], "Group", 80) if values[2] else ""
            except Error as error:
                raise Error("Line {line} of the file has a problem. Nothing was imported.", line=line) from error
            person = people.get(email)
            if not person:
                person = people[email] = Person(email=email)
                db.add(person)
                created += 1
            elif email not in seen:
                updated += 1
            seen.add(email)
            person.name = name
            if group_name:
                group = groups.setdefault(group_name.lower(), Group(name=group_name))
                if group not in person.groups:
                    person.groups.append(group)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return created, updated
