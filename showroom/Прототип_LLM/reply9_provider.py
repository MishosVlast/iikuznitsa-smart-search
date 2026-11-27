"""Paid transport accepts only a sealed synthetic reply or a sequence of approved feature codes."""
import hashlib
import json
import sqlite3
import subprocess
from functools import lru_cache
from contextlib import closing
from scale300_live import complete
from reply9_data import OUT,PREVIOUS,sealed_json

SYSTEM = """Interpret the buyer's reply to one question. Choose the concepts the buyer explicitly requests or clearly describes in ordinary words. The options are names for recorded facts, not offers. Output only {"use":["concept"]}. Use [] for ambiguity, unsupported needs, vague background, uncertainty, hypothetical possibilities, or several alternatives. An example of what equipment can do is not itself a purchase requirement. "We already own" does not establish which licence they intend to buy. Capture all mandatory conditions, using multiple concepts only when they are jointly required. If an important constraint cannot be expressed, abstain. Do not infer a price, availability, entitlement or compatibility. With a private reply only an ordered sequence of English observations is supplied; abstain when they lose the necessary detail."""
def fingerprint(doc):
    body=json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    return hashlib.sha256((SYSTEM+"\n"+body).encode()).hexdigest(),body
@lru_cache(maxsize=1)
def sealed_sentences():
    return frozenset(r["public_reply"] for name in ("blind","blind2","blind3")
                     if (OUT/(name+".sha256")).exists() for r in sealed_json(name))

def check_doc(doc,permitted_public=None):
    from reply9_vocabulary import TAGS,SIGNALS,valid_axis
    from reply9_context_vocab import CODES
    if doc.get("axis") not in valid_axis or not isinstance(doc.get("options"),list):raise ValueError("invalid fields")
    if not doc["options"] or not all(isinstance(c,str) and c in TAGS for c in doc["options"]):raise ValueError("invalid concepts")
    if set(doc)=={"axis","options","signals"}:
        sig=doc["signals"]
        if not isinstance(sig,list) or len(sig)>70 or not all(isinstance(c,str) and (c in SIGNALS or c in CODES) for c in sig):raise ValueError("invalid feature")
    elif set(doc)=={"axis","options","synthetic"} and permitted_public is not None:
        if doc["synthetic"] not in permitted_public or doc["synthetic"] not in sealed_sentences() or not (0<len(doc["synthetic"])<=500):raise ValueError("unapproved sentence")
    else:raise ValueError("unapproved fields")
def provider(doc,*,live=False,allow_public=None):
    check_doc(doc,allow_public)
    key,body=fingerprint(doc)
    path=OUT/"live.sqlite"
    if not live and not path.exists():return {},"offline"
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS calls(sha TEXT PRIMARY KEY,variant TEXT,reserve INTEGER,packet TEXT,payload TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT payload FROM calls WHERE sha=?",(key,)).fetchone()
        if row:return json.loads(row[0] or "{}"),"cache"
        if not live:return {},"offline"
        if len((SYSTEM+body).encode())+160>4550:return {},"size"
        if db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]>=180:return {},"budget"
        db.execute("INSERT INTO calls VALUES(?,?,?,?,NULL)",(key,"text" if "synthetic" in doc else "signals",2,body))
    try:
        token=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
        folder=(PREVIOUS.parent/"folder-id").read_text().strip()
        row=complete(SYSTEM,body,token,folder,max_tokens=1100)
    except (OSError,subprocess.SubprocessError,ValueError) as e:
        row=dict(error=type(e).__name__)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("UPDATE calls SET payload=? WHERE sha=?",(json.dumps(row),key))
    return row,"api"
def decode(pay,options):
    if pay.get("finish")!="stop":return None
    try:parsed=json.loads(pay["raw"])
    except (KeyError,TypeError,ValueError):return None
    if not isinstance(parsed,dict) or set(parsed)!={"use"}:return None
    codes=parsed["use"]
    if not isinstance(codes,list) or len(codes)>3 or not all(isinstance(c,str) and c in options for c in codes):return None
    if len(set(codes))!=len(codes):return None
    return codes
