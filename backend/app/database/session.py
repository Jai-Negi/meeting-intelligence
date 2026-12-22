from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database.models import Base

settings = get_settings()

# check_same_thread is only needed for SQLite, it is ignored by other
# database backends, so it is safe to always pass it here.
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {},
)

# How long a connection waits for another one to finish writing before giving up
SQLITE_BUSY_TIMEOUT_MS = 5000


def _configure_sqlite(dbapi_connection, connection_record) -> None:
    """Settings each new SQLite connection needs:
    - WAL lets the API read while the background job writes, instead of one waiting on the other.
    - busy_timeout waits a while for a lock instead of failing at once with "database is locked".
    - foreign_keys makes SQLite check that every child row belongs to an existing meeting
      (SQLite leaves this off unless asked). Rows already saved are not re-checked.
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


if settings.database_url.startswith("sqlite"):
    event.listen(engine, "connect", _configure_sqlite)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Creates all tables and indexes that do not exist yet.

    create_all only adds indexes along with a new table, so an index added to an existing table
    (such as the foreign key indexes) is created here on its own. Until there are migrations,
    this is how an existing database picks them up.
    """
    Base.metadata.create_all(bind=engine)
    for table in Base.metadata.sorted_tables:
        for index in table.indexes:
            index.create(bind=engine, checkfirst=True)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session and guarantees
    it gets closed after the request finishes, even if the request
    raises an exception.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
