import hashlib
import json
import random
from role_gate_provider import OUT as LEGACY
from role_gate_bench import sealed as old_sealed

OUT = LEGACY.parent / "recipient"

def release(name):
    if name=="old":
        gold={r["id"]:r for r in old_sealed("G-gold.json") if r["kind"]=="actor"}
        return [r for r in old_sealed("G-inputs.json") if r["id"] in gold],gold
    rows=[]
    for k in ("inputs","gold"):
        f=OUT/f"{name}-{k}.json"
        raw=f.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=f.with_suffix(".sha256").read_text().strip():
            raise ValueError("frozen release changed")
        rows.append(json.loads(raw))
    return rows[0],{r["id"]:r for r in rows[1]}


def seal(name, records):
    inputs=[];gold=[]
    for num,(case,axis,scene,x,a,y,b) in enumerate(records,1):
        for suffix,ending,sku in (("a",x,a),("b",y,b)):
            key=f"{name}{num}{suffix}"
            inputs.append(dict(id=key,case_id=int(case),axis=axis,reply=scene+" "+ending))
            gold.append(dict(id=key,pair=key[:-1],sku=sku,gold_action="abstain" if sku=="-" else "selected"))
    random.Random(7031+ord(name)).shuffle(inputs)
    for k,data in (("inputs",inputs),("gold",gold)):
        f=OUT/f"{name}-{k}.json"
        raw=json.dumps(data,ensure_ascii=False,indent=2).encode()
        if f.exists() and f.read_bytes()!=raw:raise ValueError("refusing to overwrite frozen release")
        f.write_bytes(raw)
        f.with_suffix(".sha256").write_text(hashlib.sha256(raw).hexdigest())
