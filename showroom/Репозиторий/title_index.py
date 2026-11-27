"""Build an optional title index for an immutable imported catalog snapshot."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from catalog_terms import HEAD_END, offer_words, sound_key, title_identity, title_parts


def build(db):
    db.execute("""
        CREATE TABLE title_anchors (
            n INTEGER, anchor TEXT, offer_id TEXT, PRIMARY KEY(n, anchor, offer_id)
        ) WITHOUT ROWID
    """)

    def anchors():
        rows = db.execute("SELECT id, name FROM offers WHERE available=1 AND name IS NOT NULL")
        for sku, name in rows:
            for text in (name, HEAD_END.split(name, maxsplit=1)[0]):
                parts = title_parts(text)
                if 1 <= len(parts) <= 64:
                    yield len(parts), parts[0], sku
                    yield len(parts), parts[-1], sku

    db.executemany("INSERT OR IGNORE INTO title_anchors VALUES (?, ?, ?)", anchors())

    db.execute("""CREATE TABLE offer_terms (
        word TEXT, offer_id TEXT, PRIMARY KEY(word, offer_id)
    ) WITHOUT ROWID""")
    rows = db.execute("SELECT id, name FROM offers WHERE available=1 AND name IS NOT NULL")
    db.executemany("INSERT INTO offer_terms VALUES (?, ?)",
                   ((word, sku) for sku, title in rows for word in offer_words(title)))

    db.execute("""CREATE TABLE identity_terms (
        word TEXT, offer_id TEXT, PRIMARY KEY(word, offer_id)
    ) WITHOUT ROWID""")
    rows = db.execute("SELECT id, name FROM offers WHERE available=1 AND name IS NOT NULL")
    db.executemany("INSERT INTO identity_terms VALUES (?, ?)",
                   ((word, sku) for sku, title in rows for word in title_identity(title)))

    db.execute("""CREATE TABLE phonetic_names (
        key TEXT, word TEXT, PRIMARY KEY(key, word)
    ) WITHOUT ROWID""")
    words = db.execute("SELECT DISTINCT word FROM identity_terms")
    db.executemany("INSERT OR IGNORE INTO phonetic_names VALUES (?, ?)",
                   ((sound_key(word), word) for word, in words if re.fullmatch("[a-z]{4,}", word)))


def detail_candidates(db, phrase, max_missing=1):
    fields = "SELECT id, name FROM offers WHERE available=1 AND name IS NOT NULL"
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='offer_terms' AND type='table'").fetchone()
    if not indexed:
        return db.execute(fields)
    terms = sorted(set(phrase))
    markers = ",".join("?" for _ in terms)
    lookup = f"""SELECT offer_id FROM offer_terms WHERE word IN ({markers})
                 GROUP BY offer_id HAVING count(*) >= ?"""
    return db.execute(f"{fields} AND id IN ({lookup})", (*terms, max(1, len(terms) - max_missing)))


def candidates(db, parts):
    fields = "SELECT id, group_id, name, url FROM offers WHERE available=1"
    indexed = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='title_anchors'"
    ).fetchone()
    if not indexed:
        return db.execute(fields + " AND name IS NOT NULL ORDER BY id")

    n = len(parts)
    if n == 1:
        lookup = "SELECT offer_id FROM title_anchors WHERE n IN (1, 2)"
        args = ()
    else:
        lookup = "SELECT offer_id FROM title_anchors WHERE n IN (?, ?, ?) AND anchor IN (?, ?)"
        args = (n - 1, n, n + 1, parts[0], parts[-1])
        if n == 2:
            # Neither separate word is an anchor for a one-word joined title.
            lookup += " UNION SELECT offer_id FROM title_anchors WHERE n=1"
    return db.execute(f"{fields} AND id IN ({lookup}) ORDER BY id", args)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(args.source.resolve().as_uri() + '?mode=ro', uri=True)) as src:
            with closing(sqlite3.connect(args.destination)) as dest:
                src.backup(dest)
                with dest:
                    # Rebuild derived indices in the destination copy only.
                    dest.execute("DROP TABLE IF EXISTS title_anchors")
                    dest.execute("DROP TABLE IF EXISTS offer_terms")
                    dest.execute("DROP TABLE IF EXISTS identity_terms")
                    dest.execute("DROP TABLE IF EXISTS phonetic_names")
                    build(dest)
    except BaseException:
        args.destination.unlink(missing_ok=True)
        raise
