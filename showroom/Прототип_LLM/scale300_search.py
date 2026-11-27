"""Grounded offer search. Product identity and commercial filters are checked locally."""
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal
from scale300_data import WORK, price
sys.path.insert(0,str(WORK/"engine"))
from catalog_terms import HEAD_END, same_catalog_title, title_parts
from search_b import store_url
from title_index import candidates

# Match conversational clauses only; punctuation inside versions/titles is retained.
START = re.compile(r"^(?:найдите|хочу|ищу|для закупки|по|среди предложений|приценивался к|для|интересует|сравните цены на)\s+",re.I)
END = re.compile(r"\.\s+(?:сколько|в смету|покажите|первоначально|верхнюю)|,\s*(?:строго дешевле|но его сняли)|\s+(?:одобрили\s+\d|интересуют варианты от|дороже\s+\d|с лимитом\s+\d|первоначально было|для уже купленной системы)",re.I)

def split_query(query):
    start=START.match(query.strip())
    if not start:
        return None
    rest=query.strip()[start.end():]
    end=END.search(rest)
    if not end:
        return None
    name=rest[:end.start()].strip()
    if not name:return None
    return name,query.strip()[:start.end()]+"Продукт X"+rest[end.start():]

def parse_plan(raw, masked):
    try:
        plan=json.loads(raw)
    except (ValueError,TypeError):
        return None
    if not isinstance(plan,dict) or set(plan)!={"order","op","amount"}:
        return None
    if plan["order"] not in ("min","max","clarify") or plan["op"] not in ("none","lt","le","gt","ge"):
        return None
    n=plan["amount"]
    if type(n)!=int or n<0 or n>10**10:return None
    if plan["op"]=="none" and n!=0:return None
    if plan["op"]!="none" and str(n) not in re.findall(r"\b\d+\b",masked):return None
    if plan["order"]=="clarify" and plan["op"]!="none":return None
    return plan

def simple_plan(masked):
    s=masked.casefold()
    order="max" if re.search(r"самый дорогой",s) else "min"
    if "совместимост" in s:return dict(order="clarify",op="none",amount=0)
    for pattern,op in [(r"строго дешевле (\d+)","lt"),(r"дороже (\d+)","gt"),
            (r"от (\d+)","ge"),(r"(?:максимум|потолок|одобрили) (\d+)","le")]:
        match=re.search(pattern,s)
        if match:return dict(order=order,op=op,amount=int(match[1]))
    return dict(order=order,op="none",amount=0)

def rule_plan(masked):
    if "Уточнение покупателя:" not in masked:
        return simple_plan(masked)
    s=masked.casefold().replace("ё","е")
    before,after=s.split("уточнение покупателя:",1)
    amounts=[int(x) for x in re.findall(r"\b\d+\b",s)]
    b=amounts[-1] if amounts else 0
    if re.search(r"систем|платформ",after) and re.search(r"запуст|заработ|годится|совместим",after):
        return dict(order="clarify",op="none",amount=0)
    high=re.search(r"максимум|сам[уа]ю высок|сам[а-я]* дорог|верхн.{0,9}(край|цен)|по убыванию|на какой цене.{0,30}заканчиваются|верхн.{0,20}дорог",after)
    order="max" if high else "min"
    if re.search(r"(лимит|ограничени|сумм).{0,20}(отмен|снят)|не огранич|без огранич|его отменили",after):
        return dict(order=order,op="none",amount=0)
    if re.search(r"строго выше|ступень выше|дороже",after):op="gt"
    elif re.search(r"меньше|строго дешевле",after):op="lt"
    elif re.search(r"начинаем с|не ниже|начиная с|от \d",after):op="ge"
    elif b and re.search(r"улож|рамках|потрат|можно тратить|в пределах|до \d|бюджет",after):op="le"
    else:op="none"
    return dict(order=order,op=op if b else "none",amount=b if op!="none" else 0)

def allowed(amount,plan):
    b=plan["amount"]
    return {"none":True,"lt":amount<b,"le":amount<=b,"gt":amount>b,"ge":amount>=b}[plan["op"]]

def rank(rows,plan):
    if plan["order"]=="clarify":return "clarify",[]
    good=[(r[0],r[1],price(r[2])) for r in rows if r[3] in ("RUR","RUB") and price(r[2]) is not None and allowed(price(r[2]),plan)]
    good.sort(key=lambda r:(-r[2] if plan["order"]=="max" else r[2],r[0]))
    return ("found" if good else "empty"),[(sku,g,str(p)) for sku,g,p in good[:5]]

def verified(db,ids):
    return [row[:4] for sku in ids for row in db.execute(
        "SELECT id,group_id,price,currency,url FROM offers WHERE id=? AND available=1",(sku,)) if store_url(row[4])]

def matches(db,name):
    parts=title_parts(name)
    heads=defaultdict(list)
    for sku,group,title,url in candidates(db,parts):
        if not store_url(url):continue
        head=HEAD_END.split(title,maxsplit=1)[0].strip() or title
        canon=title_parts(head)
        if same_catalog_title(parts,canon) or same_catalog_title(parts,title_parts(title)):
            heads[(group,canon)].append(sku)
    exact={key:ids for key,ids in heads.items() if key[1]==parts}
    choices=exact or heads
    if len(choices)!=1:return ("ambiguous" if choices else "unknown"),[]
    return "ok",next(iter(choices.values()))

def select_plan(masked,raw=None,finish=None):
    """Honor a compatibility question and explicit local price constraints."""
    rules=rule_plan(masked)
    parsed=parse_plan(raw,masked) if finish=="stop" else None
    if parsed is None:return rules,"fallback"
    s=masked.casefold()
    if rules["order"]=="clarify":return rules,"mandatory"
    last=s.split("уточнение покупателя:")[-1]
    asks_platform=re.search(r"совмести|систем|платформ|заработ|запуст",last)
    if parsed["order"]=="clarify" and not asks_platform and re.search(r"цен|стоит|стоимость|сумм|деш[её]в|дорог|рубл",last):
        return rules,"mandatory"
    return parsed,"model"
