"""Evaluate a frozen reply interpreter against identical locally verified candidates."""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from ask52_match import ground
from ask52_eval import answer
from ask52_service import start,recorded
from reply9_data import OUT,cases,buyers,read_db,sealed_json
from reply9_engine import Decision,rule_decision,local,consult,answer_reply
from reply9_model import build
from scale300_data import save

def measure(r,d):
    selected=d.status=="selected" and len(d.groups)==1
    wants=r["gold_action"]=="selected"
    kept=any(r["sku"] in g for g in d.groups) if wants else None
    return dict(correct_pick=bool(selected and wants and kept),wrong=bool(selected and not (wants and kept)),
        abstain_ok=not selected and not wants,exact=bool(selected and wants and d.groups==[[r["sku"]]]),
        target_retained=kept,n_groups=len(d.groups),documented=len(d.documented),
        target_documented=bool(wants and any(r["sku"] in g for g in d.documented)),status=d.status,route=d.route,codes=d.codes)
def score(dataset):
    rows=sealed_json(dataset);rec=cases()
    allowed={r.get("public_reply") for r in rows}
    results=[]
    with closing(read_db()) as db:
        for r in rows:
            groups=rec[r["case_id"]]["groups"];axis=r["axis"];text=r["reply"]
            ctx=build(db,groups,axis,text)
            old,gs=ground(db,groups,axis,text)
            base=rule_decision(db,groups,axis,text)
            methods={"old":Decision(old,gs,[],"old"),"strict":base,"rules":local(ctx,base),"signals":consult(ctx,base)}
            if "public_reply" in r:
                # Controlled comparison: rules and model see the same approved words.
                sentence=r["public_reply"]
                public_ctx=build(db,groups,axis,sentence)
                public_base=rule_decision(db,groups,axis,sentence)
                methods["public_rules"]=local(public_ctx,public_base)
                methods["text"]=consult(public_ctx,public_base,mode="text",synthetic=sentence,allow_public=allowed)
            results.append(dict(id=r["id"],case_id=r["case_id"],axis=axis,reply=text,gold_action=r["gold_action"],n=len(groups),
                methods={k:measure(r,d) for k,d in methods.items()}))
    save(OUT/(dataset+"-results.json"),results)
    return results

def summary(rows):
    return {k:dict(picks=sum(x["methods"][k]["correct_pick"] for x in rows),wrong=sum(x["methods"][k]["wrong"] for x in rows),
        abstain_ok=sum(x["methods"][k]["abstain_ok"] for x in rows),exact_sku=sum(x["methods"][k]["exact"] for x in rows),
        lost=sum(x["methods"][k]["target_retained"] is False for x in rows),
        documented_only=sum(x["methods"][k]["status"]=="only_evidenced" and x["methods"][k]["target_documented"] for x in rows),
        partial=sum(x["methods"][k]["status"]=="narrowed" and x["methods"][k]["n_groups"]<x["n"] and x["methods"][k]["target_retained"] for x in rows if x["gold_action"]=="selected"),
        routed=sum(x["methods"][k]["route"].startswith(("model_","abstain_","fallback_")) for x in rows)) for k in rows[0]["methods"]}
def ordinary():
    rows=sealed_json("regression");rec=cases();prof=buyers();results=[]
    with closing(read_db()) as db:
        for r in rows:
            ix=r["case_id"];p=prof[ix];out={"id":ix,"decisive":r["axis"]}
            for mode in ("rules","record"):
                s=start(db,rec[ix]["product"],p["public_opening"],mode,recorded(ix) if mode=="record" else None)
                axis=s["axis"];reply=answer(p,axis)
                assert {frozenset(g) for g in s["groups"]}=={frozenset(g) for g in rec[ix]["groups"]}
                d=answer_reply(db,s["groups"],axis,reply,hybrid=mode=="record") if axis else Decision("unknown",s["groups"],[],"local")
                out[mode]={"axis":axis,"known":axis in p["replies"],**measure(r,d)}
            results.append(out)
    save(OUT/"ordinary-results.json",results)
    return results

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("datasets",nargs="+",choices=["blind","blind2","blind3","regression","ordinary"]);a=ap.parse_args()
    for name in a.datasets:
        if name=="ordinary":
            rows=ordinary();print(name,{m:sum(r[m]["correct_pick"] for r in rows) for m in ("rules","record")})
        else:
            rows=score(name);print(name,summary(rows))
