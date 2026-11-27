"""Seal buyer formulations and independently scored Softline eligibility."""
import json
import random
import re
import sys
from contextlib import closing
from night_inventory import OUT,open_catalog,digest,put_sealed

ROLES={
    "new":{"Полная версия","Full"},"renew":{"Продление"},"support":{"Техподдержка"},
    "renew_support":{"Продление","Техподдержка"},"upgrade":{"Обновление"},
    "cross":{"Миграция","Перекрестное обновление"},"media":{"Дистрибутив"},
    "subscription":{"Подписка","ESD"},"addon":{"Add-on"},
}

def read(batch,part):
    path=OUT/f"{batch}-{part}.json"
    raw=path.read_bytes()
    if digest(raw)!=path.with_suffix(".sha256").read_text():raise ValueError(f"{path.name} fingerprint changed")
    return json.loads(raw)

def eligible(cards,supply,qualifier):
    wanted=set(qualifier[1:].split(",")) if qualifier.startswith("#") else None
    astra_server=qualifier=="@astra-x86-server"
    pattern=re.compile(qualifier,re.I) if qualifier not in ("*","-") and wanted is None and not astra_server else None
    candidates=[]
    for c in cards:
        roles=set(c["params"].get("Тип лицензии",()))
        if wanted is not None:
            ok=c["id"] in wanted
        else:
            if supply not in ("-","base","offer") and not (
                (ROLES[supply]<=roles if supply=="renew_support" else bool(ROLES[supply]&roles))):
                continue
            if astra_server:
                purpose=c["params"].get("Назначение",())
                architecture=c["params"].get("Совместимая архитектура/платформа",())
                ok=any(p.startswith("Сервер") for p in purpose) and "x86-64" in architecture
            else:
                ok=not pattern or pattern.search(c["name"])
        if ok:candidates.append(c["id"])
    if wanted is not None:assert set(candidates)==wanted,(wanted,candidates)
    return candidates

def freeze(batch):
    fn=OUT/(batch+".tsv")
    tables={key:json.loads((OUT/(key+"-cards.json")).read_bytes()) for key in (f"I{i:02}" for i in range(1,11))}
    with closing(open_catalog()) as db:
        row=db.execute("select id, name, params from offers where id='195982' and available=1").fetchone()
        tables["I10"]+=[{"id":row["id"],"name":row["name"],"params":{k:[v] for k,v in json.loads(row["params"] or "[]")}}]
    inputs=[];gold=[];known=set()
    for i,line in enumerate(fn.read_text().splitlines(),1):
        if not line.strip():continue
        family,decision,supply,qualifier,query,*tail=line.split("\t")
        assert family in tables and decision in ("pick","empty","ask")
        assert query.casefold() not in known,query
        known.add(query.casefold())
        rid=f"{batch}{i:03}"
        inp=dict(id=rid,query=query)
        target=dict(id=rid,family=family,action=decision,supply=supply,qualifier=qualifier)
        if decision=="pick":
            candidates=eligible(tables[family],supply,qualifier)
            assert candidates,(rid,query)
            target["eligible"]=candidates
        elif decision=="ask":
            assert len(tail) in (0,3),(rid,tail)
            target["axis"]=qualifier
            if tail:
                reply,after_supply,after_qualifier=tail
                target["after"]=eligible(tables[family],after_supply,after_qualifier)
                assert target["after"],(rid,reply)
                inp["reply"]=reply
        else:assert not tail
        inputs.append(inp);gold.append(target)
    random.Random(261127+sum(ord(x) for x in batch)).shuffle(inputs)
    put_sealed(OUT/f"{batch}-inputs.json",inputs)
    put_sealed(OUT/f"{batch}-gold.json",gold)
    print(batch,len(inputs),{key:sum(r["family"]==key for r in gold) for key in tables})

if __name__=="__main__":
    for b in sys.argv[1:]:freeze(b)
