"""Pair counts, per-request prices and provider counterfactuals, using the local record."""
import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from reply9_data import OUT,sealed_json,cases,read_db
from reply9_score import summary,measure
from reply9_engine import Decision
from reply9_model import build,packet,apply
from reply9_provider import provider,decode,fingerprint
from scale300_score import pct
from scale300_data import save
from scale300_summary import meter
METHODS=[("signals","rules"),("text","public_rules")]

def rub(u):
    i=u.get("prompt_tokens",0);o=u.get("completion_tokens",0)
    c=u.get("prompt_tokens_details",{}).get("cached_tokens",0)
    return ((i-c)*.30+c*.075+o*.50)/1000

def calculation(name,rc):
    rows=sealed_json(name);result=json.loads((OUT/(name+"-results.json")).read_text())
    by_id={r["id"]:r for r in rows}
    totals={};details=[];allowed={r.get("public_reply") for r in rows}
    for m,b in METHODS:
        if m=="text" and not any("public_reply" in r for r in rows):continue
        ids={k:[] for k in ["wins","losses","wrong","raw_wrong","raw_missed_rule","raw_picks","unavailable","model_abstained","all_wins","all_losses"]}
        money=0.;keys=set();unique_money=0.;ms=[]
        for entry in result:
            r=by_id[entry["id"]];left=entry["methods"][b];right=entry["methods"][m];i=r["id"]
            correct=lambda d:d["correct_pick"] or d["abstain_ok"]
            if right["correct_pick"] and not left["correct_pick"]:ids["wins"].append(i)
            if left["correct_pick"] and not right["correct_pick"]:ids["losses"].append(i)
            if correct(right) and not correct(left):ids["all_wins"].append(i)
            if correct(left) and not correct(right):ids["all_losses"].append(i)
            if right["wrong"]:ids["wrong"].append(i)
            text=r["public_reply"] if m=="text" else r["reply"]
            with closing(read_db()) as db:ctx=build(db,rc[r["case_id"]]["groups"],r["axis"],text)
            doc=packet(ctx,text if m=="text" else None)
            pay=provider(doc,allow_public=allowed)[0] if doc else {}
            codes=decode(pay,ctx.options)
            if codes is None:ids["unavailable"].append(i)
            elif not codes:ids["model_abstained"].append(i)
            status,groups,hits=apply(ctx,codes or [])
            raw=measure(r,Decision(status,groups,hits,"unrouted",tuple(codes or ())))
            if raw["correct_pick"]:ids["raw_picks"].append(i)
            if raw["wrong"]:ids["raw_wrong"].append(i)
            if codes is not None and left["correct_pick"] and not raw["correct_pick"]:ids["raw_missed_rule"].append(i)
            route=right["route"]
            routed=route.startswith(("model_","abstain_","fallback_"))
            cost=rub(pay.get("usage",{})) if routed else 0.
            if routed and doc:
                money+=cost
                key,_=fingerprint(doc)
                if key not in keys:keys.add(key);unique_money+=cost
                if "ms" in pay:ms.append(pay["ms"])
            details.append(dict(suite=name,id=i,mode=m,axis=r["axis"],phrase=text,gold=r["gold_action"],
                baseline=left["status"],hybrid=right["status"],baseline_correct=correct(left),hybrid_correct=correct(right),
                raw_model=status,raw_wrong=raw["wrong"],raw_has_answer=codes is not None,
                codes=" ".join(codes or ()),route=route,rub=round(cost,6),reason=r.get("reason","")))
        accepted=sum(e["methods"][m]["correct_pick"] for e in result)
        totals[m]=dict(**ids,rub_without_cache=round(money,6),rub_unique=round(unique_money,6),unique=len(keys),
            rub_per_search=round(money/len(rows),6),rub_per_pick=round(money/accepted,6) if accepted else None,
            selected_call_ms=[pct(ms,p) for p in (.5,.95)] if ms else [])
    return dict(n=len(rows),positive=sum(r["gold_action"]=="selected" for r in rows),methods=summary(result),paired=totals),details

def main():
    rc=cases();audit={};details=[]
    for name in ("regression","blind","blind2","blind3"):
        audit[name],lines=calculation(name,rc);details.extend(lines)
    audit["provider"]=meter(OUT/"live.sqlite")
    audit["protected_study"]={}
    with closing(sqlite3.connect((OUT/"live.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        for name in ("blind4-first-clause","blind4-clause","blind3-clause"):
            rows=json.loads((OUT/(name+".json")).read_text())
            pays=[json.loads(db.execute("SELECT payload FROM calls WHERE sha=?",(r["sent"],)).fetchone()[0])
                  for r in rows if r["sent"]]
            us=[x["usage"] for x in pays if "usage" in x]
            cost=sum(rub(u) for u in us)
            wins=sum(r["methods"]["signals"]["correct_pick"] for r in rows)
            audit["protected_study"][name]=dict(n=len(rows),methods=summary(rows),calls=len(pays),
                input=sum(u["prompt_tokens"] for u in us),output=sum(u["completion_tokens"] for u in us),
                cached=sum(u.get("prompt_tokens_details",{}).get("cached_tokens",0) for u in us),
                rub=round(cost,6),rub_per_search=round(cost/len(rows),6),
                rub_per_pick=round(cost/wins,6) if wins else None)
    with (OUT/"сравнение.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=details[0]);w.writeheader();w.writerows(details)
    save(OUT/"audit.json",audit)
    print(audit["provider"])
    for k in ("regression","blind","blind2","blind3"):
        e=audit[k]
        print(k,[(m,e["methods"][m]["picks"],p["wins"],p["wrong"],p["raw_wrong"]) for m,p in e["paired"].items()])
if __name__=="__main__":main()
