"""Route buyer language on the ten Softline targets and verify every shown offer."""
from dataclasses import dataclass,field,replace
from functools import lru_cache
import json
import re
import sys
import unicodedata
from shop_search import improve, is_catalog_title, known_heading, spoken_name
from search_progress import remember
from night_inventory import BASE,offers,target_specs

sys.path.insert(0,str(BASE))
from search_c import search as baseline_search
from search_b import normalize_offer_request, store_url
from decimal import Decimal,InvalidOperation

def norm(text):
    return unicodedata.normalize("NFKC",text).casefold().replace("ё","е").replace("‑","-").replace("–","-").replace("—","-")

ALIAS_TEXT={
    "I01":r"astra\s*linux|астр[аы]\s*линукс|(?:тех\s*поддерж\w*|сопровожд\w*)\s+(?:для\s+)?(?:astra|астр[аы])\b",
    "I02":r"(?:microsoft\s+|майкрософт\s+)?(?:office|о[ф]+ис)\s+(?:20\d{2}\s+)?(?:home\s*(?:and|&)\s*business|для\s+дома\s+и\s+бизнеса)",
    "I03":r"(?:kaspersky|касперск\w*)\s*(?:для\s+малого\s+офиса\s+)?(?:small\s*office\s*security|смол\w*\s*офис\w*\s*секьюрити)|\b(?:ksos|ксос)\b",
    "I04":r"(?:крипто[\s-]*про|crypto[\s-]*pro)\s*(?:csp|цсп|ссп)",
    "I05":r"\bany[\s-]*desk\b|\bани[\s-]*деск\b|\bэн[иэ]деск\b",
    "I06":r"(?:кибер|cyber)[\s-]*(?:б[еэ]кап|backup)\w*",
    "I07":r"(?:скан[н]?ер|scanner)[\s-]*(?:вс|vs)\b",
    "I08":r"\b(?:мтс|mts)\b(?:\s+(?:линк|link|webinar))?",
    "I09":r"(?:max\s*patrol|макс\s*патрол)(?:\s*epp)?",
    "I10":r"(?<![\w.])365(?!\w|\.\d)",
}
ALIASES={k:re.compile(v) for k,v in ALIAS_TEXT.items()}
CORRECTION=re.compile(r"\b(?:поправка|передумал[аи]?|в итоге|точнее|уточнение|вместо этого|но решили|но теперь|но в итоге|финально)\b")
CLAUSE=re.compile(r"[;!?\n]|(?<!\d)\.|\.(?!\d)|,\s*(?=(?:но|а вот|а теперь|зато|передумал))")
OPEN_ROLE=re.compile(r"пока (?:выбираем|непонятно|не понятно|выясняем|не ясно|не выбрали|не зна(?:ю|ем))|не могу пока сказать|не ясн\w*|не (?:ясно|решили|определились)|выбира(?:ю|ем) между|надо понять|еще не зна(?:ю|ем)")
CANCEL_VERB = r"(?:отменил[аи]?|отменя(?:ю|ем|й(?:те)?)|отмените)"
CANCEL_PURCHASE = re.compile(
    rf"\b(?:покупк[ауи]|заказ)\s+{CANCEL_VERB}\b|\b{CANCEL_VERB}\s+(?:покупк[ауи]|заказ)\b"
)
SUPPLY_NOUN = r"(?:лицензи|дистрибутив|продлени|техподдержк|обновлени)"
SUPPLY_CHOICE = re.compile(rf"\b({SUPPLY_NOUN})\w*\s+(?:или|либо)\s+(?:нов\w*\s+)?({SUPPLY_NOUN})\w*")
UNCONFIRMED_RIGHT=re.compile(r"прав[оа]\s+(?:перепродаж\w*|переуступк\w*|сублиценз\w*)|\bсублиценз\w*|регион активации|лицензи\w*\s+для перепродажи|(?:переда\w*|уступи\w*)\s+(?:право(?:\s+использования)?|лицензи\w*)\s+(?:друг\w*|треть\w*|дочерн\w*)")
NEGATIVE=re.compile(r"\b(?:без|не|ни|кроме|исключая)\s+(?:(?:тариф\w*|поставк\w*|вариант\w*|нужн\w*|хотим|покупа\w*|бер\w*|оформ\w*|будем)\s+)?$")
NEGATIVE_LATER=re.compile(r"^\s*(?:\w+\s+){0,2}(?:не\s+(?:под[а-я]*д[а-я]*|нуж[а-я]*|требу[а-я]*|подходит|рассматриваем|хотим|будем|станем)|отказал\w*|(?:отменил[аи]?|исключ(?:и(?:м|те|ть|ли)|ен[аоы]?))\b)")
PAST=re.compile(r"\b(?:раньше|прежде|ранее|сначала|думал[аи]?|поначалу|изначально|предварительно)\b")
STRONG_NOW=re.compile(r"\b(?:теперь|сейчас|нужн\w*|хотим|решили|покупаем|берем|оформляем|покажите|подберите|добавьте|предложите)\b")
ROLE_PHRASES={k:re.compile(v) for k,v in {
    "renew_support":r"(?:продл\w*|заканчива\w*|истека\w*|заново оформить)\b.{0,54}(?:сопровожд\w*|техподдерж\w*|поддержк\w*|техническ\w* обслужив\w*)|(?:сопровожд\w*|техподдерж\w*|поддержк\w*|техническ\w* обслужив\w*).{0,45}(?:истека\w*|заканчива\w*|продл\w*)",
    "addon":r"дополнител\w*\s+(?:одновременн\w*\s+)?(?:ip|подключ\w*|соединен\w*|сеанс\w*|сесси\w*|устройств\w*)|дополнительно.{0,34}подключ\w*|добав\w*.{0,40}(?:подключ\w*|устройств\w*|одновременн\w*\s+соединен\w*)|custom namespace|managed devices|remote workers|докуп\w*.{0,46}(?:устройств\w*|подключ\w*|ip|одновременн\w*\s+соединен\w*)|сесси\w*.{0,16}расширени\w*",
    "media":r"дистрибутив\w*|\bdvd\b|установочн\w*\s+(?:диск|носител)",
    "cross":r"(?:переход|переходим|миграци\w*|cross[ -]*grade).{0,36}(?:другого|другой|других|чужого|конкурент|антивируса)|cross[ -]*grade|перекрестн\w+\s+обновлени",
    "upgrade":r"\bобнов(?:ить|иться|лени\w*|ля\w*)|апгрейд|переход\w*.{0,30}(?:версию|верси\w*|релиз)|перейти.{0,32}(?:версию|релиз)",
    "renew":r"продл\w*|возобнов\w*.{0,20}(?:лицензи\w*|подписк\w*)",
    "support":r"тех\s*поддерж\w*|техническ\w+\s+(?:поддерж\w*|сопровожд\w*|обслужив\w*)|сертификат\w*.{0,24}сопровожд\w*|сопровожд\w*",
    "subscription":r"подписк\w*|ежемесячн\w*\s+(?:лицензи|платеж)|абонентск\w+\s+платеж|периодическ\w* опла\w* каждый месяц",
    "new":r"полн\w*\s+(?:лицензи\w*|верси\w*)|нов\w*\s+(?:лицензи\w*|покупк\w*|права)|основн\w*\s+лицензи\w*|базов\w*\s+лицензи\w*|первоначальн\w*\s+лицензи\w*|первичн\w*\s+покупк\w*|операционн\w*\s+систем\w*|самостоятельн\w+\s+.{0,15}тариф",
}.items()}
IMPLICIT={k:re.compile(v) for k,v in {
    "new":r"впервые|с нуля|никогда не (?:покупа|использо|стави)|раньше не покупа|раньше.{0,30}не защищал|нет (?:своей|действующ\w*|прошл\w*)\s+лицензи|еще ничего не приобретали|не было своей лицензии|лицензи\w* не было|перв\w* (?:закупк|комплект)|первый раз",
    "renew":r"(?:ключ|договор|лицензи\w*|подписк\w*).{0,25}(?:заканчива\w*|истека\w*|подходит к концу)|сохранить (?:действующ|текущ)\w*\s+(?:ключ|лицензи\w*)|продолжить пользоваться|кончается срок|еще год для действующ\w*\s+(?:ключ\w*|лицензи\w*)",
    "upgrade":r"перейти на эту версию|до (?:седьм\w*|нов\w*|текущ\w*)\s+(?:версии|релиза)|используем устаревш",
    "addon":r"еще (?:один|одна|одно|одну|\d+)\s+(?:одновременн\w*\s+)?(?:подключ\w*|соединен\w*|сеанс\w*|сесси\w*|ip|управляем\w*)|расширить.{0,20}(?:тариф|подключ\w*|лицензи\w*)|\bбольше\s+(?:подключени\w*|одновременн\w*\s+сеанс\w*)",
}.items()}
PRIORITY=("renew_support","addon","media","cross","upgrade","renew","support","subscription","new")
VARIANTS={
    "I01":{"orel":r"\bорел\b","voronezh":r"\bворонеж\b","smolensk":r"\bсмоленск\b"},
    "I05":{"solo":r"\bsolo\b|\bсоло\b","standard":r"\bstandard\b|\bстандарт\b","advanced":r"\badvanced\b|адванс\w*"},
    "I06":{"standard":r"стандарт\w*","advanced":r"расширен\w*","cloud":r"облачн\w*","start":r"\bстарт\b"},
    "I07":{"enterprise":r"enterprise|энтерпрайз","base":r"\bbase\b"},
    "I08":{"optimum":r"optimum\s*30|оптимум\s*30","standard":r"\bстандарт\b|\bstandard\b",
           "pro":r"(?:линк|link|тариф|вариант)\s+(?:про|pro)\b|(?:именно |нужен )(?:тариф )?(?:про|pro)\b"},
    "I10":{"personal":r"\bpersonal\b|персональн\w*|для одного","family":r"\bfamily\b|семейн\w*|для семь\w*"},
}
TITLE_VARIANTS={
    ("I01","orel"):r"\bорел\b",("I01","voronezh"):r"\bворонеж\b",("I01","smolensk"):r"\bсмоленск\b",
    ("I05","solo"):r"\bsolo\b",("I05","standard"):r"\bstandard\b",("I05","advanced"):r"\badvanced\b",
    ("I06","standard"):r"стандартн\w* редакци",("I06","advanced"):r"расширенн\w* редакци",
    ("I06","cloud"):r"облачн",("I06","start"):r"\bстарт\b",
    ("I07","enterprise"):r"\benterprise\b",("I07","base"):r"\bbase\b",
    ("I08","optimum"):r"optimum\s*30",("I08","standard"):r"\bстандарт\b",("I08","pro"):r"\bпро\b",
    ("I10","family"):r"\bfamily\b|для семьи",("I10","personal"):r"\bpersonal\b|персональн",
}
QUESTIONS={
    "role":"Что нужно оформить — новую лицензию, продление, поддержку или другой вид поставки?",
    "variant":"На каком тарифе или в какой редакции нужна поставка?",
    "family":"Какой из названных продуктов нужно подобрать?",
    "capacity":"На сколько пользователей, устройств или активов оформляется лицензия?",
    "billing":"Для сравнения нужен платёж за месяц или стоимость годового тарифа?",
    "previous_price": "Укажите прежний бюджет или диапазон цен числом.",
    "previous_version": "Укажите номер версии, которую нужно вернуть.",
}
ROLE_QUESTION={
    "I01":"Нужна лицензия на Astra Linux или сертификат технической поддержки?",
    "I03":"Это новая лицензия, продление текущей или переход с другого антивируса?",
    "I04":"Нужна лицензия на использование, обновление или установочный дистрибутив?",
    "I06":"Нужна лицензия Кибер Бэкап или сертификат сопровождения?",
    "I07":"Нужна основная лицензия, продление, обновление или дополнительные IP?",
    "I09":"Вы впервые покупаете MaxPatrol EPP или продлеваете действующую лицензию?",
}
ROLE_CATALOG={
    "new":{"Полная версия","Full"},"renew":{"Продление"},"support":{"Техподдержка"},
    "renew_support":{"Техподдержка","Продление"},"upgrade":{"Обновление"},
    "cross":{"Миграция","Перекрестное обновление"},"media":{"Дистрибутив"},
    "subscription":{"Подписка","ESD"},"addon":{"Add-on"},
}
WORD_NUM={"один":1,"одна":1,"одного":1,"одной":1,"одну":1,"одно":1,"одном":1,"одному":1,"два":2,"две":2,"двух":2,"двоих":2,"три":3,"трех":3,"троих":3,"четыре":4,"четырех":4,"четверых":4,"пять":5,"пяти":5,"пятерых":5,"шесть":6,"шести":6,"шестерых":6,"семь":7,"семи":7,"семерых":7,"восемь":8,"восьми":8,"восьмерых":8,"девять":9,"девяти":9,"десять":10,"десяти":10,"двенадцать":12,"шестнадцать":16,"шестнадцати":16}
NUM=r"(?:\d+|"+"|".join(WORD_NUM)+r")"
UNIT={
    "pc":r"пк|компьютер\w*|рабоч\w*\s+(?:мест\w*|станци\w*)",
    "user":r"пользовател\w*|человек\w*|людей",
    "asset":r"(?:ip\s+)?актив\w*",
    "gb":r"гб|gb|гигабайт\w*",
    "participant":r"участник\w*",
    "managed":r"управляем\w*\s+устройств\w*",
    "worker":r"удаленн\w*\s+(?:работник\w*|сотрудник\w*|пользовател\w*)",
}
QTY_PATTERNS={k:re.compile(rf"(?<![\w.])(\d{{1,3}}(?: \d{{3}})+|{NUM})\s+(?:{v})(?![\w.])") for k,v in UNIT.items()}
KSOS_SEATS=re.compile(rf"(?<![\w.])({NUM})\s+мест(?:а|о)?\b")
DUR=re.compile(rf"\b(?:на\s+)?({NUM})\s+(год\w*|лет|мес\w*)\b|\bна\s+(год|месяц)\b")
IF_ADDON=re.compile(r"additional concurrent|custom namespace|additional managed|remote workers")
IF_SUBSCRIPTION=re.compile(r"подписк\w*|subscription")
PRICE_CURRENCY = r"(?:тысяч\w*|тыс\.?)(?:\s*(?:руб\w*|₽))?|руб\w*|₽|[кk](?!\w)"
LIMIT=re.compile(r"(?P<op>строго дешевле|дешевле|меньше|ниже|строго дороже|дороже|не выше|не дороже|не должн\w* превышать|не более|не больше|не менее|не ниже|в пределах|уложи\w*\s+(?:только\s+)?в|(?:бюджет|лимит)(?: (?:теперь|сейчас))?(?: до)?|к (?:бюджету|лимиту)(?: в| до)?|(?:готовы?|готова|готов) (?:выделить|потратить)|можем (?:выделить|потратить)|максимум|потолок|порог|нижний предел(?: цены)?|(?:верхний )?предел(?: цены)?(?: одной позиции)?|не могу заплатить больше|выше|больше|до|от)(?:\s*[:—–-]\s*|\s+)(?P<n>[0-9][0-9 ]*(?:[.,]\d{1,2})?|"+NUM+r")\s*(?P<currency>"+PRICE_CURRENCY+r")")
LIMIT_OP={"нижний предел":"ge","нижний предел цены":"ge","строго дешевле":"lt","дешевле":"lt","меньше":"lt","ниже":"lt","строго дороже":"gt","дороже":"gt",
          "не ниже":"ge","не менее":"ge","от":"ge","выше":"gt","больше":"gt"}
POST_LIMIT=re.compile(r"(?P<n>[0-9][0-9 ]*(?:[.,]\d{1,2})?|"+NUM+r")\s*(?P<currency>"+PRICE_CURRENCY+r")\s*(?:(?:это\s+)?(?:максимум|потолок|предел)|не больше)\b")
DENY_PRICE=re.compile(r"\s*(?:(?:за\s+(?:позици\w*|единиц\w*|лицензи\w*)|никакие(?:\s+варианты)?|предложения)\s+)?(?:платить нельзя|(?:платить\s+)?не\s+(?:бер\w*|покупа\w*|заплати\w*|платим|рассматрива\w*|будем))")
DENY_QUANTITY=re.compile(r"^\s+(?:(?:покупа\w*|брать|использова\w*|оформля\w*)\s+)?(?:нельзя|не (?:покупа\w*|бер\w*|подходит)|исключен\w*)\b")
APPROVED_DEFAULTS={"I01":"new","I02":"new","I03":"new","I04":"base","I05":"base","I06":"new","I07":"new","I08":"base","I09":"renew","I10":"subscription"}
ORIGINALS={norm(x["query"]):x["id"] for x in target_specs()}
FAMILY_QUERIES={family:query for query,family in ORIGINALS.items()}
FAMILY_CONTEXT = {
    "I01": ("", r"(?:special edition|se)?"),
    "I02": (r"(?:для домашнего офиса нужен)?", ""),
    "I03": ("", ""),
    "I04": (r"(?:криптопровайдер)?", r"(?:(?:версия|версии)\s+)?5[.,]0"),
    "I05": ("", r"(?:для удаленной поддержки|для подключения к рабочему компьютеру)?"),
    "I06": (r"(?:резервное копирование)?", r"(?:от киберпротект(?:а)?)?"),
    "I08": ("", r"(?:для встреч с командой)?"),
}
BUYING_PREFIX = re.compile(
    r"^(?:пожалуйста[ ,]+)?(?:покаж(?:и|ите)(?:\s+предложения)?|найд(?:и|ите)|"
    r"подбер(?:и|ите)|ищу|нуж(?:ен|на|но|ны))\s+"
)


# Only repair an entire known product name. Keep unrelated words and every filter.
PRODUCT_NAMES = (
    "astra linux", "астра линукс", "microsoft office", "kaspersky small office security",
    "крипто про csp", "крипто про цсп", "anydesk", "кибер бэкап", "сканер вс",
    "мтс линк", "max patrol", "макс патрол", "microsoft 365",
    "microsoft office для дома и бизнеса", "office для дома и бизнеса", "офис для дома и бизнеса",
    "энидеск", "анидеск", "кибер бекап", "майкрософт 365",
)
_CANONICAL_NAMES = {
    "кибер бекап": "кибер бэкап",
    "энидеск": "anydesk",
    "анидеск": "anydesk",
}
_NAME_TOKENS = sorted((name.split() for name in PRODUCT_NAMES), key=len, reverse=True)
_NAME_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_VISUAL = str.maketrans("асеорхуктм", "aceopxyktm")
_PHONETIC = str.maketrans("арст", "arst")


def name_token_matches(word, expected, anchored):
    if word == expected:
        return True
    if not word.isalpha() or len(expected) < 3 or abs(len(word) - len(expected)) > 1:
        return False
    mixed = re.search(r"[а-я]", word) and re.search(r"[a-z]", word)
    forms = (word, word.translate(_VISUAL), word.translate(_PHONETIC)) if mixed else (word,)
    for form in forms:
        target = expected.translate(_VISUAL) if mixed and form == word.translate(_VISUAL) else expected
        if form == target:
            return True
        if len(form) == len(target):
            mismatch = [i for i, (a,b) in enumerate(zip(form,target)) if a != b]
            if len(mismatch) == 1 and len(target) >= 5:
                return True
            if len(mismatch) == 2:
                i,j = mismatch
                if j == i+1 and form[i] == target[j] and form[j] == target[i]:
                    return True
        elif len(target) >= 4 or (anchored and len(target) == 3):
            short,long = sorted((form,target),key=len)
            if any(long[:i]+long[i+1:] == short for i in range(len(long))):
                return True
    return False


@lru_cache(maxsize=256)
def buyer_query(query):
    # Fold full-width keyboard input while retaining SKU markers such as №.
    text = re.sub("[！-～]", lambda m: chr(ord(m[0]) - 0xFEE0), query)
    if text.strip().casefold() == "vnc":
        return text
    tokens = list(_NAME_WORD.finditer(text))
    edits = []
    pos = 0
    while pos < len(tokens):
        matched = []
        for name in _NAME_TOKENS:
            span = tokens[pos:pos+len(name)]
            if len(span) != len(name):
                continue
            if any(not re.fullmatch(r"[\s_‐‑–—-]+", text[a.end():b.start()]) for a,b in zip(span,span[1:])):
                continue
            words = [token[0].casefold() for token in span]
            anchored = any(w == n and len(n) >= 5 for w,n in zip(words,name))
            if all(name_token_matches(w,n,anchored) for w,n in zip(words,name)):
                matched.append(name)
        if matched:
            width = len(matched[0])
            best = {" ".join(name) for name in matched if len(name) == width}
            canonical = {_CANONICAL_NAMES.get(name, name) for name in best}
            if len(canonical) == 1:
                name, = canonical
                a,b = tokens[pos].start(),tokens[pos+width-1].end()
                if text[a:b].casefold() != name:
                    edits.append((a,b,name))
                pos += width
                continue
        pos += 1
    for a,b,name in reversed(edits):
        text = text[:a]+name+text[b:]
    return text


def unrelated_short_name(query):
    text = norm(query)
    # VNC is a remote-access protocol. Keyboard layout alone cannot identify MTS.
    if text.strip() == "vnc":
        return True
    if re.search(r"\b(?:мтс|mts)\b", text) and not re.search(r"(?:мтс|mts)[ -]+(?:линк|link|webinar)",text):
        if re.search(r"сим[ -]?карт|sim[ -]?карт|\besim\b|смартфон|для телефона|сотов\w* связ", text):
            return True
    measurement = re.search(r"(?<![\w.])365\s*(?:руб\w*|₽|минут\w*|литр\w*)", text)
    if not measurement:
        return False
    # A price alongside a real product remains a price condition.
    rest = text[:measurement.start()] + text[measurement.end():]
    if any(pattern.search(rest) for pattern in ALIASES.values()):
        return False
    if re.search(r"\b(?:sku|артикул)\b|[#№]\s*\d|(?:до|от|дешевле|дороже|бюджет)\s*$", text[:measurement.start()]):
        return False
    return not re.search(r"(?:microsoft|майкрософт|office|офис)[ -]*365\b", text)


def plain_family_query(query):
    """Canonical family for non-restrictive wording around an explicit offer name."""
    text = " ".join(norm(query).split())
    if text in ORIGINALS:
        return None
    hits = [(family, match) for family, pattern in ALIASES.items() for match in pattern.finditer(text)]
    if len(hits) != 1:
        return None
    family, match = hits[0]
    contexts = FAMILY_CONTEXT.get(family)
    if not contexts or family not in FAMILY_QUERIES:
        return None
    leading = text[:match.start()]
    prefix = BUYING_PREFIX.sub("", leading).strip()
    suffix = text[match.end():].strip()
    if not leading and not suffix and (family!="I03" or " для малого офиса " not in match.group()):
        return None
    if not re.fullmatch(contexts[0], prefix) or (suffix and not re.fullmatch(contexts[1], suffix)):
        return None
    reading = analyze(query)
    neutral = {"I02": {"year": "2024"}, "I04": {"version": "5.0"}}.get(family, {})
    if reading.ask or reading.role or reading.variant or any(
        neutral.get(key)!=value for key,value in reading.attrs.items()
    ):
        return None
    return FAMILY_QUERIES[family]
STATION_EVIDENCE={
    "197894":"https://store.softline.ru/kripto-pro/-197894/",
}
OPERATING_SYSTEMS={
    "windows":r"windows(?:\s*11|\s*10)?|виндоус|виндовс",
    "mac":r"macos|mac os(?: x)?|макос",
    "linux":r"linux|линукс",
    "ubuntu":r"ubuntu|убунту",
}
ARCHITECTURES={
    "x86":r"(?:x|х)86|\bx64\b", "elbrus":r"эльбрус",
    "arm":r"\barm(?:64)?\b|\baarch64\b", "mips":r"\bmips(?:64)?\b",
    "apple":r"\bapple (?:silicon|m[1-9](?:\s+(?:pro|max|ultra))?)\b",
    "riscv":r"\brisc[ -]?v\b|\bриск[ -]?ви\b",
}

@dataclass
class Reading:
    family:str|None
    parts:list[str]
    roles:dict[str,list[int]]=field(default_factory=dict)
    literal:str|None=None
    role:str|None=None
    ask:str|None=None
    variant:str|None=None
    attrs:dict=field(default_factory=dict)
    explicit_original:bool=False

def segments(text):
    return [s.strip(" ,.:") for s in CLAUSE.split(norm(text)) if s.strip(" ,.:")]

def matches(expr,part):
    return [m for m in expr.finditer(part) if not NEGATIVE.search(part[:m.start()].rstrip()+" ")
            and not NEGATIVE_LATER.search(part[m.end():])]

def marker_chunks(parts):
    latest=0; chosen=parts
    for i,part in enumerate(parts):
        if m:=CORRECTION.search(part) or re.fullmatch(r"отменил[аи]?",part):
            latest=i
            chosen=parts[:i]+[part[m.end():].strip(" ,.:")]+parts[i+1:]
    return latest,chosen

def roles(parts,family,start,implicit):
    admitted={}
    patterns=ROLE_PHRASES if not implicit else ROLE_PHRASES|{k:re.compile(ROLE_PHRASES[k].pattern+"|"+v.pattern) for k,v in IMPLICIT.items()}
    for i,p in enumerate(parts):
        if i<start or not p or (PAST.search(p) and not STRONG_NOW.search(p) and not re.search(r"раньше не ",p)):continue
        row=[k for k in PRIORITY if matches(patterns[k],p)]
        if re.search(r"лицензи\w* (?:уже (?:куплен\w*|есть|приобретен\w*)|действует|сохраняется)",p) and not re.search(r"нужн\w* (?:нов\w*|полн\w*|базов\w*)\s+лицензи",p):
            row=[k for k in row if k!="new"]
        if "renew_support" in row:
            row=[x for x in row if x not in ("renew","support")]
        if "cross" in row:
            row=[x for x in row if x!="upgrade"]
        if "media" in row and re.search(r"уже|только",p):
            row=[x for x in row if x!="new"]
        if family=="I07" and "addon" in row and re.search(r"дополнительн\w*\s+ip\s+(?:именно\s+)?(?:к|для)\s+продлен",p):
            row=[x for x in row if x!="renew"]
        if "support" in row and re.search(r"\b(?:куплен[ао]?|уже есть|действует|работает)\b",p):
            row=[x for x in row if x!="new"]
        if re.search(r"(?:заканчива\w*|истека\w*)\s+(?:договор .{0,20})?(?:тех|сопровожд)",p):
            row=[x for x in row if x!="renew"]
        for k in row:
            admitted.setdefault(k,[]).append(i)
    if family == "I03" and set(admitted) <= {"subscription", "renew"} and keeping_expiring_protection(parts[start:]):
        admitted = {"renew": [len(parts) - 1]}
    if family!="I06" and "renew_support" in admitted:
        admitted.setdefault("support",[]).extend(admitted.pop("renew_support"))
    if family=="I05":
        if "addon" in admitted:
            admitted.pop("new",None)
        elif "new" in admitted:
            admitted["base"]=admitted.pop("new")
    return admitted

def resolve_role(hits):
    if not hits:return None
    if len(hits)==1:return next(iter(hits))
    if "new" in hits and "support" in hits and max(hits["new"])>max(hits["support"]):
        return "new"
    if "renew_support" in hits and set(hits)<={"renew","support","renew_support"}:return "renew_support"
    if "media" in hits and set(hits)<={"new","media"}:return "media"
    if "subscription" in hits and set(hits)<={"new","subscription"}:return "subscription"
    return None

def number(raw):
    digits=raw.replace(" ","")
    return int(digits) if digits.isdecimal() else WORD_NUM.get(raw)

def duration(text):
    values=[]
    for m in DUR.finditer(text):
        n=number(m[1]) if m[1] else 1
        word=m[2] or m[3]
        if word.startswith("год") and 1900<=n<=2099:continue
        values.append(n*(12 if word.startswith(("год","лет")) else 1))
    return values[-1] if values else 12 if re.search(r"\bгодов\w*|\bеще год\b",text) else None

def variant_for(code,parts,start):
    mapping=VARIANTS.get(code,{})
    selected=[]
    for i,p in enumerate(parts):
        if i<start or (PAST.search(p) and not STRONG_NOW.search(p)):continue
        selected.extend((i,m.start(),k) for k,v in mapping.items() for m in matches(re.compile(v),p)
                        if not NEGATIVE_LATER.match(p[m.end():]) and not re.search(r"без (?:переход\w*|смены)\s+на\s+$",p[:m.start()]))
    return max(selected)[2] if selected else None

PRICE_RANGE = re.compile(
    r"\bот\s+(?P<low>\d+(?: \d{3})*(?:[.,]\d{1,2})?)\s+до\s+"
    rf"(?P<high>\d+(?: \d{{3}})*(?:[.,]\d{{1,2}})?)\s*(?P<unit>{PRICE_CURRENCY})"
)


def expand_price_range(text):
    return PRICE_RANGE.sub(r"от \g<low> \g<unit> до \g<high> \g<unit>", text)


def price_limits(text):
    text = expand_price_range(text)
    spans = list(LIMIT.finditer(text))
    if not spans:
        limit = price_limit(text)
        return [limit] if limit else []
    return [price_limit(text[(spans[i-1].end() if i else 0):
                             (spans[i+1].start() if i+1<len(spans) else len(text))])
            for i in range(len(spans))]


def price_limit(text):
    if match:=LIMIT.search(text):
        op=LIMIT_OP.get(match["op"],"le")
        if op in ("lt","gt") and (DENY_PRICE.match(text[match.end():]) or re.search(r"не (?:показыва\w*|предлага\w*) (?:мне )?$", text[:match.start()]) or re.match(r"\s+не (?:показыва\w*|предлага\w*)", text[match.end():])):
            op={"lt":"ge","gt":"le"}[op]
    elif match:=POST_LIMIT.search(text):
        op="le"
    else:
        return None
    raw = match["n"].replace(" ", "").replace(",", ".")
    amount = Decimal(WORD_NUM[raw] if raw in WORD_NUM else raw)
    if match["currency"].startswith("тыс") or match["currency"] in {"к", "k"}:
        amount*=1000
    return (op,str(amount))


RESTORE_CONDITION = re.compile(
    r"(?:давай(?:те)?\s+)?(?:верни(?:те)?|вернем|вернемся\s+к|возвращаем)"
    r"\s+(?:прежн|предыдущ)\w*\s+(?P<axis>бюджет\w*|лимит\w*|цен\w*|верси\w*)"
)
VERSION_FIELDS = {
    "I01": ("version",),
    "I02": ("year",),
    "I04": ("version", "release"),
    "I07": ("scanner_version", "upgrade_path"),
}


def restore_axis(parts):
    _, current = marker_chunks(parts)
    match = RESTORE_CONDITION.fullmatch(". ".join(current).strip(" .,:"))
    if not match:
        return None
    return "previous_version" if match["axis"].startswith("верси") else "previous_price"


def condition_snapshot(values, keys):
    return {key: values[key] for key in keys if key in values}


def same_condition(first, second, axis):
    if axis == "previous_price":
        first = {key: (op, Decimal(amount)) for key, (op, amount) in first.items()}
        second = {key: (op, Decimal(amount)) for key, (op, amount) in second.items()}
    return first == second


def restore_condition(values, axis, history, fields):
    keys = fields[axis]
    active = condition_snapshot(values, keys)
    for state in reversed(history):
        previous = condition_snapshot(state, keys)
        if previous and not same_condition(previous, active, axis):
            for key in keys:
                values.pop(key, None)
            values.update(previous)
            return
    values["missing_previous"] = axis

def attributes(code,parts,start,role,*,spans=()):
    # A correction on one axis keeps requirements from earlier clauses on other axes.
    values={}
    checkpoints = {end - 1: restore_axis(parts[begin:end]) if begin else None
                   for begin, end in spans if end > begin}
    if not any(checkpoints.values()):
        checkpoints = {}
    history = []
    fields = {"previous_price": ("price_limit", "price_floor"),
              "previous_version": VERSION_FIELDS.get(code, ())}
    for i,p in enumerate(parts):
        if not p:continue
        versions = []
        if code in ("I01", "I04"):
            # Amounts with decimal separators must not replace the software version.
            version_text = POST_LIMIT.sub(" ", LIMIT.sub(" ", expand_price_range(p)))
            versions = [m.groups() for m in re.finditer(
                r"(?<![\w.])(\d+[.,]\d+)(?:\s*(r\d+))?(?![\w.])", version_text
            ) if not NEGATIVE_LATER.match(version_text[m.end():])
                and not re.search(r"без (?:переход\w*|обновлени\w*)\s+на\s+$", version_text[:m.start()])]
        if versions:
            values["version"]=versions[-1][0].replace(",",".")
            if versions[-1][1]:values["release"]=versions[-1][1]
            else:values.pop("release",None)
        if code=="I04" and (release:=re.search(r"\b(?:релиз\w*|выпуск\w*)\s+(r\d+)\b",p)):
            values["release"]=release[1]
        if code=="I07":
            change=re.search(r"(?:с версии|с версии сканер-вс|у нас)\s*(5|пят\w*)\b.{0,36}(?:до|на)\s*(7|седьм\w*)",p)
            if change:values["upgrade_path"]=(5,7)
            else:
                release = re.search(r"\bверси(?:я|и|ю)\s*(\d+(?:[.,]\d+)?)\b", p)
                if not release:
                    release = re.search(
                        r"сканер[\s-]*вс\s*(\d+(?:[.,]\d+)?)\b(?![.,]\d|\s+(?:актив|ip|узл))", p)
                if release:
                    values["scanner_version"] = release[1].replace(",", ".")
        if code=="I02" and (years:=re.findall(r"\b20\d{2}\b",p)):values["year"]=years[-1]
        if code in ("I01","I04","I06"):
            if re.search(r"(?:физическ\w+\s+сервер\w*|\bсервер\w*\s+поставк|для сервера|на сервер|\bсервер\w*\b)",p):
                values["deployment"]="physical" if "физическ" in p else "server"
            if re.search(r"рабоч\w+\s+(?:станци|мест|пк|компьютер)",p):values["deployment"]="station"
            if re.search(r"виртуальн\w+\s+(?:машин|сервер)|\bвм\b",p):values["deployment"]="virtual"
        if code=="I01":
            for label,token in ARCHITECTURES.items():
                if matches(re.compile(token),p):values["platform"]=label
            if re.search(r"\b(?:для|на) станци\w*",p):values["deployment"]="station"
        else:
            for label,pattern in OPERATING_SYSTEMS.items():
                if matches(re.compile(r"\b(?:на|для|под|совместим\w* с|работает на|платформ\w*)\s+(?:ос\s+)?(?:"+pattern+r")\b"),p):
                    values["operating_system"]=label
        if code=="I04" and re.search(r"\b(?:для|под|на)\s+(?:astra linux|астра линукс)",p):
            values["astra_target"]=True
        if re.search(r"на русском языке|русск\w* интерфейс|интерфейс на русском",p):values["language"]="русск"
        if re.search(r"на английском языке|английск\w* интерфейс|интерфейс на английском",p):values["language"]="английск"
        unit_matches=[(m.start(),unit,number(m[1])) for unit,pat in QTY_PATTERNS.items() for m in matches(pat,p)
                      if not DENY_QUANTITY.match(p[m.end():])]
        if unit_matches:
            _,typ,n=max(unit_matches)
            values["quantity"]=(typ,n)
        elif code=="I03" and (seats:=KSOS_SEATS.search(p)):
            values["quantity"]=("pc",number(seats[1]))
        if not (code=="I05" and role=="addon" and re.search(r"уже (?:оформлен\w*|куплен\w*|приобретен\w*)",p)
                and not matches(ROLE_PHRASES["addon"],p)):
            if m:=duration(p):values["duration"]=m
        if matches(re.compile(r"бессрочн\w*|разов\w+ покупк|срок\s+(?:действи\w*\s+)?лицензи\w*\s+не ограничен"),p):
            values["perpetual"]=True
        if code=="I04" and matches(re.compile(r"\busb\b|флеш\w*"),p):
            values["media_form"]="usb"
        if code=="I04" and re.search(r"\bбез\s+(?:ру)?токен\w*", p):
            values["no_token"] = True
        if re.search(r"\bбез\s+(?:техподдерж\w*|сопровожд\w*|техническ\w* поддерж\w*)",p):
            values["no_support"]=True
        if code in ("I02", "I04"):
            if "короб" in p:values["delivery"]="box"
            if "электрон" in p:values["delivery"]="electronic"
        if code=="I05" and role=="addon":
            for tag,pattern in (("concurrent",r"подключ\w*|concurrent|одновременн\w*\s+(?:сесси\w*|сеанс\w*|соединен\w*)"),("managed",r"управляем\w*\s+устройств|managed devices"),("namespace",r"namespace"),("workers",r"remote workers|удаленных\s+работников")):
                if re.search(pattern,p):values["extension"]=tag
        if code == "I08":
            if re.search(r"(?:снимаем|отменяем) ограничение по числу участников|число участников больше не ограничение", p):
                values.pop("quantity", None)
            if re.search(r"(?:цена|платеж) за месяц при покупке на год|тариф с месячной ценой при покупке на год", p):
                values["billing_basis"] = "monthly_rate"
            elif re.search(r"(?:отдельн\w+ )?годов\w+ лицензи\w*|лицензи\w+ с годовой ценой", p):
                values["billing_basis"] = "annual"
        if code=="I08" and re.search(r"помесячн\w*.{0,30}без|без.{0,35}(?:год|покупк\w* на год)|месяц.{0,24}без год",p):
            values["without_annual"]=True
        if code=="I08" and re.search(r"годов\w+ обязательств\w+.{0,12}исключ|исключ\w*.{0,15}годов\w+ обязательств|только на (?:один |1 )?месяц",p):
            values["without_annual"]=True
        if code=="I08" and re.search(r"стоимость за весь год|полн\w* стоимость за год|итогов\w* цен\w* за год|заплачу за год|годов\w* платеж целиком|(?:сумм\w*|размер)\s+(?:един\w*\s+)?годов\w*\s+платеж\w*",p):
            values["unconfirmed_total"]=True
        if re.search(r"(?:лимит|бюджет|ограничение).{0,16}(?:отменили|сняли)|без ценового ограничения",p):
            values.pop("price_limit",None)
            values.pop("price_floor",None)
        joined=p
        if i+1<len(parts) and re.search(r"\b(?:тыс|руб)$",p):
            joined=p+" "+parts[i+1]
        for limit in price_limits(joined):
            old = values.get("price_limit")
            if limit[0] in ("ge", "gt"):
                if old and old[0] in ("le", "lt"):
                    values["price_floor"] = limit
                else:
                    values["price_limit"] = limit
            else:
                if old and old[0] in ("ge", "gt"):
                    values["price_floor"] = old
                values["price_limit"] = limit
        if re.search(r"сначала (?:дешев\w*|сам\w+ деш)|сам\w+ дешев|минимальн\w+ цен",p):values["price_order"]="min"
        if re.search(r"сначала (?:дорог\w*|сам\w+ дорог)|сам\w+ дорог|максимальн\w+ цен",p):values["price_order"]="max"
        if code=="I10" and re.search(r"\b(?:business|enterprise|business basic|business standard)\b|\bдля юрлица\b|\bдля бизнеса\b",p):
            values["other_edition"]=True
        if matches(UNCONFIRMED_RIGHT,p):
            values["unconfirmed_right"]=True
        if i in checkpoints:
            values.pop("missing_previous", None)
            if axis := checkpoints[i]:
                restore_condition(values, axis, history, fields)
            history.append(values.copy())
    if code=="I07" and not values.get("upgrade_path") and re.search(r"пят\w*.*седьм", " ".join(parts)):
        values["upgrade_path"]=(5,7)
    return values

def tariff_layout(text):
    tariffs={"family","personal","solo","standard","advanced","enterprise","optimum"}
    def change(m):
        candidate=m[0].casefold().translate(_LAYOUT)
        return candidate if candidate in tariffs else m[0]
    return re.sub(r"\b[а-яё]+\b",change,text,flags=re.I)


TARIFF_SPELLINGS = {
    "I05": ("solo", "соло", "standard", "стандарт", "advanced"),
    "I08": ("standard", "стандарт", "optimum", "оптимум"),
}


def repair_tariff(text, family):
    if family == "I10":
        return re.sub(
            r"(?i)\bдля\s+([а-я]{5,6})\b",
            lambda m: "для семьи" if name_token_matches(m[1].casefold(), "семьи", anchored=True) else m[0],
            text,
        )
    labels = TARIFF_SPELLINGS.get(family)
    if not labels:
        return text

    def replace_token(match):
        word = match[0].casefold()
        if word in labels:
            return word
        choices = [label for label in labels if name_token_matches(word, label, anchored=True)]
        return choices[0] if len(choices) == 1 else match[0]

    return _NAME_WORD.sub(replace_token, text)


def role_choice(parts):
    return any(match[1] != match[2] for part in parts for match in SUPPLY_CHOICE.finditer(part))


def dialogue_roles(parts, spans, family):
    """The latest turn about the type of purchase owns that condition."""
    for start, end in reversed(spans):
        correction, scoped = marker_chunks(parts[start:end])
        role_start = start + correction
        prefix = parts[:start] + scoped
        hits = roles(prefix, family, role_start, True)
        active = prefix[role_start:]
        if hits or role_choice(active) or any(OPEN_ROLE.search(part) for part in active):
            return hits, roles(prefix, family, role_start, False), role_start, active
    return {}, {}, 0, []


def analyze(query,reply=None,*,replies=()):
    query=tariff_layout(query)
    # An intervening refusal of a subscription still identifies the Office edition.
    query = re.sub(r"\boffice\s*,?\s*(?:но\s+)?подписку не (?:хочу|хотим|нужно)\s*,?\s*(для дома и бизнеса)\b",
                   r"Office \1 бессрочная лицензия", query, flags=re.I)
    if reply:reply=tariff_layout(reply)
    text=norm(query)
    matches_by_family=sorted((ms[0].start(),k) for k,v in ALIASES.items() if (ms:=matches(v,text)))
    if not (re.search(r"^365\b|\b(?:microsoft|майкрософт|family|personal|для семьи|семейн\w+|персональн\w+)\b",text)
            or text.strip()=="365"):
        matches_by_family=[(i,k) for i,k in matches_by_family if k!="I10"]
    if re.search(r"сим[ -]?карт|\besim\b|мобильн\w+\s+связ",text) and not re.search(r"мтс\s+линк|mts\s+link",text):
        matches_by_family=[(i,k) for i,k in matches_by_family if k!="I08"]
    if matches_by_family and matches_by_family[0][1]=="I04":
        matches_by_family=[(i,k) for i,k in matches_by_family if
                           not (k=="I01" and re.search(r"(?:для|под|на)\s+$",text[:i]))]
    family=ORIGINALS.get(text.strip()) or (matches_by_family[0][1] if matches_by_family else None)
    if not family:return Reading(None,segments(query))
    if len(matches_by_family)>1 and re.search(r"сравни\w*|выбира\w* между|\bили\b",text):
        branches=[k for _,k in matches_by_family]
        explicit=sorted((m.start(),k) for k,v in ALIASES.items() if reply and (m:=v.search(norm(reply))))
        if len(explicit)!=1:
            if reply and set(branches)=={"I02","I10"}:
                r=norm(reply)
                one=bool(matches(re.compile(r"бессрочн\w*|разов\w+ покупк|\bразово\b"),r))
                recurring=bool(matches(re.compile(r"подписк\w*|семейн\w*"),r))
                if one!=recurring:
                    return analyze(("Microsoft Office для дома и бизнеса" if one else "Microsoft 365 Family")+" "+reply)
            return Reading(family,segments(query),ask="family",attrs={"comparison":branches[:2]})
        # A reply names the one product under comparison. It starts a scoped
        # reading without attaching the other product's conditions to it.
        return analyze(reply)
    initial = segments(repair_tariff(query, family))
    raw = list(initial)
    spans = [(0, len(initial))]
    for turn in replies or ((reply,) if reply else ()):
        start = len(raw)
        raw.extend(segments(repair_tariff(tariff_layout(turn), family)))
        spans.append((start, len(raw)))
    end,parts=marker_chunks(raw)
    if reply:end=max(end,len(initial))
    if replies:
        strong, base, role_start, role_parts = dialogue_roles(raw, spans, family)
        role = resolve_role(strong)
        literal = resolve_role(base)
        reply_role = role if role_start >= len(initial) else None
    else:
        strong = roles(parts, family, end, True)
        base = roles(parts, family, end, False)
        role = resolve_role(strong)
        literal = resolve_role(base)
        reply_role = role if reply else None
        role_parts = parts[end:]
        if reply and not strong:
            strong = roles(parts, family, 0, True)
            role = resolve_role(strong)
            literal = resolve_role(roles(parts, family, 0, False))
    attrs=attributes(family,parts,end,role,spans=spans if replies else ())
    variant=variant_for(family,parts,end) or variant_for(family,parts,0)
    if family=="I06" and variant=="cloud" and not role and attrs.get("quantity",(None,))[0]=="gb":
        literal=role="subscription"
    unresolved = any(OPEN_ROLE.search(part) for part in role_parts)
    supply_choice = role_choice(role_parts)
    if missing := attrs.pop("missing_previous", None):
        ask = missing
    elif family=="I05" and role=="addon" and not variant:
        ask="variant"
    elif family=="I08" and (attrs.get("price_limit") or attrs.get("price_order")) and not variant and "quantity" not in attrs and not attrs.get("unconfirmed_total") and not attrs.get("billing_basis"):
        ask="billing"
    elif supply_choice or (unresolved and not reply_role and not (family == "I05" and role == "addon" and variant)):
        ask="role"
    elif len(strong)>1 and not role:
        ask="role"
    elif family=="I09" and not role and re.search(r"закупк|договор|лицензи|оформ\w* поставк|на какой срок",text):
        ask="role"
    else:ask=None
    if family=="I02" and attrs.get("perpetual") and role in (None,"renew"):literal=role="new"
    if family=="I10" and attrs.get("perpetual"):role="new"
    if family=="I09" and matches(re.compile(r"\bsiem\b"),text):
        attrs["other_edition"]=True
    return Reading(family,raw,strong,literal,role,ask,variant,attrs,text.strip() in ORIGINALS and not reply)

@lru_cache(maxsize=1)
def catalogue_targets():
    return {r["id"]:r for r in target_specs()}

def name(c):
    return norm(c["name"])

def row_attrs(c,unit):
    if unit=="pc" and STATION_EVIDENCE.get(c["id"])==c["url"] and name(c).endswith("на одном рабочем"):
        return {1}
    if unit=="pc" and c["id"]=="536458" and name(c).endswith("лицензия для рабочей станции"):
        return {1}
    if unit=="managed":
        hits=re.findall(r"managed devices \(bundle of (\d+)\)",name(c))
        return {int(v) for v in hits}
    if unit=="worker":
        hits=re.findall(r"remote workers \(bundle of (\d+)\)",name(c))
        return {int(v) for v in hits}
    if unit=="participant":
        hits=re.findall(r"до\s+(\d+)\s+участник",name(c))
        return {int(v) for v in hits}
    return {number(m[1]) for m in QTY_PATTERNS[unit].finditer(name(c))}

def price_within(price, limit):
    actual = Decimal(str(price))
    op, amount = limit
    bound = Decimal(amount)
    return {"lt": actual < bound, "le": actual <= bound,
            "ge": actual >= bound, "gt": actual > bound}[op]


def verified(c,reading,supply):
    family=reading.family
    title=name(c);vals=reading.attrs
    rs=set(c["params"].get("Тип лицензии",()))
    if vals.get("unconfirmed_right") or vals.get("other_edition"):return False
    if vals.get("no_support") and ("Техподдержка" in rs or re.search(r"включа\w*.{0,24}сопровожд|\bс техподдерж",title)):return False
    if vals.get("unconfirmed_total"):return False
    if vals.get("media_form")=="usb" and not re.search(r"\busb\b|флеш\w*",title):return False
    if vals.get("astra_target") and not re.search(r"для (?:astra linux|астра линукс)",title):
        return False
    if vals.get("no_token") and re.search(r"рутокен|usb[- ]?токен", title):
        return False
    if language:=vals.get("language"):
        evidence=" ".join(norm(v) for v in c["params"].get("Язык интерфейса",()))
        if not evidence:
            description=norm(c.get("description") or "")
            match=re.search(r"язык интерфейса:\s*([^•]+)",description)
            evidence=match[1] if match else ""
        if language not in evidence:return False
    if any(not price_within(c["price"], vals[key]) for key in ("price_limit", "price_floor") if key in vals):
        return False
    if family=="I05":
        addon=bool(IF_ADDON.search(title))
        if (supply in ("addon","offer"))!=addon:return False
        if addon and (key:=vals.get("extension")):
            prefix={"concurrent":"additional concurrent","managed":"additional managed","namespace":"custom namespace","workers":"remote workers"}[key]
            if prefix not in title:return False
    elif family=="I08":
        if vals.get("without_annual"):return False
        if basis := vals.get("billing_basis"):
            monthly_rate = bool(re.search(r"в месяц при покупке на год|цена за месяц", title))
            if (basis == "monthly_rate") != monthly_rate:
                return False
            if basis == "annual" and 12 not in {duration(value) for value in c["params"].get("Срок действия", [])}:
                return False
        if supply in ("renew","support","renew_support","upgrade","addon","cross","media"):return False
    elif family=="I10":
        if supply!="subscription" or vals.get("perpetual"):return False
    elif supply not in ("base","offer"):
        test=ROLE_CATALOG.get(supply,set())
        if not test:return False
        if supply=="renew_support":
            if not test<=rs:return False
        elif supply=="new":
            if not (test&rs) or rs- (test|{"Техподдержка"}):return False
        elif not test&rs:return False
        if family=="I06" and supply=="support" and rs!={"Техподдержка"}:return False
        if family=="I06" and supply=="renew" and "Техподдержка" in rs:return False

    if family=="I06" and "кибер бэкап" not in title:return False
    if reading.variant and not re.search(TITLE_VARIANTS[(family,reading.variant)],title):return False
    if family=="I04" and not vals.get("version") and not re.search(r"\b5\.0\b",title):return False
    if family=="I04" and supply=="base" and not rs & (ROLE_CATALOG["new"]|ROLE_CATALOG["upgrade"]):
        return False
    if (v:=vals.get("version")) and not re.search(r"(?<![\d.])"+re.escape(v)+r"(?![\d.])",title):
        return False
    if (v:=vals.get("release")) and not re.search(r"\b"+v+r"\b",title):
        return False
    if (year:=vals.get("year")) and not re.search(r"\b"+year+r"\b",title):return False
    if (platform:=vals.get("platform")) and not re.search(ARCHITECTURES[platform],title):
        return False
    if operating_system:=vals.get("operating_system"):
        description=norm(c.get("description") or "")
        described=re.search(r"платформа:\s*([^•]+)",description)
        evidence=described[1] if described else " ".join(norm(v) for v in c["params"].get("Платформа",()))
        if not re.search(OPERATING_SYSTEMS[operating_system],evidence):
            return False
    if family=="I01" and (wanted:=vals.get("deployment")):
        labels=[norm(v) for v in c["params"].get("Назначение",())]
        if not any(wanted=="station" and "рабочая станция" in v or wanted=="virtual" and "виртуальн" in v or wanted in ("server","physical") and "сервер" in v and "виртуальн" not in v for v in labels):
            return False
    if family in ("I04","I06") and (want:=vals.get("deployment")):
        pattern={"station":r"рабоч\w+\s+(?:мест|станци)","physical":r"физическ\w+\s+сервер", "server":r"сервер", "virtual":r"виртуальн\w+\s+(?:машин|сервер)|\bвм\b"}[want]
        sourced=family=="I04" and want=="station" and STATION_EVIDENCE.get(c["id"])==c["url"] and title.endswith("на одном рабочем")
        if not re.search(pattern,title) and not sourced:return False
    if family=="I07":
        if vals.get("upgrade_path")==(5,7) and not re.search(r"обновление до 7-й.*с версии сканер-вс 5",title):
            return False
        if version := vals.get("scanner_version"):
            exact = re.escape(version)
            if not re.search(rf"сканер[\s-]*вс\s*{exact}\b(?![.,]\d)|\b{exact}-й верси", title):
                return False
        requested=" ".join(reading.parts)
        if supply in ("new","renew") and re.search(r"инспектор|в комплекте",title) and not re.search(r"инспектор|комплект",requested):
            return False
        if supply=="addon":
            renew_requested=bool(re.search(r"(?:к|для)\s+продлен\w*",requested))
            if ("к продлению" in title)!=renew_requested:return False
    if (want:=vals.get("delivery")) and not (want=="electronic" and "электронная" in c["params"].get("Тип поставки",()) or want=="box" and "физическая" in c["params"].get("Тип поставки",())):
        return False
    if vals.get("perpetual") and not any("бессрочн" in evidence for evidence in
                                         (title, *(norm(v) for v in c["params"].get("Срок действия", [])))):
        return False
    if (q:=vals.get("quantity")):
        if family=="I10" and q[0]=="user":
            if not any(v>=q[1] for v in row_attrs(c,"user")):return False
        elif family=="I08" and q[0]=="participant":
            if not any(v>=q[1] for v in row_attrs(c,q[0])):return False
        elif q[1] not in row_attrs(c,q[0]):
            return False
    if d:=vals.get("duration"):
        if family=="I01" and supply=="support":
            actual={duration(v) for v in c["params"].get("Срок техподдержки",())}
            actual.add(duration(title))
        elif family=="I08" and c["id"]=="535950":
            actual={12} if "при покупке на год" in title else set()
        else:
            actual={duration(title)}
            actual.update(duration(t) for t in c["params"].get("Срок действия",()))
        if d not in actual:return False
    return True

def product_rows(db,family):
    domain=list(offers(db,catalogue_targets()[family]))
    if family=="I10":
        data=db.execute("select id,group_id,category_id,vendor_url,name,url,price,currency,available,params,description from offers where id='195982' and available=1").fetchone()
        if data:
            row=dict(data)
            row["params"]={k:[v] for k,v in json.loads(row["params"])}
            domain.append(row)
    for c in domain:
        try:positive=Decimal(str(c["price"]))>0
        except InvalidOperation:positive=False
        if c["currency"] in ("RUB","RUR") and positive and store_url(c["url"]):
            yield c

def result(action,read,cards=(),axis=None,source="local"):
    return dict(action=action,family=read.family,items=[c["id"] for c in cards],cards=list(cards),
                role=read.role or APPROVED_DEFAULTS.get(read.family),axis=axis,
                question=(ROLE_QUESTION.get(read.family) if axis=="role" else None) or QUESTIONS.get(axis),
                source=source,attributes=read.attrs)

def baseline(db,query,raw=None):
    reading=Reading(None,[])
    raw=raw or baseline_search(db,query)
    reading.family=analyze(query).family
    key=raw.get("clarification") or raw.get("offer_question")
    cards=raw.get("results",[])
    return result("ask" if key and not cards else "pick" if cards else "empty",reading,cards,source="baseline"),raw

def choose(db,reading,initial_cards,supply,*,checkpoint=False):
    cards=[]
    for card in product_rows(db,reading.family):
        if verified(card,reading,supply):
            cards.append(card)
            if checkpoint:remember(card)
    # No unsupported platform, tariff or feature gets inferred from price or list position.
    base_order={c["id"]:i for i,c in enumerate(initial_cards)}
    cards.sort(key=lambda c:(base_order.get(c["id"],len(base_order)),int(c["id"])))
    if reading.family=="I10" and not reading.variant:
        cards.sort(key=lambda c:c["id"]!="195981")
    if order:=reading.attrs.get("price_order"):
        cards.sort(key=lambda c:Decimal(str(c["price"])),reverse=order=="max")
    return cards[:4]

def comparison(db,keys):
    results=[]
    for key in keys:
        target=catalogue_targets()[key]["query"]
        raw=baseline_search(db,target)
        reading=analyze(target)
        if key=="I10":reading.variant="family"
        cards=choose(db,reading,raw["results"],APPROVED_DEFAULTS[key])
        if cards:
            results.append((key,cards[0]))
    return results

def verified_model(model,reading,supply):
    if not isinstance(model,dict) or set(model)!={"role","proof"} or model["role"]!=supply or supply not in reading.roles:
        return False
    proof=model["proof"]
    if not isinstance(proof,list) or not 1<=len(proof)<=3:
        return False
    if any(type(i) is not int or not 0<=i<len(reading.parts) for i in proof):
        return False
    return len(set(proof))==len(proof) and set(reading.roles[supply])<=set(proof)

_RU_KEYS = "йцукенгшщзхъфывапролджэячсмитьбюё"
_EN_KEYS = "qwertyuiop[]asdfghjkl;'zxcvbnm,." + chr(96)
_LAYOUT = str.maketrans(_EN_KEYS + _RU_KEYS, _RU_KEYS + _EN_KEYS)


def recovered_family_query(query):
    # Convert only the contiguous name span; preserve prices, versions and exclusions.
    words = list(re.finditer(r"[^\s]+", query))
    candidates = {}
    for start in range(len(words)):
        for end in range(start, min(start+4,len(words))):
            a,b = words[start].start(),words[end].end()
            original = query[a:b].casefold()
            converted = original.translate(_LAYOUT)
            if any(c.isdigit() for c in original):
                continue
            for code, pattern in ALIASES.items():
                for form in (converted, " ".join(w.translate(_LAYOUT) if i==0 else w
                                                for i,w in enumerate(original.split()))):
                    if form != original and pattern.fullmatch(norm(form)):
                        candidates.setdefault(code,query[:a]+form+query[b:])
    return next(iter(candidates.values())) if len(candidates)==1 else None


NEEDS = (
    ("remote_need", r"(?:подключ|доступ|управля)\w*.{0,36}(?:компьютер|рабоч\w* (?:пк|стол))|удаленн\w+ доступ",
     {"I05"}, "Вы выбираете программу удалённого доступа впервые или расширяете действующую лицензию?"),
    ("office_need", r"редактор\w* (?:таблиц|текст)|работ(?:а|ать)\w* с документами|офисн\w+ пакет",
     {"I02","I10"}, "Вам нужна бессрочная лицензия на один ПК или семейная подписка на несколько пользователей?"),
    ("security_need", r"антивирус|защи\w* .{0,35}от вирусов",
     {"I03","I09"}, "Это первая покупка защиты или вы продлеваете действующую лицензию?"),
    ("backup_need", r"резервн\w+ копи|восстанов\w* файл",
     {"I06"}, "Что требуется защищать — рабочий компьютер, сервер или виртуальную машину?"),
    ("webinar_need", r"\bвебинар\w*",
     {"I08"}, "Подойдёт цена за месяц при покупке на год или нужна отдельная годовая лицензия?"),
    ("signature_need", r"электронн\w+ подпис\w*|\bэцп\b",
     {"I04"}, "Где нужна лицензия для электронной подписи — на рабочем месте или на сервере?"),
    ("scanner_need", r"(?:поиск|проверк|сканир|выявл|найти|обнаруж)\w*.{0,30}уязвим",
     {"I07"}, "Нужна новая основная лицензия или продление? Укажите количество активов и срок."),
    ("os_need", r"операционн\w+ систем\w*|\bотечественн\w+ ос\b",
     {"I01"}, "Для какой архитектуры нужна операционная система — Эльбрус, x86-64 или другой?"),
    ("ink_need", r"чернил\w*.{0,45}принтер|принтер\w*.{0,45}чернил|\bчернил\w*",
     set(), "Укажите модель принтера и цвет чернил."),
)
NEED_LABELS = {
    "remote_need": "удалённый доступ", "office_need": "работу с документами",
    "security_need": "защиту от вирусов", "backup_need": "резервные копии",
    "webinar_need": "площадку для вебинаров", "signature_need": "электронную подпись",
    "scanner_need": "проверку уязвимостей", "os_need": "операционную систему",
    "ink_need": "чернила для принтера",
}
OFFICE_ONCE = re.compile(r"бессрочн\w*|разов\w*")
OFFICE_FAMILY = re.compile(r"семейн\w* (?:подписк\w*|лицензи\w*)")
CLOUD_ALLOWED = re.compile(r"разрешен\w* облак|облак\w*.{0,22}(?:разрешено|допускается|можно)|облачн\w+ подписк")
CLOUD_DENIED = re.compile(r"без облак|облак\w*.{0,30}(?:запрещ|нельзя|не разреш)|копи\w* только у нас|на сво[её]м оборудовани")


TASK_PRODUCTS = {
    "webinar_need": "МТС Линк",
    "signature_need": "КриптоПро CSP 5.0",
    "scanner_need": "СКАНЕР-ВС 7",
    "os_need": "Astra Linux Special Edition",
}
INK_COLORS = {"черн": "черный", "голуб": "голубой", "пурпур": "пурпурный", "желт": "желтый"}
INK_COLOR = re.compile(r"\b(черн(?=[аоуы])|голуб|пурпур|желт)\w*\b")
DEVICE_CODE = re.compile(r"\b[a-z]+-?\d{3,}[a-z0-9-]*\b")


def ink_for_printer(db, query, clauses, reading):
    from catalog_addons import G3410_INK_SOURCE
    from catalog_terms import one_edit
    from night_addons import fetch

    def ask(question):
        decision = result("ask", reading, axis="ink_need")
        decision["question"] = question
        return decision

    parts = segments(query) + clauses
    color = next((INK_COLORS[colors[-1][1]] for part in reversed(parts)
                  if (colors := matches(INK_COLOR, part))), None)
    model = next((codes[-1][0] for part in reversed(parts)
                  if (codes := matches(DEVICE_CODE, part))), None)
    if not model:
        return ask("Укажите модель принтера." if color else "Укажите модель принтера и цвет чернил.")

    linked = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='printer_supplies'").fetchone():
        for printer, sku in db.execute("""
            SELECT p.name, l.supply FROM printer_supplies AS l
            JOIN offers AS p ON p.id=l.printer JOIN offers AS s ON s.id=l.supply
            WHERE l.role='ink' AND s.available=1
            ORDER BY p.name, l.supply
        """):
            linked.setdefault(printer, []).append(sku)
    exact = [printer for printer in linked if model in DEVICE_CODE.findall(norm(printer))]
    if len(exact) > 1:
        return ask("Уточните производителя и полное название модели принтера.")
    if not exact:
        similar = [printer for printer in linked
                   if any(one_edit(model, code) for code in DEVICE_CODE.findall(norm(printer)))]
        if similar:
            names = ", ".join(similar[:4])
            return ask(f"Проверьте модель на корпусе принтера. В каталоге есть {names}. Какая модель указана у вас?")
        return dict(result("empty", reading, axis="ink_need"),
                    empty_reason="В каталоге пока не подтверждены совместимые чернила для этой модели принтера.")
    if not color:
        return ask("Какой цвет чернил нужен?")

    printer, = exact
    limits = attributes(None, parts, 0, None)
    by_color = {}
    for sku in linked[printer]:
        card = fetch(db, sku)
        if not card or any(not price_within(card["price"], limits[key]) for key in ("price_limit", "price_floor") if key in limits):
            continue
        colors = {norm(label) for key, label in card["params"] if key == "Цвет"}
        if len(colors) == 1 and (label := next(iter(colors))) in INK_COLORS.values():
            by_color.setdefault(label, []).append(card)
    candidates = by_color.pop(color, [])
    answer = result("pick" if candidates else "empty", reading, candidates[:4])
    if candidates:
        answer["ink_colors"] = {name: cards[0]["id"] for name, cards in by_color.items()}
        answer["ink_printer"] = printer
        if norm(printer) == "canon pixma g3410":
            answer["ink_source"] = G3410_INK_SOURCE
    return answer


def literal_needs(text):
    return [item for item in NEEDS if matches(re.compile(item[1]), text)]


def needs_for(text,*,expand=False,use_cache=False,proposal=None):
    from need_advisor import route
    found = literal_needs(text)
    if len(found)>1:
        return []
    literal=found[0][0].removesuffix("_need") if found else None
    if not literal and not expand:return []
    topic,_,_=route(text,literal,use_cache=use_cache,proposal=proposal)
    return [item for item in NEEDS if item[0]==topic+"_need"]


def discovery_choice(axis, query, clauses):
    """Interpret unnamed tasks and keep independent filters across replies."""
    transcript = ". ".join((query, *clauses))
    if axis == "office_need":
        product = None
        start = 0
        for i, part in enumerate(clauses):
            one = bool(matches(OFFICE_ONCE, part))
            family = bool(matches(OFFICE_FAMILY, part))
            if one != family:
                chosen = "Office для дома и бизнеса 2024" if one else "Microsoft 365 Family"
                if chosen != product:
                    product, start = chosen, i
        details = ". ".join(([query] if start == 0 else []) + clauses[start:])
        # A licence change replaces seats and term. Keep the common budget.
        if start:
            previous = attributes("I02", segments(query) + clauses[:start], 0, None)
            current = attributes("I02", clauses[start:], 0, None)
            budget_removed = re.search(
                r"(?:лимит|бюджет|ограничение).{0,16}(?:отменили|сняли)|без ценового ограничения", details)
            if "price_limit" in previous and "price_limit" not in current and not budget_removed:
                for key in ("price_floor", "price_limit"):
                    if key in previous:
                        op, amount = previous[key]
                        bound = {"le": "до", "lt": "дешевле", "ge": "от", "gt": "дороже"}[op]
                        details += f". {bound} {amount} рублей"
        return product, details, None
    if axis == "remote_need":
        parts = segments(transcript)
        role, start = None, 0
        new_license = re.compile(r"покупаем впервые|первая покупка|впервые|новая лицензия")
        for i, part in enumerate(parts):
            if matches(ROLE_PHRASES["addon"], part):
                next_role = "addon"
            elif matches(new_license, part):
                next_role = "base"
            else:
                continue
            if next_role != role:
                start = i if role else 0
                role = next_role
        details = ". ".join(parts[start:])
        reading = analyze("AnyDesk. " + details)
        if role == "addon" or reading.role == "addon":
            return "AnyDesk", details, None
        if role == "base" and reading.variant:
            return "AnyDesk", details, None
        if role == "base":
            return None, details, "Какой тариф нужен — Solo, Standard или Advanced?"
        return None, transcript, "Это новая лицензия или расширение? Для расширения укажите число сеансов и действующий тариф."
    if axis == "security_need":
        hints = analyze("Kaspersky Small Office Security. " + transcript)
        if hints.role == "renew":
            return None, transcript, "Как называется антивирус, лицензию которого вы продлеваете?"
        if hints.role == "new" or re.search(r"первая покупка|покупаем впервые", transcript):
            if hints.attrs.get("quantity") and hints.attrs.get("duration"):
                return "Kaspersky Small Office Security. Новая лицензия", transcript, None
            return None, transcript, "Сколько компьютеров нужно защитить и на какой срок?"
        return None, transcript, None
    if axis in TASK_PRODUCTS:
        product = TASK_PRODUCTS[axis]
        reading = analyze(product + ". " + transcript)
        if axis == "webinar_need":
            ready = bool(reading.attrs.get("billing_basis") or reading.variant)
        elif axis == "signature_need":
            ready = bool(reading.attrs.get("deployment"))
            if not reading.role and not reading.ask:
                product += ". Новая лицензия"
        elif axis == "scanner_need":
            ready = bool(reading.role and reading.attrs.get("quantity") and reading.attrs.get("duration"))
        else:
            ready = bool(reading.attrs.get("platform"))
        return product if ready else None, transcript, None
    location = None
    for part in segments(transcript):
        if CLOUD_DENIED.search(part):
            location = "local"
        elif matches(CLOUD_ALLOWED, part):
            location = "cloud"
    if location == "local":
        return None, transcript, ""
    hints = analyze("Кибер Бэкап Облачный. " + transcript)
    target_known = hints.attrs.get("quantity") or hints.attrs.get("deployment")
    if target_known and location == "cloud":
        return "Кибер Бэкап Облачный", transcript, None
    if target_known:
        return None, transcript, "Где нужно хранить копию — на своём оборудовании или в облаке?"
    return None, transcript, None


def recover_unrecognized_name(query):
    installed = bool(re.search(r"\b(?:установлен|используем|пользуемся)\w*\b",norm(query)))
    return recovered_family_query(query) or spoken_name(query,installed=installed)


LICENCE_EXPIRY = re.compile(
    r"\b(?:лицензи|подписк|договор|ключ)\w*[^.!?]{0,45}"
    r"\b(?:истека|заканчива|конча|подход\w* к концу)\w*"
    r"|\b(?:истека|заканчива|конча)\w*[^.!?]{0,30}"
    r"\b(?:лицензи|подписк|договор|ключ)\w*"
)
KEEP_ENTITLEMENT = re.compile(
    r"\b(?:продолж\w*\s+(?:пользова|работа)\w*"
    r"|(?:сохран|остав)\w*[^.!?]{0,35}(?:тот же|ту же|действующ|нынешн|текущ)"
    r"|еще\s+(?:на\s+)?(?:один\s+)?(?:год|месяц|срок))\b"
)
LICENCE_SUBJECT = re.compile(r"\b(?:лицензи|антивирус|подписк|прав[ао]\b|программ|ключ)\w*")
ACTIVE_ENTITLEMENT = re.compile(
    r"\b(?:уже\s+(?:работа|установ|пользу|действу|есть)\w*"
    r"|(?:действующ|текущ|нынешн)\w*\s+(?:лицензи|подписк|программ)\w*)"
)
EXTENDED_TERM = re.compile(r"\bеще\s+(?:на\s+)?(?:один\s+)?(?:год|месяц|срок)\b")


ENDPOINT = re.compile(
    r"\b(?:рабоч\w*\s+(?:станци|компьютер|пк|мест)|конечн\w*\s+точ|"
    r"(?:компьютер|ноутбук|пк)\w*\s+(?:сотрудник|офис)|корпоративн\w*\s+(?:пк|ноутбук|компьютер))"
)
PROTECTION = re.compile(r"\b(?:защит|антивирус)\w*")
ENDING = re.compile(r"\b(?:истек|истеч|заканчива|конча|истека|подход\w* к концу)\w*")
KEEP_PROTECTION = re.compile(r"\b(?:сохран|остав|продолж)\w*|без (?:смены|замены|перерыва)")
EXTEND_PROTECTION = re.compile(r"\b(?:пролонгиров|пролонгаци)\w*|оплатить (?:защиту )?на следующ\w* (?:год|период)")
DECLINED_RENEWAL = re.compile(r"\b(?:не (?:хотим |будем |нужно )?продл\w*|продл\w*[^.!?]{0,40}не (?:будем|нужно|хотим))")
INSTALLED = re.compile(r"\b(?:установлен|покупали|использу|работает|стоит|действующ|действует)\w*")


# Expiry and the decision to keep coverage often occur in separate sentences.
COVERAGE = re.compile(r"\b(?:защит|лицензи|подписк|ключ|антивирус|срок)\w*|\bправа?\b")
CONTINUE_COVERAGE = re.compile(
    r"\b(?:ту же|та же|той же|тот же|этой же|прежн\w*|остав\w*|сохран\w*|продолжа\w*)"
    r"|без (?:смены|замены|перерыва)|еще (?:на )?(?:один )?(?:год|12 месяцев)"
)


def keeping_expiring_protection(parts):
    current = [p for p in parts if not PAST.search(p) or STRONG_NOW.search(p)]
    if any(matches(IMPLICIT["new"], p) or DECLINED_RENEWAL.search(p)
           or re.search(r"\bне (?:хотим |будем )?(?:остав|сохран|продолжа)\w*", p) for p in current):
        return False
    expires = any(matches(ENDING, p) and (COVERAGE.search(p) or ALIASES["I03"].search(p)) for p in current)
    return expires and any(matches(CONTINUE_COVERAGE, p) for p in current)


def unnamed_renewal(text):
    parts = segments(text)
    supply = roles(parts,None,0,True)
    endpoint = ENDPOINT.search(text) and PROTECTION.search(text)
    if not (LICENCE_SUBJECT.search(text) or PROTECTION.search(text)) or set(supply) & {"new","cross","upgrade","support","renew_support","addon"}:
        return False
    if any(matches(CANCEL_PURCHASE,part) for part in parts):
        return False
    if PROTECTION.search(text) and keeping_expiring_protection(parts):
        return True
    explicit = "renew" in supply
    expiring = any(matches(LICENCE_EXPIRY,part) for part in parts)
    continuing = any(matches(KEEP_ENTITLEMENT,part) for part in parts)
    extension = EXTENDED_TERM.search(text) and any(matches(ACTIVE_ENTITLEMENT,part) for part in parts)
    if endpoint and DECLINED_RENEWAL.search(text):
        return False
    if endpoint and any(matches(EXTEND_PROTECTION, part) for part in parts):
        return True
    if endpoint and any(matches(KEEP_PROTECTION, part) for part in parts):
        if any(matches(ENDING, part) for part in parts) or (EXTENDED_TERM.search(text) and INSTALLED.search(text)):
            return True
    return bool(explicit or continuing and (expiring or extension))


def evaluate(db,query,*,reply=None,replies=(),model=None,initial=None,need_proposal=None):
    query = buyer_query(normalize_offer_request(query))
    if unrelated_short_name(query) and not reply:
        decision = result("empty", Reading(None, []))
        decision["empty_reason"] = "Укажите полное название продукта или опишите, что требуется подобрать."
        return dict(prior=decision, rules=decision, hybrid=decision, local=decision, trace={})
    original_query=query
    latest = segments(reply) if reply else []
    if latest and matches(CANCEL_PURCHASE, latest[-1]):
        decision = result("empty", analyze(query))
        decision["purchase_cancelled"] = True
        return dict(prior=decision,rules=decision,hybrid=decision,local=decision,trace={})
    from purchase_capabilities import capability, decision_for
    combined = norm(" ".join((query, *(replies or ([reply] if reply else [])))))
    kind = capability(combined)
    if kind and (capability_answer := decision_for(db, combined, analyze(query, reply=reply, replies=replies), kind, replies[-1] if replies else reply)):
        return dict(prior=capability_answer, rules=capability_answer, hybrid=capability_answer,
                    local=capability_answer, trace={})
    from fragment_search import candidates
    from shop_search import index
    probe=query+(" :: "+reply if reply else "")
    if candidates(index(db),query):
        raw=improve(db,probe,baseline_search)
        if raw.get("fragment_count"):
            decision,_=baseline(db,probe,raw)
            if raw.get("fragment_same_name"):
                decision["candidate_queries"]=raw["candidate_queries"]
                decision["candidate_labels"]=raw["candidate_labels"]
            if raw.get("fragment_question"):
                decision["action"]="ask"
                decision["axis"]="fragment"
                decision["question"]=raw["fragment_question"]
            return dict(prior=decision,rules=decision,hybrid=decision,local=decision,trace={})
    if not analyze(query).family:
        query = recover_unrecognized_name(query)
    if not reply and original_query!=query and initial is None and known_heading(db,original_query):
        literal=baseline_search(db,original_query)
        if is_catalog_title(original_query,literal["results"]):
            preserved,_=baseline(db,original_query,literal)
            return dict(prior=preserved,rules=preserved,hybrid=preserved,local=preserved,trace={})
    family_query = plain_family_query(query) if not reply else None
    if initial is not None:
        raw = initial
    elif analyze(query).family:
        raw = baseline_search(db, family_query or query)
    else:
        raw = improve(db, query, baseline_search)
    prior,_=baseline(db,query,raw)
    if not reply and raw["interpretation"]["mode"]=="catalog_title" and raw["results"]:
        return dict(prior=prior,rules=prior,hybrid=prior,local=prior,trace={})
    if raw["interpretation"]["mode"]=="exact_id":
        from sku_request import qualified_sku
        decision=qualified_sku(db,original_query+(". "+reply if reply else ""),raw)
        if decision is not None:return dict(prior=prior,rules=decision,hybrid=decision,local=decision,trace={})
    reading=analyze(query,reply=reply,replies=replies)
    text = norm(query)
    if not reply and not reading.explicit_original and is_catalog_title(original_query,raw["results"]):
        return dict(prior=prior,rules=prior,hybrid=prior,local=prior,trace={})
    if reading.family=="I05" and re.search(r"(?:подключать|управлять) компьютер(?:ы|ами) не (?:нужно|требуется)",text):
        decision=result("empty",reading)
        return dict(prior=prior,rules=decision,hybrid=decision,local=decision,trace={})
    if not reading.family:
        if unnamed_renewal(text):
            spoken = spoken_name(reply or "",installed=True)
            named = analyze(spoken)
            families = {family for family,pattern in ALIASES.items()
                        if pattern.search(norm(reply or "")) or pattern.search(norm(spoken))}
            reply_roles = roles(latest,named.family,0,True)
            ambiguous = matches(OPEN_ROLE,norm(reply or "")) or re.search(r"\bто ли\b",norm(reply or ""))
            if named.family and len(families)==1 and not ambiguous:
                if set(reply_roles) & {"new","cross","upgrade","addon","support","renew_support"}:
                    return evaluate(db,spoken)
                scoped = evaluate(db, spoken + ". Продление лицензии. " + query)["local"]
                cards = [card for card in scoped["cards"]
                         if set(card["params"].get("Тип лицензии",())) == ROLE_CATALOG["renew"]]
                scoped = dict(scoped,action="pick" if cards else "empty",cards=cards,
                              items=[card["id"] for card in cards])
                decision = scoped
            else:
                decision = result("ask",reading,axis="product")
                decision["question"] = "Какой продукт у вас уже установлен?"
            decision["needs_dialogue"] = True
            return dict(prior=prior, rules=decision, local=decision, hybrid=decision, trace={})

        expand=not any(raw.get(k) for k in ("results","candidate_queries","clarification","offer_question"))
        found = literal_needs(text) or needs_for(text, expand=expand)
        advised = False
        if not found and expand:
            found = needs_for(text, expand=True, use_cache=True, proposal=need_proposal)
            advised = bool(found)

        def discovery_result(decision):
            decision["needs_dialogue"] = True
            return dict(prior=prior, rules=decision if not advised else prior,
                        local=decision if not advised else prior, hybrid=decision,
                        trace={"need_model": advised})

        details = latest
        explain = query
        if len(found) > 1:
            selected = []
            for part in latest:
                selected = [item for item in literal_needs(part) if item in found]
                if len(selected) == 1:
                    break
            if len(selected) != 1:
                decision = result("ask", reading, axis="task")
                labels = " или ".join(NEED_LABELS[axis] for axis, *_ in found)
                decision["question"] = f"Что подбираем сначала — {labels}?"
                return discovery_result(decision)
            found = selected
            explain = ""
        if found:
            axis, _, families, question = found[0]
            if axis == "ink_need":
                return discovery_result(ink_for_printer(db, explain, details, reading))
            named = analyze(reply or "")
            if named.family in families:
                scoped = evaluate(db, (explain + ". " if explain else "") + reply)
                return discovery_result(scoped["local"])
            if reply:
                product, constraints, followup = discovery_choice(axis, explain, details)
                if product:
                    candidate = evaluate(db, product + ". " + constraints)["local"]
                    candidate["discovery"] = product.split(". ")[0]
                    return discovery_result(candidate)
                if followup == "":
                    decision = result("empty", reading, axis=axis)
                    decision["empty_reason"] = "В демонстрационном каталоге не удалось подтвердить хранение копий только на вашем оборудовании."
                    return discovery_result(decision)
                question = followup or question
            decision = result("ask", reading, axis=axis)
            decision["question"] = question
            return discovery_result(decision)
    if not reading.family:
        if raw.get("spelling_prompt"):
            prior["spelling_prompt"]=raw["spelling_prompt"]
        if raw.get("candidate_queries"):
            prior["candidate_queries"]=raw["candidate_queries"]
            if raw.get("candidate_labels"):
                prior["candidate_labels"]=raw["candidate_labels"]
                prior["question"]=raw["consultation_note"]
        return dict(prior=prior,rules=prior,hybrid=prior,local=prior,trace={})
    if reading.ask:
        impossible = (reading.family == "I09" and reading.ask == "role" and bool(reading.attrs)
                      and not choose(db, reading, (), APPROVED_DEFAULTS[reading.family]))
        decision=result("empty" if impossible else "ask",reading,axis=None if impossible else reading.ask)
        if set(reading.attrs.get("comparison",()))=={"I02","I10"}:
            decision["question"]="Нужна разовая лицензия на один ПК или подписка для нескольких пользователей?"
        return dict(prior=prior,rules=decision,hybrid=decision,local=decision,trace={"roles":reading.roles})
    scope=reading.role or APPROVED_DEFAULTS[reading.family]
    deterministic=reading.literal or APPROVED_DEFAULTS[reading.family]
    # Keep one commercial interpretation across filters and cite only exact price-bearing catalogue offers.
    if reading.explicit_original:
        deterministic=scope=APPROVED_DEFAULTS[reading.family]
    local_cards=choose(db,reading,raw["results"],scope,checkpoint=True)
    alternative = None
    limit = reading.attrs.get("price_limit")
    if not local_cards and limit and limit[0] in ("le", "lt"):
        ceiling = Decimal(limit[1])
        other = replace(reading, attrs={k:v for k,v in reading.attrs.items() if k != "price_limit"})
        eligible = (c for c in product_rows(db, reading.family) if verified(c, other, scope)
                    and ceiling < Decimal(str(c["price"])) <= ceiling * Decimal("1.10"))
        alternative = min(eligible, key=lambda c: (Decimal(str(c["price"])), c["id"]), default=None)
    simple_cards=choose(db,reading,raw["results"],deterministic)
    local=result("pick" if local_cards else "empty",reading,local_cards)
    if alternative:
        local["budget_alternative"] = alternative
    if reading.role and deterministic!=reading.role:
        rules=result("ask",reading,axis="role",source="rules")
    else:
        rules=result("pick" if simple_cards else "empty",replace(reading,role=deterministic),simple_cards,source="rules")
    hybrid=rules
    used=False
    if verified_model(model,reading,scope):
        hybrid={**local,"source":"protected_model"}
        used=True
    return dict(prior=prior,rules=rules,hybrid=hybrid,local=local,trace={"roles":reading.roles,"model_used":used})
