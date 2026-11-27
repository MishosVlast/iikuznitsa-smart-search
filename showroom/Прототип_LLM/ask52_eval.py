"""Offline paired evaluation. Buyer knowledge is kept out of both question policies."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from ask52_run import OUT,cases,buyers
from ask52_facts import QUESTIONS,read_cards
from ask52_policy import context,rule_axis,first_axis,choose
from ask52_reply import resolve
from scale300_data import WORK,save,read_db
from scale300_search import rank,verified

def answer(profile,axis):
    return profile["replies"].get(axis,"Пока не знаю.")

def check_decision(db,groups,sku,status,remaining,plan):
    picked=len(remaining)==1 and status=="selected"
    survived=any(sku in g for g in remaining)
    exact=picked and remaining[0]==[sku]
    commercial=None
    if picked:
        commercial,items=rank(verified(db,remaining[0]),plan)
    return dict(status=status,n_groups=len(remaining),offers=sum(map(len,remaining)),
        success=picked and survived,wrong=picked and not survived,single_sku=exact,
        survived=survived,price_status=commercial)

def quantify(rows,method):
    out=[r["methods"][method] for r in rows]
    return dict(n=len(rows),success=sum(x["success"] for x in out),wrong=sum(x["wrong"] for x in out),
        single_sku=sum(x["single_sku"] for x in out),has_answer=sum(x["has_answer"] for x in out),
        partial=sum(x["survived"] and x["n_groups"]<r["groups"] and not x["success"] for x,r in zip(out,rows)),
        price_found=sum(x["success"] and x["price_status"]=="found" for x in out),axes=Counter(x["axis"] for x in out))
def evaluate(split,matcher=resolve,tag="strict",include_live=True):
    recs=cases();people=buyers()
    priors={r["id"]:r for r in json.loads((WORK/"manifest.json").read_text())}
    rows=[]
    pay={}
    if include_live:
        with closing(sqlite3.connect((OUT/"live.sqlite").as_uri()+"?mode=ro",uri=True)) as conn:
            pay={i:json.loads(p) for i,p in conn.execute("SELECT id,payload FROM calls WHERE variant='base' AND payload IS NOT NULL")}
    with closing(read_db()) as db:
        for ix,c in recs.items():
            if c["split"]!=split:continue
            buyer=people[ix]; q=buyer["public_opening"]; groups=c["groups"]
            cards=read_cards(db,groups);ctx=context(cards,groups)
            if include_live and ctx["axes"] and ix not in pay:raise ValueError("unfinished "+str(ix))
            live=pay.get(ix,{})
            hybrid,source=choose(live.get("raw"),live.get("finish"),q,ctx)
            selected={"first":first_axis(ctx),"rules":rule_axis(q,ctx),"hybrid":hybrid}
            cache={}
            for axis in ctx["axes"]:
                st,remaining=matcher(db,groups,axis,answer(buyer,axis))
                row=check_decision(db,groups,buyer["sku"],st,remaining,priors[ix]["oracle"])
                row.update(axis=axis,has_answer=axis in buyer["knowledge"])
                cache[axis]=row
            unknown=check_decision(db,groups,buyer["sku"],"unknown",groups,priors[ix]["oracle"])
            unknown.update(axis=None,has_answer=False)
            methods={k:cache.get(axis,unknown) for k,axis in selected.items()}
            zero=[]
            for axis in ctx["axes"]:
                st,remaining=matcher(db,groups,axis,q)
                if st=="selected":
                    zero.append(check_decision(db,groups,buyer["sku"],st,remaining,priors[ix]["oracle"]))
            rows.append(dict(id=ix,split=split,groups=len(groups),domain=ctx["domain"],methods=methods,
                route=source,possible=[a for a,r in cache.items() if r["success"]],
                zero=[r["success"] for r in zero],outcomes=cache))
    folder=OUT/tag;folder.mkdir(exist_ok=True)
    save(folder/(split+".json"),rows)
    return rows
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("split",choices=["dev","val","test","all"]);args=p.parse_args()
    splits=("dev","val","test") if args.split=="all" else [args.split]
    for split in splits:
        rs=evaluate(split)
        print(split,{m:quantify(rs,m) for m in ("first","rules","hybrid")})
