"""Recompute all denominators, provider usage and grouped outcomes without external calls."""
import collections
import csv
import hashlib
import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from scale300_data import CATALOG,COMMON,WORK,save
from scale300_score import scored,summarize,pct
from scale300_pair_score import score,stats
from scale300_provider import needs_model

def search_stats(rows):
    result=summarize(rows)
    for metric in ("strict","violations","five_hits"):
        result[metric]={k:sum(r[metric][k] for r in rows) for k in rows[0][metric]}
    result["five_den"]=sum(r["five_den"] for r in rows)
    result["by_status"]=dict(collections.Counter(r["answers"]["hybrid"]["status"] for r in rows))
    result["money_per_search"]=result["spend"]/len(rows)
    result["money_per_selected_first"]=result["spend"]/result["top1"]["hybrid"] if result["top1"]["hybrid"] else None
    return result
def meter(path):
    with closing(sqlite3.connect(path)) as db:
        pays=[json.loads(p) for p, in db.execute("SELECT payload FROM calls") if p]
        attempts=db.execute("SELECT count(*) FROM calls").fetchone()[0]
    if len(pays)!=attempts:raise ValueError("pending provider calls")
    usage=[p["usage"] for p in pays if p.get("usage")]
    i=sum(u["prompt_tokens"] for u in usage);o=sum(u["completion_tokens"] for u in usage)
    cached=sum(u.get("prompt_tokens_details",{}).get("cached_tokens",0) for u in usage)
    return dict(attempts=attempts,with_usage=len(usage),outcomes=dict(collections.Counter(str(x.get("finish",x.get("status",x.get("error")))) for x in pays)),
        input=i,cached=cached,output=o,rub=round(((i-cached)*.30+cached*.075+o*.50)/1000,6),
        ms_success=[pct([x["ms"] for x in pays if x.get("usage")],p) for p in (.5,.95)])
def main():
    summary={"suites":{},"meter":{}}
    main_rows=[]
    for suite in ("main","dialogue","pairs","signals"):
        folder=WORK if suite=="main" else WORK/suite
        manifest=json.loads((folder/"manifest.json").read_text())
        summary["suites"][suite]={}
        rows=[]
        for split in sorted({r["split"] for r in manifest}):
            if suite in ("main","dialogue"):
                data=scored(split,suite);save(folder/(split+"-scored.json"),data)
            elif suite=="pairs":data=score(split)
            else:data=json.loads((folder/"test-scored.json").read_text())
            f=search_stats if suite in ("main","dialogue") else stats
            summary["suites"][suite][split]=f(data)
            rows+=data
        summary["suites"][suite]["all"]=f(rows)
        summary["meter"][suite]=meter(folder/("benchmark.sqlite" if suite=="signals" else "live.sqlite"))
        if suite=="main":main_rows=rows
        if suite=="signals":
            # Some different buyers have identical anonymized inputs. Count their invoice once.
            summary["suites"][suite]["all"]["spend"]=round(sum(r["cost"] for r in rows if r["origin"]=="api"),6)
            summary["suites"][suite]["test"]["spend"]=summary["suites"][suite]["all"]["spend"]
    if (WORK/"signals-next/results.json").exists():
        last=json.loads((WORK/"signals-next/results.json").read_text())
        summary["last"]=dict(n=len(last),rules=sum(r["rule"]==r["oracle"] for r in last),hybrid=sum(r["hybrid"]==r["oracle"] for r in last),
            origins=dict(collections.Counter(r["origin"] for r in last)),routes=dict(collections.Counter(r["source"] for r in last)),
            incremental_rub=round(summary["meter"]["signals"]["rub"]-summary["suites"]["signals"]["all"]["spend"],6))
    summary["total_rub"]=round(sum(m["rub"] for m in summary["meter"].values()),6)
    manifest=json.loads((WORK/"manifest.json").read_text());meta={r["id"]:r for r in manifest}
    for field in ("kind","vendor","category","group"):
        groups=collections.defaultdict(list)
        for r in main_rows:groups[meta[r["id"]][field]].append(r)
        grouped=[dict(value=k,n=len(rs),solved=sum(x["scores"]["hybrid"] for x in rs),selected=sum(x["answers"]["hybrid"]["status"]=="found" and x["scores"]["hybrid"] for x in rs))
            for k,rs in sorted(groups.items(),key=lambda g:str(g[0]))]
        save(WORK/("by-"+field+".json"),grouped)
    with (WORK/"calculator.csv").open("w") as f:
        out=csv.writer(f);out.writerow(["suite","attempts","with_usage","input","cached_part_of_input","output","rub"])
        for k,v in summary["meter"].items():out.writerow([k]+[v[x] for x in ("attempts","with_usage","input","cached","output","rub")])
    save(WORK/"summary.json",summary)
    paths=[CATALOG,COMMON/"запросы.json",*(WORK/"engine").glob("*.py"),*WORK.glob("**/manifest.json")]
    hashes={str(p.relative_to(WORK.parents[2])):hashlib.file_digest(p.open("rb"),"sha256").hexdigest() for p in paths}
    save(WORK/"snapshot.json",hashes)
    return summary
if __name__=="__main__":
    s=main()
    for k,v in s["suites"].items():print(k,v["test"])
    print("usage",s["meter"],s["total_rub"])
