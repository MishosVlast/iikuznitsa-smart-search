"""Import one YML feed into a new local SQLite catalog."""

import argparse
import json
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

from title_index import build as build_title_index


def import_catalog(source, destination):
    # Exclusive creation prevents accidental replacement of an existing snapshot.
    destination.touch(exist_ok=False)
    try:
        db = sqlite3.connect(destination)
        try:
            db.executescript("""
                CREATE TABLE vendor_codes (
                    code TEXT, offer_id TEXT, PRIMARY KEY(code, offer_id)
                ) WITHOUT ROWID;
                CREATE TABLE metadata (feed_date TEXT);
                CREATE TABLE categories (id TEXT PRIMARY KEY, parent TEXT, name TEXT);
                CREATE TABLE offers (
                    id TEXT PRIMARY KEY, group_id TEXT, available INTEGER,
                    name TEXT, vendor TEXT, vendor_url TEXT, url TEXT, price TEXT,
                    currency TEXT, category_id TEXT, description TEXT, params TEXT
                );
            """)
            for event, node in ET.iterparse(source, events=("start", "end")):
                if event == "start":
                    if node.tag == "yml_catalog":
                        db.execute("INSERT INTO metadata VALUES (?)", (node.get("date"),))
                    continue
                if node.tag == "category":
                    db.execute("INSERT INTO categories VALUES (?, ?, ?)",
                               (node.attrib["id"], node.get("parentId"), node.text))
                    node.clear()
                elif node.tag == "offer":
                    params = [(p.get("name"), p.text) for p in node.findall("param")]
                    fields = ("name", "vendor", "vendorUrl", "url", "price",
                              "currencyId", "categoryId", "description")
                    row = (node.attrib["id"], node.get("group_id") or node.findtext("group_id"),
                           {"true": 1, "false": 0}.get(node.get("available")),
                           *(node.findtext(key) for key in fields),
                           json.dumps(params, ensure_ascii=False))
                    db.execute("INSERT INTO offers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
                    code = (node.findtext("vendorCode") or "").strip().casefold()
                    if code:
                        db.execute("INSERT INTO vendor_codes VALUES (?, ?)", (code, row[0]))
                    node.clear()
            db.execute("CREATE INDEX by_family ON offers(group_id, available)")
            build_title_index(db)
            db.commit()
        finally:
            db.close()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    import_catalog(args.source, args.destination)
