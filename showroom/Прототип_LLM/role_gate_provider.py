"""Budgeted, deduplicated experiments using validated protected representations."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from contextlib import closing

from private6_transport import identify
from private6_vectors import OUT as PREVIOUS_OUT
from scale300_live import complete

OUT = PREVIOUS_OUT.parent / "role_gate"
JOURNAL = OUT / "usage.sqlite"
CALL_LIMIT = 60
SHOWROOM_MAX_CALLS = 1000
RUB_RESERVE = 3
MAX_BYTES = 5800


def recorded(path, sha):
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='calls'").fetchone():
            return None
        row = db.execute("SELECT payload FROM calls WHERE sha=?", (sha,)).fetchone()
    return json.loads(row[0] or "{}") if row else None


def protected_request(doc, *, live=False):
    sha, system, body = identify(doc)
    old = recorded(PREVIOUS_OUT / "usage.sqlite", sha)
    if old is not None:
        return old, "prior_cache", sha
    return send_checked(system, body, sha, live)


def send_checked(system, body, sha, live, *, out=None, max_tokens=2250, call_limit=CALL_LIMIT):
    out = OUT if out is None else out
    journal = out / "usage.sqlite"
    if not 0 <= call_limit <= SHOWROOM_MAX_CALLS:
        raise ValueError("invalid call limit")
    if max_tokens!=2250 and not (2250<max_tokens<=3600 and len((system+body).encode())<=3300):
        raise ValueError("completion limit exceeds the per-call reserve")
    if hashlib.sha256((system + "\n" + body).encode()).hexdigest() != sha:
        raise ValueError("packet hash mismatch")
    if not live:
        existing = recorded(journal, sha)
        return (existing, "cache", sha) if existing is not None else ({}, "offline", sha)
    lockdir = out / "locks"
    lockdir.mkdir(exist_ok=True)
    with (lockdir / sha).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _send_unique(system, body, sha, journal, max_tokens, call_limit)


def _send_unique(system, body, sha, journal, max_tokens=2250, call_limit=CALL_LIMIT):
    existing = recorded(journal, sha)
    if existing is not None:
        return existing, "cache", sha
    if len((system + body).encode()) > MAX_BYTES:
        return {}, "size", sha
    with closing(sqlite3.connect(journal, timeout=30)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS calls(sha TEXT PRIMARY KEY, reserve INTEGER, packet TEXT, payload TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM calls WHERE sha=?", (sha,)).fetchone()
        if row:
            return json.loads(row[0] or "{}"), "cache", sha
        if db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] >= call_limit:
            return {}, "budget", sha
        db.execute("INSERT INTO calls VALUES(?,?,?,NULL)", (sha, RUB_RESERVE, body))
    try:
        credential_dir = os.environ.get("CREDENTIALS_DIRECTORY")
        if credential_dir:
            credentials = Path(credential_dir)
            token = (credentials / "model-key").read_text().strip()
            folder = (credentials / "model-folder").read_text().strip()
        else:
            token = subprocess.check_output(
                ["/usr/bin/security", "find-generic-password", "-s", "iikuznitsa-yandex-ai-studio", "-w"],
                stderr=subprocess.DEVNULL,
            ).decode().strip()
            folder = (OUT.parent / "folder-id").read_text().strip()
        payload = complete(system, body, token, folder, max_tokens=max_tokens)
        payload["max_tokens"]=max_tokens
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        payload = {"error": type(exc).__name__}
    with closing(sqlite3.connect(journal, timeout=30)) as db, db:
        db.execute("UPDATE calls SET payload=? WHERE sha=?", (json.dumps(payload), sha))
    return payload, "api", sha
