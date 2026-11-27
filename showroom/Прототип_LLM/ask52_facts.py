"""Local, auditable facets for a single clarification. No target or buyer fields."""
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from scale300_search import store_url

QUESTIONS = {
    "topic":"Какую конкретную тему или практическую операцию вы хотите освоить?",
    "course":"Как называется нужный курс или какая учебная программа вам нужна?",
    "purpose":"Какую задачу вы собираетесь решать этой программой?",
    "edition":"Какая редакция или линейка продукта нужна?",
    "level":"На какой класс или уровень подготовки рассчитан материал?",
    "audience":"Для кого приобретается продукт?",
    "format":"В каком виде вам нужна поставка или учебный материал?",
    "role":"Вы покупаете впервые, продлеваете действующее право или меняете прежнюю лицензию?",
    "term":"На какой срок нужно право использования?",
    "quantity":"Сколько мест или единиц должно покрывать предложение и что именно вы считаете?",
    "vendor":"Производителя, чьё решение нужно, уже выбрали?",
    "language":"На каком языке нужен материал или интерфейс?",
}
UNKNOWN=re.compile(r"^(?:другое или отсутствует|не определен[оа]?|не указано|нет данных|-)$",re.I)
def parts(text):
    return [s.strip(" «».,—–-") for s in re.split(r"[,;:()]",text or "") if s.strip(" «».,—–-")]

def read_cards(db,groups):
    cards={}
    for group in groups:
        for sku in group:
            row=db.execute("SELECT id,group_id,name,vendor,params,url FROM offers WHERE id=? AND available=1",(sku,)).fetchone()
            if not row or not store_url(row[5]):continue
            params=defaultdict(set)
            for k,v in json.loads(row[4] or "[]"):
                if v and not UNKNOWN.fullmatch(v.strip()):params[k].add(v.strip())
            cards[sku]=dict(id=sku,group=row[1],name=row[2] or "",vendor=row[3] or "",params=params)
    return cards

TERM=re.compile(r"(?:лицензи[яию]|подписк[аи]|продлени[ея](?:\s+expired)?)\s+на\s+(\d+\s*(?:год(?:а|ов)?|лет|мес(?:яц\w*)?))",re.I)
COUNTS=re.compile(r"\b\d+\s*[-–]?\s*(?:рабоч\w*\s+мест\w*|пользовател\w*|устройств\w*|пк\b|cpu\b|процессор\w*|сокет\w*|канал\w*)",re.I)
EDITION=re.compile(r"\b(?:standard|стандарт|ultimate|team|single|enterprise|корп|проф|professional|pro|studio|lite|basic|full server|floating|non-floating|standalone|сдо[- ]версия|базовая версия)\b",re.I)
LEVEL=re.compile(r"\b(?:[1-9]|1[01])(?:\s*[-–]\s*(?:[1-9]|1[01]))?\s*(?:-?й\s*)?класс\w*",re.I)
def values(card,axis):
    n,p=card["name"],card["params"]
    frag=parts(n)
    edu=bool(re.search("курс|учеб|школ|класс|тесты|игров|таблиц|DVD ОС",n,re.I))
    def param(*names):
        return {v for key in names for v in p.get(key,()) if v and not UNKNOWN.fullmatch(v)}
    if axis=="vendor": result={card["vendor"]}
    elif axis=="term": result=param("Срок действия")|set(TERM.findall(n))
    elif axis=="quantity":result=set(COUNTS.findall(n))
    elif axis=="role":result=param("Тип лицензии")
    elif axis=="audience":result=param("Пользователь","Тип организации")
    elif axis=="format":
        result=param("Способ доставки","Тип поставки")|set(re.findall(r"сетевая версия|коробочная версия|с носителем|DVD|тесты|СДО[- ]версия|базовая версия",n,re.I))
    elif axis=="level":result=set(LEVEL.findall(n))
    elif axis=="language":result=param("Язык интерфейса","Язык")
    elif axis=="edition":
        result=param("Версия","Редакция")|set(EDITION.findall(n))
        if not edu:
            # Product line is a possible answer for an ambiguous vendor prefix.
            clean=re.sub(r"^(?:inc\.?|ltd\.?|llc\.?)\s*","",(frag[1] if len(frag)>1 and "," in n else frag[0] if frag else ""),flags=re.I)
            if clean:result.add(clean)
    elif axis in ("topic","course","purpose"):
        result=set()
        if axis=="purpose":result|=param("Назначение")
        if edu or axis=="purpose":
            # Catalogue labels are evidence. Terms such as "licence" and price
            # clauses describe the sale, not the activity or lesson.
            for j,s in enumerate(frag):
                if j==0 and len(frag)>1:continue
                if re.match(r"^(?:лицензи|цена за |базовая версия|электронная поставка|бессроч|продление|сетевая версия|коробочная версия|сдо стандарт|профессиональный модуль$|на \d)",s,re.I):continue
                val=re.sub(r"^(?:электронный курс|LLC\.|Inc\.|Ltd\.)\s*","",s,flags=re.I)
                if val:result.add(val)
            if not result and len(frag)==1:result.add(frag[0])
    else: result=set()
    return sorted({s.strip() for s in result if s and s.strip()},key=str.casefold)

def question_stats(cards,groups):
    result={}
    for axis in QUESTIONS:
        members=defaultdict(set); missing=0
        for i,group in enumerate(groups):
            seen={v.casefold() for sku in group if sku in cards for v in values(cards[sku],axis)}
            if not seen:missing+=1
            for v in seen:members[v].add(i)
        # Overlapping or missing facts cannot identify a distinct family.
        reduced=[len(s) for s in members.values() if len(s)<len(groups)]
        if not reduced:continue
        unique=sum(any(len(s)==1 and i in s for s in members.values()) for i in range(len(groups)))
        result[axis]=dict(known=len(groups)-missing,total=len(groups),choices=len(members),
            unique=unique,mean_remaining=round(sum(reduced)/len(reduced),3))
    return result
