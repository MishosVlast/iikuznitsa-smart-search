"""Store the advisor's successive replies in the existing SQLite journal."""
from contextlib import closing
import sqlite3
from uuid import uuid4

DIALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS advisor_dialog_turns (
    id TEXT PRIMARY KEY,
    parent_id TEXT REFERENCES advisor_dialog_turns(id),
    text TEXT NOT NULL,
    UNIQUE (parent_id, text)
)
"""

MAX_REPLIES = 32


class DialogLimit(ValueError):
    """The customer can start a fresh search after a long conversation."""


DIALOG_HISTORY = """
WITH RECURSIVE history(id, parent_id, text, distance) AS (
    SELECT id, parent_id, text, 0 FROM advisor_dialog_turns WHERE id = ?
    UNION ALL
    SELECT turn.id, turn.parent_id, turn.text, history.distance + 1
    FROM history JOIN advisor_dialog_turns AS turn ON turn.id = history.parent_id
    WHERE history.distance < ?
)
SELECT text FROM history ORDER BY distance DESC
"""


def start_dialog(journal, query, replies):
    """Also import a conversation carried by the older form fields."""
    with closing(sqlite3.connect(journal)) as db, db:
        parent = None
        for line in (query, *replies):
            current = uuid4().hex
            db.execute("INSERT INTO advisor_dialog_turns VALUES (?, ?, ?)", (current, parent, line))
            parent = current
    return current


def read_dialog(journal, cursor, reply=None):
    """Continue from the displayed turn, without overwriting another tab's branch."""
    with closing(sqlite3.connect(journal)) as db, db:
        lines = [text for text, in db.execute(DIALOG_HISTORY, (cursor, MAX_REPLIES + 1))]
        if not lines:
            return None
        if len(lines) > MAX_REPLIES + 1 or (reply is not None and len(lines) > MAX_REPLIES):
            raise DialogLimit
        if reply is not None:
            db.execute("""
                INSERT INTO advisor_dialog_turns VALUES (?, ?, ?)
                ON CONFLICT(parent_id, text) DO NOTHING
            """, (uuid4().hex, cursor, reply))
            cursor, = db.execute(
                "SELECT id FROM advisor_dialog_turns WHERE parent_id = ? AND text = ?",
                (cursor, reply),
            ).fetchone()
            lines.append(reply)
    return {"dialog": cursor, "q": lines[0], "turns": lines[1:]}
