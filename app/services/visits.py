"""Creates, limits and erases the areas of demo visitors."""

from sqlalchemy import Connection, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateIndex, CreateTable

from app.core.area import NAME, age, expired, kind_of, new_name
from app.core.db import engine
from app.core.errors import Error
from app.models import Base, LoginSession, User
from app.services import accounts

MAX_BYTES = 6_000_000
MAX_AREAS = {"visit": 25, "acct": 50}
BUSY_AFTER = {"visit": 1800, "acct": 86400}  # when every place is taken, areas older than this give way to new ones

# Counts the changes in each area. Untouched areas are identical, so they can share calculated results.
versions: dict[str, int] = {}


def create(owner: User | None = None) -> str:
    """Copies the fictional data and returns the visitor's cookie. With an owner, the copy belongs to that account."""
    area = new_name("acct" if owner else "visit")
    with engine().begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(2026)"))
        if owner and _with_account(connection, owner.email):
            raise Error("This email already has an account.")
        _make_room(connection, kind_of(area))
        _run(connection, _copy_script(area))
        with Session(connection.execution_options(schema_translate_map={None: area})) as db:
            user = owner or db.scalar(select(User).where(User.role == "visitor"))
            db.add(user)
            try:
                db.flush()
            except IntegrityError:
                raise Error("This email already has an account.") from None
            token = accounts.start_session(db, user)
    versions[area] = 0
    return f"{area}.{token}"


def find_account(email: str, db: Session | None = None) -> str | None:
    """The area where this email can sign in. Inside a request, pass its session to use a single connection."""
    if not db:
        with Session(engine()) as own:
            return find_account(email, own)
    connection = db.connection()
    connection.execute(text("SELECT pg_advisory_xact_lock_shared(2026)"))  # nothing is erased while we look
    return _with_account(connection, email.strip().lower())


def erase(area: str) -> None:
    with engine().begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(2026)"))
        if not _drop(connection, area):
            raise Error("Something is still being sent or saved. Try again in a minute.", 409)


def changing(db: Session, area: str) -> None:
    """Called before every change."""
    versions[area] = versions.get(area, 1) + 1
    size = db.scalar(text("SELECT sum(pg_total_relation_size(oid)) FROM pg_class WHERE relkind = 'r' "
                          "AND relnamespace = to_regnamespace(:area)"), {"area": area})
    if (size or 0) > MAX_BYTES:
        raise Error("This test copy is full. Leave and start a new one.", 429)


def _areas(connection: Connection) -> list[str]:
    """Every area, oldest first."""
    names = connection.scalars(text("SELECT nspname FROM pg_namespace WHERE nspname ~ '^(visit|acct)_'"))
    return sorted((name for name in names if NAME.fullmatch(name)), key=age, reverse=True)


def _with_account(connection: Connection, email: str) -> str | None:
    areas = [area for area in _areas(connection) if kind_of(area) == "acct" and not expired(area)]
    if not areas:
        return None
    # The names come from the pattern above, so they are safe to write in the query.
    query = " UNION ALL ".join(f"SELECT '{a}' FROM \"{a}\".users WHERE email = :email AND role <> 'visitor'"  # noqa: S608
                               for a in areas)
    return connection.scalar(text(query), {"email": email})


def _make_room(connection: Connection, kind: str) -> None:
    areas = _areas(connection)
    old = [area for area in areas if expired(area)]
    alive = [area for area in areas if kind_of(area) == kind and area not in old]
    if len(alive) >= MAX_AREAS[kind]:
        if age(alive[0]) < BUSY_AFTER[kind]:
            if kind == "acct":
                raise Error("No room for new accounts today. You can still try it without an account.", 503)
            raise Error("Too many people are trying the demo right now. Try again in a few minutes.", 503)
        old.insert(0, alive[0])
    # A few at a time: erasing dozens at once can use up the locks the database allows.
    for area in old[:10]:
        _drop(connection, area)


def _drop(connection: Connection, area: str) -> bool:
    """Gives up on an area someone is still using. It is erased later, when it expires."""
    try:
        with connection.begin_nested():
            connection.execute(text("SET LOCAL lock_timeout = '2s'"))
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{area}" CASCADE'))
    except OperationalError:
        return False
    versions.pop(area, None)
    return True


def _copy_script(area: str) -> str:
    """One script, so a distant database is reached once instead of a hundred times."""
    dialect, script = postgresql.dialect(), [f'CREATE SCHEMA "{area}"', f'SET LOCAL search_path TO "{area}"']
    for table in Base.metadata.sorted_tables:
        script.append(str(CreateTable(table).compile(dialect=dialect)))
        script += [str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes]
        if table is LoginSession.__table__:
            continue
        columns = ", ".join(f'"{column.name}"' for column in table.columns)
        script.append(f'INSERT INTO "{table.name}" ({columns}) SELECT {columns} FROM public."{table.name}"')  # noqa: S608
        if table.autoincrement_column is not None:
            script.append(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), max(id)) FROM \"{table.name}\"")  # noqa: S608
    return ";\n".join(script)


def _run(connection: Connection, script: str) -> None:
    """Several statements at once need the driver itself: SQLAlchemy would prepare them as one."""
    with connection.connection.cursor() as cursor:
        cursor.execute(script)
