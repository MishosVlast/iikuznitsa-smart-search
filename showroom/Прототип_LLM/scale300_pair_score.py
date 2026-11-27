"""Score buyer focus and the locally supported content of a two-offer explanation."""
import json
import sqlite3
from contextlib import closing
from scale300_data import WORK,read_db,save
from scale300_pairs import explain
from scale300_score import pct

def score(split):
    folder=WORK/"pairs"
    manifest=json.loads((folder/"manifest.json").read_text())
    rows=[]
    with closing(read_db()) as db,closing(sqlite3.connect(folder/"live.sqlite")) as calls:
        for q in manifest:
            if q["split"]!=split:continue
            pay=calls.execute("select payload from calls where id=?",(q["id"],)).fetchone()
            if not pay or not pay[0]:raise ValueError("unfinished")
            live=json.loads(pay[0]);args=(db,q["left"],q["right"],q["masked"])
            rule,text1,_=explain(*args)
            hybrid,text2,route=explain(*args,live.get("raw"),live.get("finish"))
            if hybrid not in ("addon","task","unknown"):
                assert all("SKU "+q[k] in text2 for k in ("left","right"))
            u=live.get("usage",{})
            i,o=u.get("prompt_tokens",0),u.get("completion_tokens",0)
            cached=u.get("prompt_tokens_details",{}).get("cached_tokens",0)
            rows.append(dict(id=q["id"],rule=rule,hybrid=hybrid,route=route,oracle=q["oracle"],
                rule_text=text1,hybrid_text=text2,used_facts=hybrid not in ("addon","task","unknown") and text2.count("сведения не подтверждены")<2,
                tokens=[i,o,cached],cost=((i-cached)*.30+cached*.075+o*.50)/1000,ms=live["ms"],finish=live.get("finish",live.get("status"))))
    save(folder/(split+"-scored.json"),rows)
    return rows

def stats(rows):
    return dict(n=len(rows),rules=sum(x["rule"]==x["oracle"] for x in rows),hybrid=sum(x["hybrid"]==x["oracle"] for x in rows),
        wins=sum(x["rule"]!=x["oracle"]==x["hybrid"] for x in rows),losses=sum(x["rule"]==x["oracle"]!=x["hybrid"] for x in rows),
        used=sum(x["route"]=="model" for x in rows),facts=sum(x["used_facts"] and x["hybrid"]==x["oracle"] for x in rows),
        spend=round(sum(x["cost"] for x in rows),6),latency=[pct([x["ms"] for x in rows],p) for p in (.5,.95)])
if __name__=="__main__":
    import sys
    print(stats(score(sys.argv[1])))
