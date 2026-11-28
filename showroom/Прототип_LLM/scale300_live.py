"""One fresh call per frozen product; read-only private catalog is never transmitted."""
import argparse
import os
from pathlib import Path
import concurrent.futures
import hashlib
import json
import sqlite3
import subprocess
import time
from urllib.request import Request,urlopen
from scale300_data import WORK, PATTERNS
from scale300_dialogue import render
from scale300_pairs import TASKS,PROMPT as PAIR_PROMPT
import re

PROMPT = """Parse the synthetic buyer request, resolving corrections and inclusive vs strict price limits.
Only return a JSON object with exactly three fields. order: min (cheapest), max (highest price), or clarify (compatibility of unnamed system cannot be established). op: le, lt, ge, gt, or none. amount: integer RUB or 0 if none. A withdrawn budget is none. Never invent facts."""
def throttle(cooldown=0):
    # Shared across suites and processes. Never resend a failed request.
    state = os.environ.get("STATE_DIRECTORY")
    path = (Path(state) if state else WORK) / "rate.sqlite"
    while True:
        with sqlite3.connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS next_call(id integer primary key,t real)")
            row=db.execute("select t from next_call where id=1").fetchone()
            now=time.time()
            if cooldown or not row or now>=row[0]:
                db.execute("INSERT OR REPLACE INTO next_call VALUES(1,?)",(max(row[0] if row else now,now+cooldown) if cooldown else now+3.2,))
                return
            delay=row[0]-now
        time.sleep(min(delay,15))

def complete(system,content,token,folder,*,max_tokens=640):
    body=dict(model="gpt://"+folder+"/deepseek-v4.1-flash",max_tokens=max_tokens,reasoning_effort="low",
        response_format={"type":"json_object"},messages=[dict(role="system",content=system),dict(role="user",content=content)])
    req=Request("https://ai.api.cloud.yandex.net/v1/chat/completions",data=json.dumps(body).encode(),
        headers={"Authorization":"Api-Key "+token,"OpenAI-Project":folder,"Content-Type":"application/json"})
    throttle()
    start=time.monotonic()
    try:
        with urlopen(req,timeout=45) as response:
            data=json.load(response)
        choice=data["choices"][0]
        row=dict(raw=choice["message"].get("content"),finish=choice.get("finish_reason"),usage=data["usage"])
    except (OSError,ValueError,KeyError,IndexError) as e:
        row=dict(error=type(e).__name__,status=getattr(e,"code",None))
    if row.get("status")==429:throttle(25)
    row["ms"]=round((time.monotonic()-start)*1000,2)
    return row

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("split",choices=["dev","val","test"])
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--suite",choices=["main","dialogue","pairs"],default="main")
    a=parser.parse_args()
    folder_out=WORK if a.suite=="main" else WORK/a.suite
    raw=(folder_out/"manifest.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==(folder_out/"manifest.sha256").read_text()
    cases=[r for r in json.loads(raw) if r["split"]==a.split]
    assert len(cases)==(100 if a.suite=="main" else (30 if a.suite=="dialogue" else 24))
    token=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
    folder=(WORK.parent/"folder-id").read_text().strip()
    path=folder_out/"live.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS calls(id integer primary key,reserve integer,payload text)")
    def invoke(case):
        content=case["masked"]
        if a.suite=="pairs":
            assert TASKS[case["split"]][case["template"]][1]==content
        elif a.suite=="dialogue":
            assert render(case["split"],case["template"],case["b"],case["old"])[0]==content
        else:
            template=PATTERNS[case["id"]%10][0].replace("{x}","Продукт X")
            pattern=re.escape(template).replace(re.escape("{b}"),r"\d+").replace(re.escape("{old}"),r"\d+")
            assert re.fullmatch(pattern,content)
        system=PAIR_PROMPT if a.suite=="pairs" else PROMPT
        assert len((system+content).encode())+128<=1200
        with sqlite3.connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("select 1 from calls where id=?",(case["id"],)).fetchone():return
            n,res=db.execute("select count(*),coalesce(sum(reserve),0) from calls").fetchone()
            limit=300 if a.suite=="main" else (90 if a.suite=="dialogue" else 72)
            assert n<limit and res+680000<=limit*680000
            db.execute("insert into calls values(?,?,NULL)",(case["id"],680000))
        row=complete(system,content,token,folder)
        with sqlite3.connect(path) as db:
            db.execute("update calls set payload=? where id=?",(json.dumps(row),case["id"]))
        if row.get("status") in (401,403):raise RuntimeError("provider access denied")
    invoke(cases[0])
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(invoke,cases[1:]))
    print(a.split,len(cases))
if __name__=="__main__":main()
