"""Atomic read-only catalog projection. The index contains names and offer IDs only."""
import hashlib
import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from scale300_data import CATALOG,WORK,read_db
import sys
sys.path.insert(0,str(WORK/"engine"))
from catalog_terms import HEAD_END,title_parts,same_catalog_title
from search_b import store_url

INDEX=WORK/"names.sqlite"

def fingerprint():
    st=CATALOG.stat()
    return f"{st.st_size}/{st.st_mtime_ns}"

def encode(parts):
    return json.dumps(parts,ensure_ascii=False,separators=(",",":"))

def build(path=INDEX):
    start=time.monotonic()
    f=tempfile.NamedTemporaryFile(dir=path.parent,delete=False); tmp=Path(f.name);f.close()
    try:
        with closing(read_db()) as source,closing(sqlite3.connect(tmp)) as db:
            before=fingerprint()
            db.executescript("""
                CREATE TABLE names(id INTEGER PRIMARY KEY,key TEXT NOT NULL UNIQUE);
                CREATE TABLE members(name_id INTEGER,group_id TEXT,sku TEXT PRIMARY KEY);
                CREATE INDEX by_name ON members(name_id);
                CREATE TABLE anchors(n INTEGER,anchor TEXT,name_id INTEGER,PRIMARY KEY(n,anchor,name_id)) WITHOUT ROWID;
                CREATE TABLE meta(source TEXT);
            """)
            names={}
            for sku,group,title,url in source.execute("SELECT id,group_id,name,url FROM offers WHERE available=1 AND name IS NOT NULL"):
                if not store_url(url):continue
                parts=title_parts(HEAD_END.split(title,maxsplit=1)[0].strip() or title)
                if not parts:continue
                if parts not in names:
                    ix=len(names)+1;names[parts]=ix
                    db.execute("INSERT INTO names VALUES(?,?)",(ix,encode(parts)))
                    db.executemany("INSERT INTO anchors VALUES(?,?,?)",[(len(parts),w,ix) for w in {parts[0],parts[-1]}])
                db.execute("INSERT INTO members VALUES(?,?,?)",(names[parts],group,sku))
            if before!=fingerprint():raise RuntimeError("Catalog changed while indexing")
            db.execute("INSERT INTO meta VALUES(?)",(before,))
            db.commit()
            info=dict(seconds=round(time.monotonic()-start,3),bytes=tmp.stat().st_size,
                names=len(names),offers=db.execute("select count(*) from members").fetchone()[0])
        os.replace(tmp,path)
        return info
    finally:
        tmp.unlink(missing_ok=True)

def open_index():
    db=sqlite3.connect(INDEX.resolve().as_uri()+"?mode=ro",uri=True)
    if db.execute("select source from meta").fetchone()[0]!=fingerprint():
        db.close()
        raise RuntimeError("Rebuild the local index for this catalog snapshot")
    return db

def options(db,name):
    parts=title_parts(name)
    if not parts:return []
    exact=list(db.execute("SELECT id FROM names WHERE key=?",(encode(parts),)))
    if exact:
        ids=[x[0] for x in exact]
    else:
        n=len(parts)
        if n<=2:
            candidates=db.execute("SELECT DISTINCT m.id,m.key FROM anchors a JOIN names m ON m.id=a.name_id WHERE n BETWEEN ? AND ?",(max(1,n-1),n+1))
        else:
            candidates=db.execute("SELECT DISTINCT m.id,m.key FROM anchors a JOIN names m ON m.id=a.name_id WHERE n BETWEEN ? AND ? AND anchor IN (?,?)",(n-1,n+1,parts[0],parts[-1]))
        ids=[ix for ix,key in candidates if same_catalog_title(parts,tuple(json.loads(key)))]
    groups={}
    for ix in ids:
        for g,sku in db.execute("SELECT group_id,sku FROM members WHERE name_id=? ORDER BY sku",(ix,)):
            # A missing family ID provides no proof that two offers are variants.
            groups.setdefault((ix,g or sku),[]).append(sku)
    return list(groups.values())
if __name__=="__main__":
    info=build()
    (WORK/"index-build.json").write_text(json.dumps(info,indent=2))
    print(info)
