"""Run a frozen question policy on approved synthetic first turns through Yandex AI Studio."""
import argparse
import concurrent.futures
import hashlib
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from scale300_data import WORK,read_db,save
from scale300_live import complete
from ask52_facts import read_cards,QUESTIONS
from ask52_policy import context

OUT=WORK.parent/"ask52"
SYSTEM="""You choose exactly one clarification for a shop visitor. The visitor has several possible product families. Pick the most useful question the person is likely able to answer from lived experience. Consider what they say they know and what they say they do not know. Avoid asking for a title, SKU or commercial fact unless the visitor can give it. Use only an offered axis. topic=lesson or practical operation; course=name of curriculum; purpose=real-world use case for software; edition=product line or edition; level=school grade or learning level; audience=type of user or buyer; format=delivery medium or learning format; role=new licence/renewal/upgrade; term=licence duration; quantity=covered units; vendor=maker; language=language. known means groups with evidence, unique means groups having a potentially discriminating value, total means candidate groups. Output JSON with the single field axis. Do not choose an item."""
def hashfile(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def cases():
    manifest=json.loads((WORK/"manifest.json").read_text())
    by_id={r["id"]:r for r in manifest}
    records={}
    for split in ("dev","val","test"):
        for c in map(json.loads,(WORK/(split+"-cache.jsonl")).read_text().splitlines()):
            if c["gold_status"]!="clarify" and len(c["groups"])>1:
                records[c["id"]]=dict(split=split,groups=c["groups"],product=by_id[c["id"]]["product"])
    assert len(records)==52
    return records

def buyers():
    f=OUT/"buyers.json"
    assert hashfile(f)==(OUT/"buyers.sha256").read_text().split()[0]
    return {r["id"]:r for r in json.loads(f.read_text())}

def prepare():
    records=cases(); people=buyers()
    assert set(records)==set(people)
    send=[]
    with closing(read_db()) as db:
        for ix,c in records.items():
            opening=people[ix]["public_opening"]
            if re.search(r"(https?://|@|\d)",opening) or len(opening)>550:raise ValueError("review first turn")
            cards=read_cards(db,c["groups"]);ctx=context(cards,c["groups"])
            # Serialize only the fields explicitly approved for export.
            doc={"buyer":opening,"domain":ctx["domain"],"axes":ctx["axes"]}
            send.append(dict(id=ix,split=c["split"],body=doc))
    with (OUT/"outgoing.json").open("x") as f:json.dump(send,f,ensure_ascii=False,indent=2)
    (OUT/"outgoing.sha256").write_text(hashfile(OUT/"outgoing.json"))

def run(split,variant="base"):
    path=OUT/"outgoing.json"
    if hashfile(path)!=(OUT/"outgoing.sha256").read_text():raise ValueError("egress checklist changed")
    packets=[r for r in json.loads(path.read_text()) if r["split"]==split]
    token=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
    folder=(WORK.parent/"folder-id").read_text().strip()
    ledger=OUT/"live.sqlite"
    with closing(sqlite3.connect(ledger)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS calls(variant text,id integer,reserve real,sha text,payload text,PRIMARY KEY(variant,id))")
    def call(r):
        doc=r["body"]
        assert set(doc)=={"buyer","domain","axes"} and set(doc["axes"])<=set(QUESTIONS)
        if not doc["axes"]:return
        for v in doc["axes"].values():assert set(v)=={"known","total","unique","choices","mean_remaining"} and all(isinstance(x,(int,float)) for x in v.values())
        content=json.dumps(doc,ensure_ascii=False,separators=(",",":"))
        system=SYSTEM
        if len((system+content).encode())>5200:raise ValueError("budget bound")
        key=hashlib.sha256((system+"\n"+content).encode()).hexdigest()
        with closing(sqlite3.connect(ledger)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT sha FROM calls WHERE variant=? AND id=?",(variant,r["id"])).fetchone()
            if row:
                if row[0]!=key:raise ValueError("changed input at paid id")
                return
            if db.execute("select count(*) from calls").fetchone()[0]>=120:raise ValueError("campaign exhausted")
            db.execute("INSERT INTO calls VALUES(?,?,?,?,NULL)",(variant,r["id"],2,key))
        try:pay=complete(system,content,token,folder)
        except Exception as e:pay=dict(error=type(e).__name__)
        with closing(sqlite3.connect(ledger)) as db,db:
            db.execute("update calls set payload=? where variant=? and id=?",(json.dumps(pay),variant,r["id"]))
        if pay.get("status") in (401,403):raise RuntimeError("provider unavailable")
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(call,packets))
    print(split,len(packets))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("step",choices=["prepare","dev","val","test"]);a=p.parse_args()
    prepare() if a.step=="prepare" else run(a.step)
