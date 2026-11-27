"""Paired offline scoring of actual, non-retried calls. No network."""
import collections
import json
import math
import sqlite3
from decimal import Decimal
from scale300_data import WORK,price,save
from scale300_search import rank, parse_plan,rule_plan,select_plan

def oracle(rows,plan):
    if plan["order"]=="clarify":return "clarify",[]
    valid=[]
    op,b=plan["op"],plan["amount"]
    for sku,group,value,currency in rows:
        v=price(value)
        if v is None or currency not in ("RUR","RUB"):continue
        if op=="lt" and v>=b or op=="le" and v>b or op=="gt" and v<=b or op=="ge" and v<b:continue
        valid.append((sku,group,v))
    valid.sort(key=lambda item:item[0])
    valid.sort(key=lambda item:item[2],reverse=plan["order"]=="max")
    return ("found" if valid else "empty"),[[s,g,str(p)] for s,g,p in valid[:5]]

def decision(c,plan,method):
    if method=="raw":
        return ("found",c["raw"]) if c["raw"] else ("unknown",[])
    if plan["order"]=="clarify":return "clarify",[]
    if method=="limited":
        rows=c["base"]
        if not rows:return "unknown",[]
        status,top=rank(rows,plan)
        return (status if top else "unknown"),top
    if mode_status:=c.get("wide_status"):
        if mode_status!="ok":return mode_status,[]
        return rank(c["wide"],plan)
    if c["status"]!="ok":return c["status"],[]
    return rank(c["verified"],plan)

def assess(c,answer):
    status,rows=answer
    if status!=c["gold_status"]:return False
    if status=="empty":
        # A negative claim needs identity evidence for the requested product.
        return bool(c["identity"]) and bool(c.get("wide",c["verified"])) and all(x[0] in c["identity"] for x in c.get("wide",c["verified"]))
    if status=="clarify":return True
    return bool(rows and rows[0][0] in c["identity"] and price(rows[0][2])==price(c["gold"][0][2]))

def pct(seq,p):
    return sorted(seq)[math.ceil(len(seq)*p)-1] if seq else None

def scored(split,suite="main"):
    campaign=WORK if suite=="main" else WORK/suite
    cases=json.loads((campaign/"manifest.json").read_text())
    with sqlite3.connect(campaign/"live.sqlite") as ledger:
        calls=dict(ledger.execute("select id,payload from calls where payload is not null"))
    if any(r["id"] not in calls for r in cases if r["split"]==split):
        raise RuntimeError("Wait for all reservations to finish before scoring")
    cache={r["id"]:r for r in map(json.loads,(WORK/(split+"-cache.jsonl")).read_text().splitlines())}
    rows=[]
    for r in cases:
        if r["split"]!=split:continue
        c=dict(cache[r["id"]])
        mask=c["mask"] if suite=="main" else r["masked"]
        if suite!="main":c["gold_status"],c["gold"]=oracle(c["reference"],r["oracle"])
        else:assert (c["gold_status"],c["gold"])==oracle(c["reference"],r["oracle"])
        live=json.loads(calls.get(r["id"],"{}"))
        p=parse_plan(live.get("raw"),mask) if live.get("finish")=="stop" else None
        rules=rule_plan(mask)
        selected,source=select_plan(mask,live.get("raw"),live.get("finish"))
        choices={"raw":(rules,"raw"),"limited":(rules,"limited"),"rules":(rules,"wide"),"hybrid":(selected,"wide")}
        scores={}; answers={}; wrong={}; strict={}; violations={}; five={}
        for key,(plan,mode) in choices.items():
            answer=decision(c,plan,mode)
            scores[key]=assess(c,answer)
            answers[key]=dict(status=answer[0],top=answer[1][:1])
            wrong[key]=not scores[key] and answer[0] in ("found","empty")
            strict[key]=scores[key] and (key=="raw" or plan==r["oracle"])
            op,b=r["oracle"]["op"],r["oracle"]["amount"]
            violations[key]=sum(1 for x in answer[1] if price(x[2]) is None or not
                {"lt":price(x[2])<b,"le":price(x[2])<=b,"gt":price(x[2])>b,"ge":price(x[2])>=b,"none":True}[op])
            five[key]=sum(x[0] in {y[0] for y in c["gold"]} for x in answer[1])
        u=live.get("usage",{})
        i,o=u.get("prompt_tokens",0),u.get("completion_tokens",0)
        cached=u.get("prompt_tokens_details",{}).get("cached_tokens",0)
        cost=((i-cached)*.30+cached*.075+o*.50)/1000
        rows.append(dict(id=r["id"],kind=r["kind"],group=r["group"],family_status=c.get("wide_status",c["status"]),expected=c["gold_status"],
            strict=strict,violations=violations,five_hits=five,five_den=len(c["gold"]),source=source,rule_plan=rules,model=p,oracle=r["oracle"],scores=scores,wrong=wrong,answers=answers,
            tokens=[i,o,cached],cost=cost,ms=live.get("ms"),finish=live.get("finish","missing"),fallback=p is None))
    return rows

def summarize(rows):
    keys=rows[0]["scores"]
    return dict(n=len(rows),correct={k:sum(x["scores"][k] for x in rows) for k in keys},
        wrong={k:sum(x["wrong"][k] for x in rows) for k in keys},
        positive=sum(r["expected"]=="found" for r in rows),
        top1={k:sum(x["scores"][k] and x["expected"]=="found" for x in rows) for k in keys},
        rule_intent=sum(r["rule_plan"]==r["oracle"] for r in rows),
        model_intent=sum(r["model"]==r["oracle"] for r in rows),
        fallback=sum(r["fallback"] for r in rows), spend=round(sum(r["cost"] for r in rows),6),
        latency=[pct([r["ms"] for r in rows if r["ms"] is not None],p) for p in (.50,.95)],
        tokens=list(map(sum,zip(*(r["tokens"] for r in rows)))),
        wins=sum(r["scores"]["hybrid"] and not r["scores"]["rules"] for r in rows),
        losses=sum(r["scores"]["rules"] and not r["scores"]["hybrid"] for r in rows))
if __name__=="__main__":
    import sys
    split=sys.argv[1]; suite=sys.argv[2] if len(sys.argv)>2 else "main"
    rows=scored(split,suite)
    folder=WORK if suite=="main" else WORK/suite
    save(folder/(split+"-scored.json"),rows)
    print(summarize(rows))
