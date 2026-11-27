"""Close-vocabulary egress for free buyer questions about a selected pair."""
import re
import json
import hashlib
from scale300_data import WORK
from scale300_pairs import TASKS
# Only the codes on the left can leave this machine. Never include a match string.
VOCAB={
 "payments":r"ден[ье]|денег|плат[иие]|кошел|смет|бюджет|рубл|цен[аыуе]|ценник|сумм|дешев|дорог|стоимост|прайс|расход",
 "prior_contract":r"предыдущ|прежн|раньше|продлен|с нуля|первичн|впервые|базов.{0,5}лиценз",
 "right_to_use":r"прав[оа]|разрешени|пользовать|использован|лиценз|законн",
 "expiry":r"срок|долго|когда|сколько времени|момент|скольк.{0,6}действ|законч|истеч|навсегда|период|\bдень\b|длит",
 "service":r"инженер|поддержк|сопровож|специалист|обращен|техслужб|помощ|техни[кч]|заявк",
 "machine":r"машин|архитектур|платформ|желез|процессор|запуст|систем|совместим|конфигурац",
 "workforce":r"коллег|сотрудник|рабоч.{0,6}мест|устройств|компьютер|человек|команд|штат|коллектив|пользовател|персонал|мест[аоу]",
 "extra_purchase":r"дополнительн|докупить|аксессуар|трети|третий|вместе с|комплект|приложени.{0,8}корзин|отдельн.{0,8}покуп",
 "business_need":r"задач|требован|потребност|услови|критери|\bцел(?:ь|и|ью|ей|ям|ями|ях)\b|ориентир",
 "no":r"\bне\b|\bнет\b|без |неважн|отложим",
 "priority":r"главн|важн|лишь|только|волну|интересу|в первую очередь|прежде всего|на самом деле|зато|именно",
 "choose":r"сравн|выби|побед|определ",
}
SIGNAL_PROMPT="""Infer the buyer's latest comparison priority from a sequence of anonymized ordered concept codes. Clauses are in chronological order. A rejected priority is not the target. Output only JSON {"focus":code}: price, rights, support, platform, seats, addon, task, license_term. task if no specific criterion. Distinguish duration of support from duration of permission to use."""
def signals(text):
    sentences=re.split(r"[.!?;\n]+|\b(?:но|однако|зато)\b",text[:1200].casefold().replace("ё","е"))
    clauses=[]
    for sentence in sentences:
        hits=sorted((m.start(),k) for k,pattern in VOCAB.items() for m in re.finditer(pattern,sentence))
        codes=[]
        for _,code in hits:
            if not codes or code!=codes[-1]:codes.append(code)
        if codes:clauses.append(codes[:16])
    return clauses[-5:]
def encode_signals(clauses):
    if not isinstance(clauses,list) or len(clauses)>5:raise ValueError("invalid clauses")
    if not all(isinstance(c,list) and 0<len(c)<=16 and all(isinstance(v,str) and v in VOCAB for v in c) for c in clauses):
        raise ValueError("unknown concept")
    return json.dumps(clauses,separators=(",",":"))
NEW=[
 ("price","Чтобы закончить смету, покажите, какой из двух ценников ниже."),
 ("rights","Покупаем впервые. Есть ли у нас основание начать использование ПО после оплаты?"),
 ("support","Мне нужна дата, когда инженеры перестанут разбирать наши обращения."),
 ("platform","Для какого процессора заявлена работа каждой позиции?"),
 ("seats","Сколько человек из нашего штата можно обеспечить одним артикулом?"),
 ("addon","Есть смысл докупить к этому ещё что-то или корзина уже полная?"),
 ("task","В отделе ещё спорят, какая у проекта цель. Как подступиться к выбору?"),
 ("license_term","Интересует период, в который законно использовать программу."),
 ("price","Совместимость проверили. Теперь важна только стоимость по каталогу."),
 ("rights","Техподдержка понятна. При покупке с нуля будет ли право использовать программу?"),
 ("support","Лицензия и её срок понятны. Меня тревожит, сколько времени ответят на заявку."),
 ("platform","Коллегам хватит мест. А запустится ли это на нашем железе?"),
 ("seats","Деньги согласованы. Скажите, все ли сотрудники смогут пользоваться по одной позиции?"),
 ("addon","Мне сравнили цены, но зачем требуют докупить ещё один компонент?"),
 ("task","Вариантов всего два, а требования и бизнес-задачу нам ещё не назвали."),
 ("license_term","Период сопровождения разобрали. А когда истечёт само разрешение на использование?"),
 ("price","Со сроком вопросов нет. Сравните строки по расходам."),
 ("rights","Как узнать, что артикул даёт первичную лицензию и не требует прежней?"),
 ("support","Сколько времени будет доступна помощь специалистов по этим договорам?"),
 ("platform","Нам важны системные требования, особенно поддерживаемая архитектура."),
 ("seats","Меня интересует допустимое число пользователей, а не бюджет."),
 ("addon","Точно ли необходима дополнительная покупка к выбранным артикулам?"),
 ("task","Мне прислали два названия и не описали потребность. Какой вопрос задать отделу?"),
 ("license_term","Разрешение пользоваться бессрочное или имеет срок?"),
]
def prepare():
    cases=json.loads((WORK/"pairs/manifest.json").read_text())
    rows=[]
    for q,(axis,text) in zip([q for q in cases if q["split"]=="test"],NEW):
        rows.append(dict(id=q["id"],split="test",left=q["left"],right=q["right"],buyer=text,masked=encode_signals(signals(text)),oracle=axis))
    assert len(rows)==24
    folder=WORK/"signals";folder.mkdir(exist_ok=True)
    with (folder/"manifest.json").open("x") as f:json.dump(rows,f,ensure_ascii=False,indent=2)
    (folder/"manifest.sha256").write_text(hashlib.sha256((folder/"manifest.json").read_bytes()).hexdigest())
if __name__=="__main__":prepare()
