"""Ground the buyer reply in local offer attributes or a supported topic label."""
import json
import re
from collections import defaultdict
from ask52_facts import values,read_cards
from ask52_reply import resolve as literal
from ask52_concepts import payload,enroll_decision,norm
from ask52_policy import QUESTIONS

NUM=r"(?:\d+|од(?:ин|на|ну|но|ного)|дв(?:а|е|ух)|три|тр[её]х|четыре|четыр[её]х|пять|пяти|шесть|восемь|десять|двенадцать|двадцать|пятьдесят|сто)"
NMAP={x:i for i,items in [(1,["один","одна","одну","одно","одного"]), (2,["два","две","двух"]),(3,["три","трех"]),(4,["четыре","четырех"]),(5,["пять","пяти"]),(6,["шесть"]),(8,["восемь"]),(10,["десять"]),(12,["двенадцать"]),(20,["двадцать"]),(50,["пятьдесят"]),(100,["сто"])] for x in items}
TYPED={
 "format":{"box":r"короб|упаков","media":r"носител|диск|dvd","electronic":r"электрон|скача","network":r"сетев|по.{0,12}сети"},
 "role":{"renewal":r"продл|renewal","upgrade":r"переход|cross.grade|upgrade","new":r"полная версия|новая лицензи|с нуля|\bfull\b"},
 "edition":{"team":r"\bteam\b|командн","single":r"\bsingle\b|одиночн","base":r"базов|basic","ultimate":r"ultimate","std":r"standard|стандарт","prof":r"professional|\bпроф\b","full_server":r"full server|полноценн.{0,12}сервер"},
}
DECLINE=re.compile(r"не (?:знаю|помню|уверен|подскажу|скажу)|\bили\b|\bлибо\b|примерно|около|\bкроме\b|не (?:дороже|более|менее|выше|ниже)")
def typed(s,axis):
    s=norm(s)
    if axis in ("level","quantity","term"):
        if axis=="level":
            for word,n in (("первокласс",1),("второкласс",2),("третьекласс",3),("четверокласс",4)):
                if word in s:return {("grade",n)}
            s=re.sub(r"\b(перв|втор|трет|четверт)(?:ом|ем|ый|ой|ий|ого)\s+класс",lambda m:f"{dict(перв=1,втор=2,трет=3,четверт=4)[m[1]]} класс",s)
        if axis=="term" and re.search("бессроч|без ограничения срока",s):return {("months",0)}
        units={"term":r"месяц\w*|мес\.?|год(?:а|ов)?|лет",
               "quantity":r"рабоч\w*\s+мест\w*|человек\w*|пользовател\w*|процессор\w*|cpu|пк|ip(?:-адрес\w*)?",
               "level":r"класс\w*"}[axis]
        if re.search(r"\d\s*[-–]\s*\d",s):return set()
        vals=set()
        for m in re.finditer(r"(?<!\w)("+NUM+r")\s*[-–]?\s*("+units+r")(?!\w)",s):
            n=int(m[1]) if m[1].isdigit() else NMAP.get(m[1]);unit=m[2]
            if n is None:continue
            if axis=="term":vals.add(("months",n if unit.startswith("мес") else n*12))
            elif axis=="level":vals.add(("grade",n))
            elif unit.startswith("рабоч"):vals.add(("workstations",n))
            elif unit.startswith(("пользовател","человек")):vals.add(("users",n))
            elif unit.startswith(("cpu","процессор")):vals.add(("cpu",n))
            elif unit.startswith("ip"):vals.add(("ip",n))
            else:vals.add(("pc",n))
        return vals
    return {k for k,v in TYPED.get(axis,{}).items() if re.search(v,s)}

def structured(db,groups,axis,text):
    if DECLINE.search(norm(text)) or re.search(r"\b(?:не|без)\b",norm(text)):return "unknown",groups
    target=typed(text,axis)
    if not target:return "unknown",groups
    cards=read_cards(db,groups);subs=[]
    for g in groups:
        hits=[];missing=False
        for sku in g:
            if sku not in cards:continue
            vals=values(cards[sku],axis)
            offered=set().union(*(typed(v,axis) for v in vals))
            if not offered:missing=True
            if target<=offered:hits.append(sku)
        if hits:subs.append(hits)
        elif missing:return "unknown",groups
    if not subs:return "unknown",groups
    if subs==groups:return "unknown",groups
    return ("selected" if len(subs)==1 else "narrowed"),subs

def ground(db,groups,axis,text,provider=None):
    if axis not in QUESTIONS:return "unknown",groups
    if DECLINE.search(norm(text)):return "unknown",groups
    # The one-axis resolver cannot certify an unrelated mandatory price,
    # deployment platform, covered quantity, or term on the same offer.
    t=norm(text)
    if re.search(r"₽|\bруб(?:лей|ля|ль|ли)?\b|\b(?:windows|macos|linux|android)\b",t):
        return "unconfirmed",groups
    if any(typed(t,other) for other in ("term","quantity","level") if other!=axis):
        return "unconfirmed",groups
    if axis in ("topic","purpose","course","edition") and not re.search(r"\b(?:не|без)\b",norm(text)):
        # A customer-supplied equipment code or named product line can identify
        # the subject even when the rest of the sentence is conversational.
        code=re.findall(r"(?<![\w-])(?:[а-яa-z]{2,}[a-zа-я0-9]*(?:[-–][a-zа-я0-9]+)+|[a-z]{4,})(?![\w-])",norm(text))
        ignored={"team","single","full","standard","professional","server","floating","with","license","linux","windows","basic","ultimate"}
        keys={k for k in code if k not in ignored and (any(x.isdigit() for x in k) or k.isascii())}
        if keys:
            cards=read_cards(db,groups)
            subset=[]
            for group in groups:
                skus=[sku for sku in group if sku in cards and all(re.search(r"(?<![\w-])"+re.escape(k)+r"(?![\w-])",norm(cards[sku]["name"])) for k in keys)]
                if skus:subset.append(skus)
            if len(subset)==1:return "selected",subset
    status,sub=literal(db,groups,axis,text)
    if status=="selected":return status,sub
    other,items=structured(db,groups,axis,text)
    if other=="selected":return other,items
    if re.search(r"\b(?:не|без)\b",norm(text)) and not re.search(r"без (?:нагрева|горелки)",norm(text)):
        return (other,items) if other=="narrowed" else (status,sub)
    request,options=payload(db,groups,axis,text)
    if request:
        exact=set(request["cues"])&options.keys()
        if len(exact)==1:return enroll_decision(options,next(iter(exact)),groups)
        if provider:
            code=provider(request)
            # Do not allow a model to contradict an expressed and offered topic.
            # A suggestion without corroborating local evidence cannot establish
            # a product family. Keep the alternatives for the buyer.
            if code in options:return "unconfirmed",groups
    return (other,items) if other=="narrowed" else (status,sub)
