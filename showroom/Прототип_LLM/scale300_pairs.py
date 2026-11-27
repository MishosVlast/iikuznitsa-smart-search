"""Two selected offers. A language model can select the comparison axis only."""
import json
import hashlib
import re
import random
from contextlib import closing
from scale300_data import WORK,read_db,price
from scale300_index import title_parts
from search_b import interpret,verify,store_url,LICENSE_DURATION,exact_count

PROMPT="""Classify the decisive issue in this synthetic buyer's latest request about two locally selected items. Reply with only {"focus":code}. Choose price (listed amount), rights (license type or right to use), support (service/support period), platform (architecture/platform compatibility), seats (covered users/devices), addon (accessory or extra purchase), task (goal too vague), or license_term (duration of the right to use). Do not provide facts or guess suitability."""
# Different phrasings on distinct products in each split.
TASKS={
 "dev":[
 ("price","Оба мне подходят. За какой из этих двух артикулов попросят меньше денег?"),
 ("rights","Покупаем с нуля. Как отличить право пользоваться продуктом от простого продления?"),
 ("support","После внедрения понадобятся ответы инженеров. Как долго они входят в эти договоры?"),
 ("platform","Прежде всего важно, что запустится на нашей архитектуре. Что указано для обеих позиций?"),
 ("seats","Хочу понять, на сколько сотрудников хватит каждой позиции."),
 ("addon","Нам велели вместе с основной позицией взять что-нибудь ещё. Чем это обосновано?"),
 ("task","Вот две карточки. Какую брать? О задаче мы пока не поговорили."),
 ("license_term","Меня интересует, сколько действует само право работать с программой."),
 ],
 "val":[
 ("price","На этом шаге закупки сравним только суммы строк, без оценки пригодности."),
 ("rights","Если никакой базы у нас ещё нет, какая запись действительно даст право начать пользоваться?"),
 ("support","Деньги сейчас не важны. Когда по каждой из двух позиций перестанут принимать обращения в техслужбу?"),
 ("platform","Закупщик сравнил цены. Я отвечаю за то, чтобы продукт работал на нашей аппаратной платформе."),
 ("seats","Планируем выдать доступ коллегам. Какая численность коллектива покрывается одной покупкой?"),
 ("addon","В корзине уже оба артикула. Есть основание добавить к ним третий как обязательный?"),
 ("task","У нас выбор между двумя позициями. С чего начать, если требования от отдела ещё не пришли?"),
 ("license_term","Время реакции инженеров не спрашивал. Когда закончится разрешение пользоваться программой?"),
 ],
 "test":[
 ("price","Спорим о достоинствах, но для сметы мне нужна лишь меньшая сумма из двух."),
 ("rights","Предыдущего договора вообще не было. Что в карточках свидетельствует, что покупатель сможет начать использование?"),
 ("support","После покупки мы захотим обращаться к специалистам поставщика. До какого момента это предусмотрено?"),
 ("platform","Коллега выбрал дешевле. Меня волнует, для каких машин заявлена работа каждого продукта."),
 ("seats","Бухгалтер просит число рабочих мест, которые можно обеспечить одной позицией."),
 ("addon","Менеджер настаивает на дополнительной покупке. Есть ли доказательство, что она требуется вместе с выбранным?"),
 ("task","У отдела нет сформулированной потребности. Помогите начать сравнение двух кандидатов."),
 ("license_term","Больше всего тревожит день, после которого само использование ПО перестанет быть разрешено."),
 ]}
def main():
    folder=WORK/"pairs"; folder.mkdir(exist_ok=True)
    cases=json.loads((WORK/"manifest.json").read_text())
    rng=random.Random(260811); used=set(); records=[]
    with closing(read_db()) as db:
        for split,templates in TASKS.items():
            sample=[r for r in cases if r["split"]==split]
            rng.shuffle(sample)
            i=0
            for r in sample:
                if r["sku"] in used:continue
                right=None
                for sku,g in db.execute("""SELECT id,group_id FROM offers WHERE category_id=? AND available=1
                    AND group_id IS NOT NULL AND group_id!=? ORDER BY (vendor=?) DESC,id""",(r["category"],r["group"],r["vendor"])):
                    if sku not in used and sku!=r["sku"]:
                        right=sku;break
                if right is None:continue
                used.update((r["sku"],right))
                k=i%8
                axis,text=templates[k]
                records.append(dict(id=r["id"],split=split,left=r["sku"],right=right,template=k,masked=text,oracle=axis))
                i+=1
                if i==24:break
            assert i==24
    with (folder/"manifest.json").open("x") as fp:json.dump(records,fp,ensure_ascii=False,indent=2)
    (folder/"manifest.sha256").write_text(hashlib.sha256((folder/"manifest.json").read_bytes()).hexdigest())

def read_card(db,sku):
    row=db.execute("SELECT id,group_id,name,url,params,available,price,currency FROM offers WHERE id=?",(sku,)).fetchone()
    if not row:return None
    card,reason=verify(row[:6],interpret(sku,sku))
    if not card:return None
    card["price"]=str(price(row[6])) if row[7] in ("RUR","RUB") and price(row[6]) is not None else None
    return card

def rule_focus(text):
    s=text.casefold()
    for code,pattern in (
        ("license_term",r"сколько действует|срок.{0,15}(прав|лицензи)|когда закончится разрешение"),
        ("rights",r"лицензи|продлени|право пользова|с нуля"),
        ("support",r"инженер|поддержк|техслужб"),("platform",r"архитектур|платформ|совместим"),
        ("seats",r"число мест|сколько (сотрудник|пользовател)|устройств"),
        ("addon",r"дополнени|аксессуар|носитель|вместе с"),
        ("price",r"сумм|дешев|цен|денег")):
        if re.search(pattern,s):return code
    return "task"

def explain(db,left,right,buyer,raw=None,finish=None):
    cards=[read_card(db,sku) for sku in (left,right)]
    if left==right or any(c is None for c in cards):return "unknown","Уточните два разных доступных артикула.","local"
    focus=rule_focus(buyer);route="rules"
    if raw is not None and finish=="stop":
        try:
            p=json.loads(raw)
            if set(p)=={"focus"} and p["focus"] in {code for code,_ in TASKS["dev"]}:
                focus=p["focus"]; route="model"
        except (TypeError,ValueError):pass
    if focus=="task":return focus,"Какую задачу должны решить обе позиции и какое условие для вас обязательно?",route
    if focus=="addon":return focus,"Совместный выбор двух карточек сам по себе не подтверждает обязательное дополнение. Для подбора назовите конкретный комплект и условие использования.",route
    values=[]
    evidence_count=0
    for c in cards:
        if focus=="price":v=c["price"]+" ₽" if c["price"] else ""
        elif focus=="support":v=", ".join(c["support_term"])
        elif focus=="platform":v=", ".join(c["architecture"])
        elif focus=="rights":v=c["role"] or ""
        elif focus=="seats":
            m=exact_count(c["name"].casefold());v=m.group() if m else ""
        else:
            v=", ".join(sorted({m.group() for m in LICENSE_DURATION.finditer(c["name"].casefold())}))
        evidence_count+=bool(v)
        values.append(f"SKU {c['id']} — {v or 'сведения не подтверждены'}")
    labels={"price":"Цена доступной позиции","support":"Срок поддержки","rights":"Тип лицензии по каталогу",
        "platform":"Заявленная архитектура или платформа","seats":"Количество по карточке","license_term":"Срок лицензии по названию"}
    result=labels[focus]+". "+". ".join(values)+"."
    if focus=="price" and all(c["price"] for c in cards):
        x,y=[price(c["price"]) for c in cards]
        result+=" Цены равны." if x==y else f" Ниже цена SKU {cards[0 if x<y else 1]['id']}."
    if focus=="rights":result+=" Возможность покупки без прежней лицензии требует явного основания в условиях поставщика."
    if focus=="platform":result+=" Для вывода о совместимости нужны точная конфигурация и подтверждение поставщика."
    if evidence_count<2 and focus in ("support","license_term","seats"):
        result+=" Запросите у поставщика "+{"support":"срок обслуживания","license_term":"срок права использования","seats":"число лицензируемых мест"}[focus]+" для позиции без подтверждения."
    return focus,result,route
if __name__=="__main__":main()
