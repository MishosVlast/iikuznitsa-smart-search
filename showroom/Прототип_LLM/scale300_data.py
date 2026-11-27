"""Fixed SKU sampling and independent local family/price oracle."""
import hashlib
import json
import random
import sqlite3
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "_данные/llm/scale300"
COMMON = ROOT / "_данные/масштаб-2000"
CATALOG = COMMON / "полный-индекс.sqlite"
def read_db(path=CATALOG):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2))
def price(value):
    try:
        p=Decimal(value)
        return p if p.is_finite() and p>0 else None
    except (ArithmeticError,TypeError):
        return None

# All amounts are fictional buyer budgets, drawn independently of catalog prices.
PATTERNS = [
 ("Найдите {x}. Сколько стоит самый доступный вариант?", "min",None,False),
 ("Хочу {x}. В смету помещается максимум {b} рублей. Начните с дешёвого.", "min","le",False),
 ("Ищу {x}, строго дешевле {b} рублей. Какой самый недорогой?", "min","lt",False),
 ("Для закупки {x} одобрили {b} рублей включительно. Покажите самый дорогой из доступных в этих пределах.", "max","le",False),
 ("По {x} интересуют варианты от {b} рублей включительно. Выберите ближайший к нижней границе.", "min","ge",False),
 ("Среди предложений {x} дороже {b} рублей хочу наименее дорогое.", "min","gt",False),
 ("Приценивался к {x} с лимитом {old}, но его сняли. Покажите самый дешёвый.", "min",None,False),
 ("Для {x} первоначально было {old} рублей. Теперь потолок {b} рублей включительно. Начните с самого дешёвого.", "min","le",False),
 ("Интересует {x} для уже купленной системы. Подтвердите совместимость, модель системы я пока не назвал.", "clarify",None,True),
 ("Сравните цены на {x}. Верхнюю планку пока не задали, покажите самый дорогой доступный вариант.", "max",None,False),
]
def prepare():
    manifest=WORK/"manifest.json"
    with manifest.open("x") as fp:
        source=json.loads((COMMON/"запросы.json").read_text())
        by_sku={}
        for sku,kind,q,_ in source:
            by_sku.setdefault(sku,{})[kind]=q
        rng=random.Random(26111933)
        with read_db(COMMON/"срез.sqlite") as db:
            candidates=list(db.execute("select id,group_id,category_id,vendor from offers where available=1 and group_id is not null order by id"))
        rng.shuffle(candidates)
        chosen=[]; groups=set()
        for item in candidates:
            if item[1] not in groups and item[0] in by_sku:
                chosen.append(item);groups.add(item[1])
            if len(chosen)==300:break
        assert len(chosen)==len(groups)==300
        budgets=[500,1500,5000,10000,20000,35000,50000,75000,150000,300000]
        cases=[]
        for i,(sku,g,cat,vendor) in enumerate(chosen):
            kind=("name","swap","omit")[(i//10+i%10)%3]
            if kind not in by_sku[sku]:kind="name"
            q=by_sku[sku][kind]
            template,order,op,clarify=PATTERNS[i%10]
            b=rng.choice(budgets); old=b*2+1000
            utterance=template.format(x="Продукт X",b=b,old=old)
            cases.append(dict(id=i,split=("dev","val","test")[i//100],sku=sku,group=g,category=cat,vendor=vendor,kind=kind,
                query=template.format(x=q,b=b,old=old),product=q,masked=utterance,
                oracle=dict(order=order,op=op or "none",amount=b if op else 0)))
        json.dump(cases,fp,ensure_ascii=False,indent=2)
    (WORK/"manifest.sha256").write_text(hashlib.sha256(manifest.read_bytes()).hexdigest())
if __name__=="__main__":
    prepare()
