"""The only external boundary in this experiment. The payload consists entirely of enums."""
import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from private6_facets import APPROVED
from private6_scope import ALL_ATOMS
from private6_vectors import OUT
from reply9_provider import SYSTEM as LEGACY,check_doc as check_legacy,decode as decode_legacy
from reply9_data import OUT as OLD,PREVIOUS
from scale300_live import complete

SYSTEM="""Interpret a protected buyer reply. You may choose only from options proven to exist in local catalog facts. Each clause is a need, background, or exclusion. Atoms describe observations; nearest lists are noisy local embedding guesses (high, medium or weak). 'Outside' compares the best unseen topic to the best catalog option. Never treat resemblance alone as proof of the buyer's intent. Identify the requested subject or operation. Capture jointly required facts, and distinguish subject matter from a supporting example, past activity, or rejected alternative. Do not eliminate a target simply because its name occurs in the negative clause. Return JSON with exactly use (list of up to three option codes) and basis (list of up to four observed positive atoms, or 'local_similarity'). Return empty lists if no defensible option or an important need is unrepresented. Prices, licences, compatibility and other commercial rights cannot be inferred."""
FRAMED=SYSTEM+""" Each cluster called scenes is an independent, approximate similarity to general activities, not a verbatim statement. Weigh it with the observed atoms. Action and object can occur in DIFFERENT need clauses. Do not match by shared object alone. A marker of prior possession, an example, background, or rejected activity cannot win by itself. If a requested property is not in options, abstain. Technical restraints are checked separately by the local executor."""
FOCUS="""Select the catalog topic that satisfies the buyer's CURRENT task. Data are anonymized. need = requested activity, excluded = unwanted, background = past or example. Atoms are observations; nearest and scenes are noisy similarity suggestions. Correct them when the action or object differs. For two mandatory topics return both. If the request is undecided or an essential topic is missing, return an empty list. Return only JSON {"use":["option"]}. Never infer rights or compatibility."""
AXES={"topic","course","purpose"}
def enums(xs,allowed,cap):
    return isinstance(xs,list) and len(xs)<=cap and all(isinstance(x,str) and x in allowed for x in xs) and len(xs)==len(set(xs))

def validate(doc):
    if not isinstance(doc,dict) or set(doc)!={"axis","options","clauses"} or doc["axis"] not in AXES:raise ValueError("unexpected form")
    if not enums(doc["options"],APPROVED,80) or not doc["options"]:raise ValueError("unexpected option")
    if not isinstance(doc["clauses"],list) or not 1<=len(doc["clauses"])<=6:raise ValueError("unexpected clause count")
    from private6_lenses import SCENES
    framed=all(isinstance(c,dict) and "scenes" in c for c in doc["clauses"])
    fields={"role","atoms","nearest","outside"}|({"scenes"} if framed else set())
    for c in doc["clauses"]:
        if not isinstance(c,dict) or set(c)!=fields:raise ValueError("unexpected clause")
        if c["role"] not in {"need","background","excluded"} or c["outside"] not in {"higher","close","lower","unknown"}:raise ValueError("unexpected role")
        if framed:
            sc=c["scenes"]
            if not isinstance(sc,list) or len(sc)>3 or not all(isinstance(x,list) and len(x)==2 and x[0] in SCENES and x[1] in {"strong","medium","weak"} for x in sc):
                raise ValueError("unexpected scene")
        if not enums(c["atoms"],ALL_ATOMS,32):raise ValueError("unexpected atom")
        if not isinstance(c["nearest"],list) or len(c["nearest"])>4:raise ValueError("unexpected rank count")
        for v in c["nearest"]:
            if not isinstance(v,list) or len(v)!=2 or v[0] not in doc["options"] or v[1] not in {"strong","medium","weak"}:raise ValueError("unexpected rank")

def identify(doc,legacy=False):
    system=LEGACY if legacy else (FOCUS if "focus" in doc else FRAMED if any("scenes" in c for c in doc.get("clauses",[])) else SYSTEM)
    if legacy:
        if set(doc)!={"axis","options","signals"}:raise ValueError("private mode only")
        check_legacy(doc)
    else:
        if "focus" in doc:
            if doc["focus"]!="current_task":raise ValueError("unapproved request")
            validate({k:v for k,v in doc.items() if k!="focus"})
        else:validate(doc)
    body=json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    return hashlib.sha256((system+"\n"+body).encode()).hexdigest(),system,body

def request(doc,*,live=False,legacy=False):
    sha,system,body=identify(doc,legacy)
    if legacy:
        with closing(sqlite3.connect((OLD/"live.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
            row=db.execute("SELECT payload FROM calls WHERE sha=?",(sha,)).fetchone()
            if row:return json.loads(row[0] or "{}"),"prior_cache",sha
    path=OUT/"usage.sqlite"
    if not path.exists() and not live:return {},"offline",sha
    with closing(sqlite3.connect(path,timeout=30)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS calls(sha TEXT PRIMARY KEY,variant TEXT,reserve INTEGER,packet TEXT,payload TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT payload FROM calls WHERE sha=?",(sha,)).fetchone()
        if row:return json.loads(row[0] or "{}"),"cache",sha
        if not live:return {},"offline",sha
        if len((system+body).encode())+200>6000:return {},"size",sha
        if db.execute("SELECT count(*) FROM calls").fetchone()[0]>=120:return {},"budget",sha
        db.execute("INSERT INTO calls VALUES(?,?,?,?,NULL)",(sha,"legacy" if legacy else "structured",3,body))
    try:
        secret=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
        folder=(PREVIOUS.parent/"folder-id").read_text().strip()
        result=complete(system,body,secret,folder,max_tokens=2250 if system==FOCUS else 1100)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        result={"error":type(exc).__name__}
    with closing(sqlite3.connect(path,timeout=30)) as db,db:
        db.execute("UPDATE calls SET payload=? WHERE sha=?",(json.dumps(result),sha))
    return result,"api",sha

def decode(pay,doc):
    if pay.get("finish")!="stop":return None
    try:obj=json.loads(pay["raw"])
    except (ValueError,KeyError,TypeError):return None
    if "focus" in doc:
        if not isinstance(obj,dict) or set(obj)!={"use"} or not enums(obj["use"],set(doc["options"]),3):return None
        return obj
    if not isinstance(obj,dict) or set(obj)!={"use","basis"}:return None
    allowed={"local_similarity"}|{k for c in doc["clauses"] if c["role"]=="need" for k in c["atoms"]}
    allowed.update(x[0] for c in doc["clauses"] if c["role"]=="need" for x in c.get("scenes",[]))
    if not enums(obj["use"],set(doc["options"]),3) or not enums(obj["basis"],allowed,4):return None
    if bool(obj["use"])!=bool(obj["basis"]):return None
    return obj
