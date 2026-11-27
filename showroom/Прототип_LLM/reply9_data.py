"""Frozen inputs for the known regression, separate from the author's new tasks."""
import csv
import json
import hashlib
from pathlib import Path
from ask52_run import OUT as PREVIOUS,cases,buyers
from scale300_data import read_db,save

OUT=PREVIOUS.parent/"reply9"
def sealed_json(name):
    p=OUT/(name+".json")
    if hashlib.sha256(p.read_bytes()).hexdigest()!=(OUT/(name+".sha256")).read_text().split()[0]:
        raise ValueError("input fingerprint mismatch: "+name)
    return json.loads(p.read_text())
def prepare():
    prof=buyers(); seen=set();rows=[]
    with (PREVIOUS/"разбор-52.csv").open(encoding="utf-8-sig") as f:
        for item in csv.DictReader(f):
            if item["reason"]!="Известное различие не удалось применить через интерфейс":continue
            ix=int(item["id"])
            # Each concrete target is counted once. Additional known axes are
            # kept for diagnosis, not to give a policy multiple buyer replies.
            p=prof[ix]
            axes=[a.strip() for a in item["decisive_axes"].split(",")]
            axis=axes[0]
            rows.append(dict(id=ix,case_id=ix,axis=axis,reply=p["replies"][axis],
                gold_action="selected",sku=p["sku"],other_axes=axes[1:]))
            seen.add(ix)
    assert len(rows)==len(seen)==9
    p=OUT/"regression.json"
    with p.open("x") as f:json.dump(rows,f,ensure_ascii=False,indent=2)
    (OUT/"regression.sha256").write_text(hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=="__main__":prepare()
