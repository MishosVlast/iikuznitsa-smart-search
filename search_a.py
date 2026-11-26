"""Run the frozen lexical baseline against a local SQLite catalog."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path


WORDS = re.compile(r"\w+")


def tokens(text):
    return set(WORDS.findall(text.casefold()))


def search(db, query):
    query_tokens = tokens(query)
    if not query_tokens:
        return []

    matches = []
    for offer_id, name, url in db.execute(
        "SELECT id, name, url FROM offers WHERE available = 1"
    ):
        name_tokens = tokens(name or "")
        shared = len(query_tokens & name_tokens)
        if shared:
            rank = (-shared, len(name_tokens - query_tokens), int(offer_id))
            card = {"id": offer_id, "name": name, "url": url}
            matches.append((rank, card))

    matches.sort(key=lambda match: match[0])
    return [card for _, card in matches[:5]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("query")
    args = parser.parse_args()
    uri = args.catalog.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        result = {"query": args.query, "results": search(db, args.query)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
