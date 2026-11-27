"""Provider boundary for follow-up interpretation and arbitrary first turns."""
import json
import hashlib
import sqlite3
import subprocess
import re
from contextlib import closing
from scale300_data import WORK
from scale300_live import complete
from ask52_run import OUT,SYSTEM
from ask52_facts import QUESTIONS
from ask52_policy import CUES
from ask52_concepts import TOPIC,OBS

ANSWER_SYSTEM="""A shop visitor has answered one question about the topic of a lesson or the purpose of a product. Only approved general concepts are provided. Options describe the evidenced topics locally on sale. Select the one specific option directly supported by the observations or cues. Return {"code":null} if too broad, unrelated or uncertain. No choosing by list order. Return JSON only."""
def safe_doc(variant,doc):
    if variant=="reply":
        if set(doc)!={"cues","observations","options"}:return False
        return all(isinstance(doc[k],list) and len(doc[k])<=len(allowed) and
                   all(isinstance(x,str) and x in allowed for x in doc[k])
                   for k,allowed in (("cues",TOPIC),("options",TOPIC),("observations",OBS)))
    if variant!="free_question" or set(doc)!={"expressed","unavailable","domain","axes"}:return False
    if doc["domain"] not in ("training","software"):return False
    if any(not isinstance(doc[k],list) or not set(doc[k])<=QUESTIONS.keys() for k in ("expressed","unavailable")):return False
    return isinstance(doc["axes"],dict) and all(k in QUESTIONS and isinstance(v,dict) and
        set(v)=={"known","total","unique","choices","mean_remaining"} and all(type(n) in (int,float) and 0<=n<=100000 for n in v.values()) for k,v in doc["axes"].items())
def request(variant,doc,live=False):
    if not safe_doc(variant,doc):raise ValueError("egress schema")
    system=ANSWER_SYSTEM if variant=="reply" else SYSTEM
    body=json.dumps(doc,sort_keys=True,separators=(",",":"))
    if len((system+body).encode())>5200:raise ValueError("budget bound")
    digest=hashlib.sha256((system+"\n"+body).encode()).hexdigest()
    ix=int(digest[:14],16)
    path=OUT/"live.sqlite"
    if not path.exists():return {},"offline"
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT sha,payload FROM calls WHERE variant=? AND id=?",(variant,ix)).fetchone()
        if row:
            if row[0]!=digest:raise RuntimeError("digest collision")
            return json.loads(row[1] or "{}"),"cache"
        if not live:return {},"offline"
        if db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]>=120:return {},"budget"
        db.execute("INSERT INTO calls VALUES(?,?,?,?,NULL)",(variant,ix,2,digest))
    try:
        token=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
        folder=(WORK.parent/"folder-id").read_text().strip()
        row=complete(system,body,token,folder)
    except (OSError,subprocess.SubprocessError) as e:row=dict(error=type(e).__name__)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("UPDATE calls SET payload=? WHERE variant=? AND id=?",(json.dumps(row),variant,ix))
    return row,"api"

def code_for(doc,live=False):
    pay,_=request("reply",doc,live)
    if pay.get("finish")!="stop":return None
    try:
        obj=json.loads(pay["raw"])
        if isinstance(obj,dict) and set(obj)=={"code"} and isinstance(obj["code"],str) and obj["code"] in doc["options"]:
            return obj["code"]
    except (TypeError,ValueError,KeyError):pass
    return None

def opening_signals(text,ctx):
    expressed=[];unavailable=[]
    for axis,pattern in CUES.items():
        found=list(re.finditer(pattern,text.casefold()))
        if not found:continue
        negative=all(bool(re.search(r"(?:не знаю|не (?:помню|назову|подскажу|запомнил))\s+(?:\w+\s+){0,2}$",
                        text[max(0,m.start()-50):m.start()].casefold()) or re.match(r".{0,12}\sне (?:знаю|помню|назову|подскажу)",text[m.end():].casefold())) for m in found)
        (unavailable if negative else expressed).append(axis)
    return dict(expressed=sorted(expressed),unavailable=sorted(unavailable),domain=ctx["domain"],axes=ctx["axes"])
