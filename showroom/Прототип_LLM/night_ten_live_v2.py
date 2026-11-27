"""Paired protected formats, followed by one independent release round."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import random
import re
import sqlite3

from night_inventory import OUT
from night_policy import ALIASES,analyze,segments
from night_ten_fixtures import read
from night_ten_live import WORDS,NORMALIZED,SYSTEM as OLD_SYSTEM,packet as old_packet,parse
from role_gate_provider import send_checked
from trio_data import put_sealed

SYSTEM="""Покупатель подбирает программное обеспечение. Порядок фраз важен. X — скрытое слово, ЗАПРОС означает имя товара, ТАРИФ означает названную редакцию или тариф, РАСШИРЕНИЕ обозначает явно названную платную опцию. Определи вид поставки сейчас. Верни короткий JSON {"role":"unclear","proof":[]}. Действия: new — новая полная лицензия, renew — продлить действующую, support — техническая поддержка отдельным сертификатом, renew_support — продлить сопровождение, upgrade — перейти на новую версию того же продукта, cross — перейти с другого продукта, media — дистрибутив, addon — расширение, subscription — подписка, base — самостоятельный тариф, unclear — покупатель ещё не выбрал вид поставки. У Q01 продление обслуживания означает support. У Q06 различай покупку программы и продление сопровождения. У Q05 предлагаемая опция означает addon, самостоятельный тариф означает base. У Q08 названный тариф означает base. У Q10 выбор семейного или персонального тарифа означает subscription. У Q02 отдельная электронная или разовая лицензия означает new. Из фразы «уже лицензия» нельзя вывести продление. Определяй, что хотят приобрести сейчас. Исправленная первоначальная просьба не действует. Вопрос, отрицание и открытый выбор сами не подтверждают запрос. Не утверждай наличие, совместимость или цену. В proof копируй до трёх ключей фраз вроде p02, которые прямо подтверждают ответ. Для unclear используй []."""
MORE=frozenset("""
обновляемый дальше сохраним продолжим действовал закончится оплачено платёж разовый разовая покупки
предыдущего предыдущая обновиться обновления действующего другая другой антивируса защита защите
установочный установочного одноразовая установка права оформили оформили учёт куплен куплена
переоформить переоформляем перезапустить заплатили заплачено подтверждено обслуживать обслуживания
перестанет истекает скоро продолжаем продлеваем сохраняем продлений первичная первоначальная
раньше приобретали защищали какой каком если то то ли нужен требуется заявка
конечные пользователей компьютеров копий рабочих продлением уже куплен действует установлен
выбирали выясняем определились отменяем сохранилась после потом первоначально изначально решили
""".split())
PLACEHOLDERS=(
    (r"remote workers|custom namespace|managed devices|additional concurrent"," РАСШИРЕНИЕ "),
    (r"\b(?:solo|advanced|standard|enterprise|optimum|personal|family)\b|\b(?:семейн\w*|персональн\w*|стандарт\w*|расширенн\w*)\b"," ТАРИФ "),
)
ALLOWED=WORDS|MORE|{"ЗАПРОС","ТАРИФ","РАСШИРЕНИЕ","X"}

def packet(text):
    reading=analyze(text)
    if not reading.family:raise ValueError("unscoped synthetic request")
    parts=[]
    for part in segments(text):
        for expression in ALIASES.values():
            part=expression.sub(" ЗАПРОС ",part)
        for expression,tag in PLACEHOLDERS:
            part=re.sub(expression,tag,part)
        row=[]
        for token in re.findall(r"[а-яa-zА-Я]+",part):
            if token in ALLOWED:kept=token
            else:kept=next((v for pattern,v in NORMALIZED if pattern.fullmatch(token)),"X")
            if kept!="X" or row[-1:]!=["X"]:row.append(kept)
        parts.append(row)
    if not parts or sum(map(len,parts))>160 or any(x not in ALLOWED for p in parts for x in p):
        raise ValueError("invalid protected request")
    body=json.dumps({"family":"Q"+reading.family[1:],"clauses":{f"p{i+1:02}":v for i,v in enumerate(parts)}},
                    ensure_ascii=False,separators=(",",":"))
    return body,hashlib.sha256((SYSTEM+"\n"+body).encode()).hexdigest(),parts

def data_for(query,arm):
    if arm=="old":
        body,sha,parts=old_packet(query)
        return OLD_SYSTEM,body,sha,parts
    body,sha,parts=packet(query)
    return SYSTEM,body,sha,parts

def jobs(batch):
    result=[]
    for row in read(batch,"inputs"):
        for arm in (("old","new") if batch=="C" else ("new",)):
            _,_,sha,_=data_for(row["query"],arm)
            result.append(dict(id=row["id"],arm=arm,sha=sha))
    random.Random(26112754).shuffle(result)
    assert len(result)==60
    return result

def run(batch,live=False):
    planned=jobs(batch)
    if not live:
        put_sealed(OUT/f"{batch}-provider-plan.json",planned)
        print(batch,len(planned),len({x["sha"] for x in planned}),flush=True)
        return
    assert planned==read(batch,"provider-plan")
    folder=OUT/("provider-"+batch)
    folder.mkdir(exist_ok=True)
    with (folder/"opened").open("x"):pass
    queries={r["id"]:r["query"] for r in read(batch,"inputs")}
    prior={}
    for previous in OUT.glob("provider-*"):
        if previous==folder or not (previous/"usage.sqlite").exists():continue
        with closing(sqlite3.connect(previous/"usage.sqlite")) as db:
            prior.update({h:json.loads(p) for h,p in db.execute("select sha,payload from calls") if p})
    def one(j):
        system,body,sha,parts=data_for(queries[j["id"]],j["arm"])
        assert sha==j["sha"]
        if sha in prior:raw,origin=prior[sha],"prior"
        else:
            cap=3600 if len((system+body).encode())<=3300 else 2250
            raw,origin,_=send_checked(system,body,sha,True,out=folder,max_tokens=cap)
        return {**j,"model":parse(raw,parts),"origin":origin}
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(one,planned))
    put_sealed(OUT/f"{batch}-model-formats.json",rows)
    put_sealed(OUT/f"{batch}-model-first.json",[r for r in rows if r["arm"]=="new"])
    print(batch,len(rows),sum(r["model"] is not None for r in rows),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("batch",choices=("C","E"))
    p.add_argument("--live",action="store_true")
    args=p.parse_args()
    run(args.batch,args.live)
