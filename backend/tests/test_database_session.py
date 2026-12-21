"""How each SQLite connection is set up."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database.models import ActionItem
from app.database.session import SQLITE_BUSY_TIMEOUT_MS, SessionLocal


def test_every_sqlite_connection_uses_wal_a_busy_timeout_and_foreign_keys(client):
    db = SessionLocal()
    try:
        assert db.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert db.execute(text("PRAGMA busy_timeout")).scalar() == SQLITE_BUSY_TIMEOUT_MS
        assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
    finally:
        db.close()


def test_a_row_for_a_meeting_that_does_not_exist_is_refused(client):
    db = SessionLocal()
    try:
        db.add(ActionItem(meeting_id="no-such-meeting", description="Send the deck"))
        with pytest.raises(IntegrityError):
            db.commit()
    finally:
        db.close()


# indexes

INDEXED = {
    "action_items": "meeting_id", "timeline_events": "meeting_id", "decisions": "meeting_id",
    "result_flags": "meeting_id", "transcript_segments": "transcript_id", "meetings": "created_at",
}


def _indexed_columns(table):
    from sqlalchemy import inspect

    from app.database.session import engine

    return {tuple(index["column_names"]) for index in inspect(engine).get_indexes(table)}


@pytest.mark.parametrize("table, column", INDEXED.items())
def test_foreign_keys_and_the_history_sort_column_are_indexed(client, table, column):
    assert (column,) in _indexed_columns(table)


def test_an_existing_database_without_the_indexes_gets_them_at_start_up(client):
    from app.database.session import engine, init_db

    with engine.begin() as connection:
        for table, column in INDEXED.items():
            connection.execute(text(f"DROP INDEX IF EXISTS ix_{table}_{column}"))
    assert all((column,) not in _indexed_columns(table) for table, column in INDEXED.items())

    init_db()
    init_db()  # running it again changes nothing

    assert all((column,) in _indexed_columns(table) for table, column in INDEXED.items())


@pytest.mark.parametrize("query", [
    "SELECT * FROM action_items WHERE meeting_id = 'x'",
    "SELECT * FROM transcript_segments WHERE transcript_id = 'x'",
    "SELECT * FROM meetings ORDER BY created_at DESC LIMIT 50",
])
def test_sqlite_uses_the_indexes_instead_of_reading_every_row(client, query):
    db = SessionLocal()
    try:
        plan = " ".join(row[-1] for row in db.execute(text(f"EXPLAIN QUERY PLAN {query}")))
    finally:
        db.close()

    assert "USING INDEX" in plan or "USING COVERING INDEX" in plan, plan
