"""Audit the customer workbook and ten target scopes against the read-only catalogue."""
import hashlib
import json
from pathlib import Path
import runpy
import sqlite3
import sys
import time
from collections import Counter
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"_данные"/"llm"/"ночной-цикл"/"ten"
BASE=OUT/"baseline"
CATALOG=ROOT/"_данные"/"модель"/"релиз-полный.sqlite"
IMPORT=ROOT/"_данные"/"каталог"/"приёмка-A"/"повторный-импорт.sqlite"
ORIGINAL_GOLD=ROOT/"_данные"/"замер-abc"/"Эталон.json"
BENCH=ROOT/"_данные"/"замер-abc-после"/"замер.py"
REVISION="566f07998f771e084c6e109656d360cc19851bc5"
FIELDS=("id","group_id","category_id","vendor_url","name","url","price","currency","available","params","description")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def put_sealed(path,body):
    data=json.dumps(body,ensure_ascii=False,indent=2).encode()
    if path.exists() and path.read_bytes()!=data:raise ValueError(f"{path.name} already frozen")
    path.write_bytes(data)
    path.with_suffix(".sha256").write_text(digest(data))

def export_workbook():
    import openpyxl
    xlsx=next((ROOT/"Исходники от заказчика").rglob("Выборка поисковых запросов.xlsx"))
    with xlsx.open("rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
    workbook=openpyxl.load_workbook(xlsx,read_only=True,data_only=True)
    try:
        assert len(workbook.worksheets)==1
        rows=[(i,str(a).strip(),str(b).strip()) for i,(a,b) in enumerate(workbook.active.values,1)]
        assert len(rows)==11 and all(data[1] and data[2].startswith("https://store.softline.ru/") for data in rows[1:])
    finally:workbook.close()
    targets=json.loads(ORIGINAL_GOLD.read_bytes())["cases"]
    originals=[r for r in targets if r["set"]=="исходные"]
    assert rows[1:]==[(r["xlsx_row"],r["query"],r["expected_url"]) for r in originals]
    data=dict(input_workbook=xlsx.name,sha256=sha,targets=originals)
    (OUT/"targets.json").write_text(json.dumps(data,ensure_ascii=False,indent=2))
    return originals

def target_specs():
    return json.loads((OUT/"targets.json").read_bytes())["targets"]

def open_catalog(path=CATALOG):
    db=sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def verified_scope(case):
    scope=case["scope_filter"]
    if scope not in {"group_id=?","vendor_url=? and category_id=?","vendor_url=?"}:
        raise ValueError(f"Unknown customer boundary {scope}")
    return scope

def offers(db,case):
    rows=db.execute("select "+", ".join(FIELDS)+" from offers where "+verified_scope(case)+
                    " and available=1 order by cast(id as integer)",case["scope_params"])
    for row in rows:
        rec=dict(row)
        params={}
        for key,val in json.loads(rec["params"] or "[]"):
            if val and val not in ("другое или отсутствует",):
                vals=params.setdefault(key,[])
                if val not in vals:vals.append(val)
        rec["params"]=params
        yield rec

def collect():
    specs=target_specs()
    h=runpy.run_path(str(BENCH))
    from search_c import search
    result=[]
    with closing(open_catalog()) as db,closing(open_catalog(IMPORT)) as second:
        for case in specs:
            family=list(offers(db,case))
            assert [r["id"] for r in family]==[r["id"] for r in offers(second,case)],case["id"]
            start=time.monotonic()
            raw=search(db,case["query"])
            elapsed=(time.monotonic()-start)*1000
            stats=h["score"](db,case,"C",raw,elapsed,None)
            stats.pop("raw_response",None)
            ids=scored=[x["id"] for x in raw["results"]]
            assert ids==[x["id"] for x in search(second,case["query"])["results"]]
            roles=Counter("/".join(x["params"].get("Тип лицензии",[])) or "не задано" for x in family)
            dims={key:Counter(value for r in family for value in r["params"].get(key,[]))
                 for key in ("Тип лицензии","Назначение","Версия","Платформа","Срок лицензии","Срок техподдержки","Количество пользователей","Тип продукта","Тип поставки","К-во узлов")}
            payload=dict(target=case["id"],qualified=stats["qualified_at_1"],enough=stats["enough_qualified"],
                         ids=scored,available=len(family),roles=dict(roles),facets={k:dict(v) for k,v in dims.items()},
                         result=raw,qualified_catalog_skus=case["qualified_catalog_skus"])
            result.append(payload)
            (OUT/(case["id"]+"-cards.json")).write_text(json.dumps(family,ensure_ascii=False,indent=2))
            print(case["id"],len(family),ids,dict(roles),flush=True)
        n,n_available=db.execute("select count(*),sum(available) from offers").fetchone()
    (OUT/"inventory.json").write_text(json.dumps(dict(revision=REVISION,total=n,available=n_available,cases=result),ensure_ascii=False,indent=2))
    assert all(r["qualified"] and r["enough"] for r in result)

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="workbook":export_workbook()
    else:
        sys.path.insert(0,str(BASE))
        collect()
