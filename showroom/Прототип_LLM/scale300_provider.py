"""Production-shaped pair adviser: only fixed concepts leave the local boundary."""
import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from scale300_data import WORK
from scale300_live import complete
from scale300_signals import SIGNAL_PROMPT,signals,encode_signals

def get_decision(text,allow_live=False):
    clauses=signals(text)
    content=encode_signals(clauses)
    if not clauses:return {},"no_signals"
    key=hashlib.sha256((SIGNAL_PROMPT+"\n"+content).encode()).hexdigest()
    path=WORK/"signals"/"decisions.sqlite"
    if not allow_live and not path.exists():return {},"local"
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,reserve INTEGER,payload TEXT)")
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT payload FROM calls WHERE id=?",(key,)).fetchone()
            if old:return json.loads(old[0] or "{}"),"cache"
            if not allow_live:return {},"local"
            if len((SIGNAL_PROMPT+content).encode())+128>1200:return {},"size"
            total=db.execute("SELECT COALESCE(SUM(reserve),0) FROM calls").fetchone()[0]
            if total+680000>68000000:return {},"budget"
            db.execute("INSERT INTO calls VALUES(?,?,NULL)",(key,680000))
    try:
        token=subprocess.check_output(["/usr/bin/security","find-generic-password","-s","iikuznitsa-yandex-ai-studio","-w"],stderr=subprocess.DEVNULL).decode().strip()
        folder=(WORK.parent/"folder-id").read_text().strip()
        row=complete(SIGNAL_PROMPT,content,token,folder)
    except (OSError,subprocess.SubprocessError) as exc:
        row={"error":type(exc).__name__}
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("UPDATE calls SET payload=? WHERE id=?",(json.dumps(row),key))
    return row,"api"

def direct_focus(text):
    last=signals(text)[-1:] or [[]]
    cues=set(last[0])
    topics=cues & {"payments","prior_contract","right_to_use","expiry","service","machine","workforce","extra_purchase"}
    if "no" in cues:
        return "task" if "business_need" in cues and not topics else None
    if topics=={"payments"} and cues & {"priority","business_need"}:return "price"
    if {"expiry","right_to_use"}<=cues and not cues & {"service","workforce","prior_contract"}:return "license_term"
    if {"expiry","service"}<=cues and "right_to_use" not in cues:return "support"
    if {"right_to_use","workforce"}<=cues and "prior_contract" not in cues:return "seats"
    return None

def choose_focus(text,pay):
    direct=direct_focus(text)
    if direct:return json.dumps({"focus":direct}),"stop","explicit_local"
    return pay.get("raw"),pay.get("finish"),"provider" if pay.get("raw") else "rules"

def needs_model(text):
    """Skip paid inference when one explicit concept confirms the rule's choice."""
    from scale300_pairs import rule_focus
    cues={v for clause in signals(text) for v in clause}
    axes={"payments":"price","right_to_use":"rights","prior_contract":"rights","service":"support","machine":"platform",
          "workforce":"seats","extra_purchase":"addon","business_need":"task"}
    present={axis for cue,axis in axes.items() if cue in cues}
    if not cues or direct_focus(text):return False
    return len(present)!=1 or rule_focus(text) not in present or bool(cues & {"no","expiry"})
