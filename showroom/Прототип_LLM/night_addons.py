"""Show reviewed task add-ons only after choosing the exact Softline base SKU."""
import hashlib
import json
from pathlib import Path
from contextlib import closing
from decimal import Decimal,InvalidOperation
from night_inventory import OUT,ROOT,open_catalog,put_sealed
from night_policy import store_url
from search_c import search as catalog_search

SOURCES={
    "I02":("офис","Microsoft Office для дома и бизнеса"),
    "I03":("антивирус","kaspersky small office security"),
    "I04":("электронная-подпись","крипто про csp 5.0"),
    "I05":("удалённый-доступ","anydesk"),
    "I06":("резервное-копирование","кибер бэкап"),
    "I07":("сканеры-уязвимостей","сканер-вс"),
    "I08":("видеовстречи","мтс"),
    "I09":("защита-рабочих-станций","max patrol"),
    "I10":("офис","365"),
}
def fetch(db,sku):
    row=db.execute("select id, name, url, available, price, currency, group_id, params from offers where id=?",(sku,)).fetchone()
    if not row or not row["available"] or row["currency"] not in ("RUB","RUR") or not store_url(row["url"]):
        return None
    try:
        if Decimal(str(row["price"]))<=0:return None
    except InvalidOperation:return None
    data=dict(row)
    data["params"]=json.loads(row["params"] or "[]")
    return data

def prepare():
    data={}
    with closing(open_catalog()) as db:
        for family,(root,label) in SOURCES.items():
            path=ROOT/"_данные"/"допродажи"/root/"результаты.json"
            raw=path.read_bytes()
            r=next(x for x in json.loads(raw) if x.get("query")==label)
            base=fetch(db,r["base"]["id"])
            assert base and base["name"]==r["base"]["name"]
            choices=[]
            for x in r["choices"]:
                card=fetch(db,x["id"])
                assert card and x["name"]==card["name"] and x["url"]==card["url"]
                choices.append(x)
            data[base["id"]]=dict(family=family,base_name=base["name"],base_url=base["url"],
                                  source=str(path.relative_to(ROOT)),sha256=hashlib.sha256(raw).hexdigest(),
                                  kind="reviewed_tasks",choices=choices)
    put_sealed(OUT/"addons-reviewed.json",data)
    print("reviewed",len(data),sum(len(x["choices"]) for x in data.values()),flush=True)

def selection(db, query, decision, selected):
    if decision["action"] != "pick" or selected not in decision["items"] or not fetch(db, selected):
        return None
    result = catalog_search(db, selected, recommendation_query=query)
    if [card["id"] for card in result["results"]] != [selected]:
        return None
    return result


def suggest(db,query,decision,selected):
    result = selection(db,query,decision,selected)
    related = (result or {}).get("recommendation", {})
    choices = list(related.get("choices", []))
    if related.get("status") == "shown":
        choices = [dict(related["card"], task="Хранение ключа электронной подписи",
                        reason=related["condition"], source=related["source"])]
    found=[]
    for c in choices:
        card=fetch(db,c["id"])
        if not card or card["id"] == selected or card["url"]!=c["url"]:
            continue
        found.append(dict(id=card["id"],name=c.get("display_name",card["name"]),url=card["url"],
                          price=card["price"],currency=card["currency"],task=c.get("task"),reason=c["reason"],
                          source=c.get("source"),kind=c.get("kind")))
    return found

if __name__=="__main__":prepare()
