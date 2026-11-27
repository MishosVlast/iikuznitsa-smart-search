"""One protected model decision per frozen commercial buyer wording."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import re
import sqlite3

from night_inventory import OUT
from night_policy import ALIASES,analyze,segments, norm
from night_ten_fixtures import read
from trio_data import put_sealed
from role_gate_provider import send_checked
from reply9_audit import rub
from scale300_score import pct

SYSTEM="""Покупатель выбирает вид поставки ПО. Продукт заменён условной меткой, X скрывает слово. Определи только запрошенный сейчас вид поставки; не ищи товар и не утверждай факт наличия. Верни короткий JSON {"role":"unclear","proof":[]}. Роли: new (новая полная лицензия), renew (продление действующей лицензии), support (сопровождение без новой лицензии), renew_support (продление сопровождения), upgrade (переход на новую версию того же продукта), cross (переход с другого продукта), media (дистрибутив), addon (дополнительная опция к купленному тарифу), subscription (явно запрошенная подписка), base (базовый тариф), unclear (роль явно не установлена). Продукт Q01 — операционная система, Q02 — офисный комплект, Q03 — защита, Q04 — криптографический провайдер, Q05 — удалённый доступ, Q06 — резервное копирование, Q07 — сканер, Q08 — встречи, Q09 — защита рабочих станций, Q10 — офисная подписка. Для Q05 тариф с нуля — base, для Q08 оформляемый тариф без иной роли — base. Лицензия уже есть не означает, что требуется продление; покупают именно то, о чём просят. Пропусти отрицания, исправленное прежнее желание и описания чужих действий. При нескольких возможных ролях и без окончательного ответа верни unclear. В proof копируй ключи фраз p01 и т. п., которые подтверждают выбранную роль. Можно не больше трёх ключей. Для unclear используй []."""
ACTIVE=frozenset("new renew support renew_support upgrade cross media addon subscription base unclear".split())
# Literal approved lexemes and canonical markers only. Unknown input never leaves the machine.
WORDS=frozenset("""
я мы вам мне уже пока еще только и или не нет без есть да ни за с до на для от при по в к из а но
раньше сейчас теперь сегодня потом завтра итого итоге вместо этого то чтобы именно нужен нужна нужно нужны
новая новой новую первое первый впервые с нуля никогда сразу прежний текущий действующий старый
раз раньше прежней прежнюю прошлой действующей активна действительна работает действует остается еще
покупали покупать купили приобрели приобретали хотим хотят хотели думали решаем решили выбираем выбираю
передумали поправка точнее финально покупать покупаем покупку купить оформить поставку брать берем
лицензия лицензии лицензию лицензией лицензий ключ ключа система систему программа программу право права
использование использования сами самой сама весь сама пользоваться продолжить сохранять сохранить
полная полную основная основную базовую базовая самостоятельную самостоятельный полную начальную
техническое техническая техническую технической поддержку поддержка поддержки сопровождение сопровождения
техподдержка техподдержки техподдержкой сертификат договор договора обслуживания обслуживание сервис
истек заканчивается истекает истекают кончается подходит к концу затухает продлить продление продления
продлевать возобновить возобновление продляем пролонгировать пролонгация продолжать закончился кончился
обновить обновиться обновление обновлению обновляем переход перейти новую новая версию версии версией релиза
релиз релизу другого другой конкурента конкурентов стороннего прежнего отличного тот же другой чужой
дистрибутив дистрибутива dvd диск носитель установочный установить установка скачивание установку
оплата подписка подписку подписки подписчик ежемесячный ежемесячная поштучно годовая годовой по
одно еще одновременно дополнительное дополнительный дополнительных опция пакет модуль расширение
тариф тарифу тарифа подключение подключения управляемых устройств устройства пространство
вариант редакция редакцию режим сервер серверная серверная станция рабочая рабочую месту месте
семья семьи семейной семейная персональная персональной нескольким несколько бессрочная бессрочно бессрочный
непонятно понять ясно неизвестно знаю знаем сказать назвали выбираю между требуется возможно либо
правка уточнение нету либо подтверждение уточнить верно продукт антивирус защита защите база базовый
ключи сертификата срок срочно покупка запас списке вид виды права коробка электронная
""".split())
NORMALIZED=(
    (r"продл[а-я]{1,14}","продлить"),(r"(?:тех)?поддерж[а-я]{1,14}","поддержка"),
    (r"сопровожд[а-я]{1,14}","сопровождение"),(r"лицензи[а-я]{0,8}","лицензия"),
    (r"сертификат[а-я]{0,8}","сертификат"),(r"действующ[а-я]{0,8}","действующий"),
    (r"заканчива[а-я]{0,8}|истека[а-я]{0,8}","заканчивается"),(r"приобр[а-я]{0,12}","покупали"),
    (r"обнов[а-я]{0,12}","обновить"),(r"переход[а-я]{0,8}","переход"),
    (r"дополнител[а-я]{0,10}|докуп[а-я]{0,10}","дополнительный"),(r"подключ[а-я]{0,12}","подключение"),
    (r"подпис[а-я]{0,10}","подписка"),(r"бессроч[а-я]{0,10}","бессрочная"),
    (r"перв[а-я]{0,10}","первый"),(r"реш[а-я]{0,8}","решили"),(r"выбира[а-я]{0,8}","выбираем"),
    (r"ост[а-я]{0,8}","остается"),(r"чуж[а-я]{0,6}|друг[а-я]{0,6}","другой"),
    (r"носител[а-я]{0,6}","носитель"),(r"установ[а-я]{0,10}","установка"),
)
NORMALIZED=tuple((re.compile(p),v) for p,v in NORMALIZED)
def packet(text):
    r=analyze(text)
    if not r.family:raise ValueError("unscoped synthetic request")
    parts=[]
    for p in segments(text):
        for k,pattern in ALIASES.items():
            p=pattern.sub(" продукт ",p)
        row=[]
        for token in re.findall(r"[а-яa-z]+",p):
            if token in WORDS:kept=token
            else:kept=next((v for pattern,v in NORMALIZED if pattern.fullmatch(token)),"X")
            if kept!="X" or row[-1:]!=["X"]:row.append(kept)
        parts.append(row)
    if not parts or sum(map(len,parts))>160:raise ValueError("request outside limits")
    doc=dict(family="Q"+r.family[1:],clauses={f"p{i+1:02}":p for i,p in enumerate(parts)})
    payload=json.dumps(doc,ensure_ascii=False,separators=(",",":"))
    return payload,hashlib.sha256((SYSTEM+"\n"+payload).encode()).hexdigest(),parts

def parse(raw,parts):
    try:
        decision=json.loads(raw["raw"]) if raw.get("finish")=="stop" else None
    except (ValueError,TypeError,KeyError):return None
    if not isinstance(decision,dict) or set(decision)!={"role","proof"} or not isinstance(decision["role"],str) or decision["role"] not in ACTIVE:
        return None
    evidence=decision["proof"]
    keys={f"p{i+1:02}":i for i in range(len(parts))}
    if not isinstance(evidence,list) or len(evidence)>3 or any(type(k) is not str or k not in keys for k in evidence):
        return None
    if len(set(evidence))!=len(evidence) or (decision["role"]=="unclear")!=(not evidence):return None
    return dict(role=decision["role"],proof=[keys[k] for k in evidence])

def prepare(batch):
    result=[]
    for r in read(batch,"inputs"):
        _,sha,_=packet(r["query"])
        result.append(dict(id=r["id"],sha=sha))
    assert 0<len(result)<=60
    return result

def run(batch,live=False):
    folder=OUT/("provider-"+batch)
    folder.mkdir(exist_ok=True)
    jobs=prepare(batch)
    if not live:
        put_sealed(OUT/f"{batch}-provider-plan.json",jobs)
        print(batch,len(jobs),len({x["sha"] for x in jobs}),flush=True)
        return
    assert jobs==read(batch,"provider-plan")
    with (folder/"opened").open("x"):pass
    queries={r["id"]:r["query"] for r in read(batch,"inputs")}
    old_ledgers={}
    for previous in OUT.glob("provider-*"):
        if previous==folder or not (previous/"usage.sqlite").exists():continue
        with closing(sqlite3.connect(previous/"usage.sqlite")) as db:
            old_ledgers.update({h:json.loads(p) for h,p in db.execute("select sha,payload from calls") if p})
    def invoke(row):
        payload,sha,parts=packet(queries[row["id"]])
        assert sha==row["sha"]
        if sha in old_ledgers:
            result=old_ledgers[sha];origin="prior"
        else:
            cap=3600 if len((SYSTEM+payload).encode())<=3300 else 2250
            result,origin,_=send_checked(SYSTEM,payload,sha,live,out=folder,max_tokens=cap)
        return {**row,"model":parse(result,parts),"origin":origin}
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(invoke,jobs))
    put_sealed(OUT/f"{batch}-model-first.json",rows)
    print(batch,len(rows),sum(r["model"] is not None for r in rows),flush=True)

def costs(batch):
    folder=OUT/("provider-"+batch)
    with closing(sqlite3.connect(folder/"usage.sqlite")) as db:
        records={h:json.loads(v) if v else {} for h,v in db.execute("select sha,payload from calls")}
    valid=[r for r in records.values() if r.get("usage")]
    completed=[r["ms"] for r in valid if r.get("finish")=="stop"]
    return dict(calls=len(records),with_usage=len(valid),reserve=3*(len(records)-len(valid)),
                rub=round(sum(rub(r["usage"]) for r in valid),6),
                ms=[pct(completed,p) for p in (.5,.95)],
                input=sum(r["usage"]["prompt_tokens"] for r in valid),
                output=sum(r["usage"]["completion_tokens"] for r in valid),
                cached=sum(r["usage"].get("prompt_tokens_details",{}).get("cached_tokens",0) for r in valid),
                states=dict(Counter(r.get("finish") or str(r.get("status",r.get("error"))) for r in records.values())))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("batch")
    p.add_argument("--live",action="store_true")
    args=p.parse_args()
    run(args.batch,args.live)
