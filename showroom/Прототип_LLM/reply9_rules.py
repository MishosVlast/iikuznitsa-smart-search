"""Ground a free clarification in local, per-offer evidence.

only_evidenced means that a matching offer is documented but another family
has incomplete evidence; the caller receives all original groups. Use
inspect_reply to show documented offers separately from unknown alternatives.
"""
from dataclasses import dataclass
import re
import unicodedata

from ask52_facts import QUESTIONS, parts, read_cards, values
from ask52_match import ground, typed
from ask52_reply import forms


def normalize(text):
    text = re.sub(r"[‐‑–—]", "-", unicodedata.normalize("NFKC", text))
    # A dash between clauses is not part of the following model name. Join
    # spaced code segments only when the left segment already looks like an ID.
    def join_code(match):
        lhs=match[1]
        if lhs.isupper() or any(c.isdecimal() for c in lhs):
            return lhs + "-"
        return match[0]
    text = re.sub(r"\b([\w]+)\s*-\s*(?=\d)", join_code, text)
    return text.casefold().replace("ё", "е")


WORD = re.compile(r"[a-zа-я0-9]+(?:[.][a-zа-я0-9]+)*")
DIGIT_CODE = re.compile(
    r"(?<![\w-])(?=[a-zа-я\d-]*[a-zа-я])(?=[a-zа-я\d-]*\d)"
    r"[a-zа-я\d]+(?:-[a-zа-я\d]+)+(?![\w-])"
)
NAMED_MODEL = re.compile(
    r"\b(?:маркировк[ауе]|шифр|модель|обозначение|серия|серии)\s*[:-]?\s*"
    r"([a-zа-я]{2,}\s+\d{2,}(?:[.]\d+)?)\b"
)
QUOTED = re.compile(r'«([^»]{2,100})»|"([^"]{2,100})"|“([^”]{2,100})”')
UNCERTAIN = re.compile(
    r"\b(?:либо|или|наверное|вроде|возможно|примерно|около|минимум|максимум|свыше|"
    r"не (?:знаю|уверен\w*|помню|подскажу|скажу|важно)|без разницы|"
    r"более|менее|больше|меньше|между|кроме)\b|[<>≤≥]"
)
UNSUPPORTED_CONDITION = re.compile(
    r"[₽€$]|\b(?:usd|eur|руб(?:ль|ля|лей)?|бюджет\w*|windows|macos|linux|android|ios)\b"
)
NUMBERS = {
    "один":1, "одна":1, "одно":1, "одного":1, "одной":1, "два":2, "двух":2,
    "две":2, "три":3, "трех":3, "четыре":4, "четырех":4, "пять":5, "пяти":5,
    "шесть":6, "шести":6, "семь":7, "восемь":8, "восьми":8, "девять":9,
    "десять":10, "двенадцать":12, "двадцать":20, "сорок":40, "сорока":40,
    "пятьдесят":50, "сто":100, "сотня":100, "сотню":100,
}
NUMBER = r"(?:\d+|" + "|".join(NUMBERS) + ")"
QUANTITIES = {
    "workstations":r"рабоч\w*\s+мест\w*",
    "users":r"пользовател\w*|человек\w*",
    "cpu":r"cpu\b|процессор(?:а|ов|ам|ы)?\b",
    "pc":r"пк\b|компьютер(?:а|ов|ы)?\b",
    "ip":r"ip(?:-адрес\w*)?\b",
    "course_hours":r"(?:учебн\w*\s+|академическ\w*\s+)?час(?:а|ов|овой|ового|овом|овую|овому)?\b",
}
COUNT = {
    name: re.compile(r"(?<!\w)(" + NUMBER + r")\s*-?\s*(?:" + unit + r")(?!\w)")
    for name, unit in QUANTITIES.items()
}

# In this domain an educational duration and a licence period are different
# dimensions. The same holds for CPU, people, workplaces and additional IPs.
SUPPORT_POS = re.compile(r"with (?:technical )?support\b(?! (?:for|of)\b)|support included|"
                         r"включ\w*\s+(?:техподдержк|техническ\w* поддержк)|"
                         r"с (?:техподдержк|техническ\w* поддержк)|с поддержкой(?=\s*[,.;)]|$)")
SUPPORT_NEG = re.compile(r"(?:no|without(?: technical)?) support\b(?! (?:for|of)\b)|"
                         r"support not included|без (?:техподдержк|техническ\w* поддержк)|"
                         r"без поддержки(?=\s*[,.;)]|$)")
SUPPORT_ASK = re.compile(r"сопровожден|техподдерж|техническ\w+ поддержк|\bsupport\b|\bподдержк")
UPGRADE = re.compile(r"перекрестн\w* обновлен|cross-?grade|лицензи\w* перехода с\b")
UPGRADE_ASK = re.compile(r"перекрестн\w* обновлен|cross-?grade|(?:переход|перейти|перехо[дж]\w*)\b.{0,50}\b(?:редакци|верси|линейк)")
EDITION = {
    "standard":r"\b(?:standard|стандарт)\b",
    "pro":r"\b(?:проф|pro|professional)\b",
    "corp":r"\b(?:корп|enterprise)\b",
    "team":r"\bteam\b", "single":r"\bsingle\b", "ultimate":r"\bultimate\b",
    "lite":r"\blite\b", "basic":r"\b(?:basic|базовая версия)\b",
}

# A topic can be paraphrased. Generic alloy requests, for example, keep
# several alloy courses until a distinct subject is actually stated.
# Each value distinguishes language of the buyer from literal local evidence.
TOPICS = {
    "electrical_basics": (
        r"электротехник|электрическ\w* цеп\w*|зако(?:н|ны) ома",
        r"электротехник|электрическ\w* цеп\w*",
    ),
    "occupational_safety": (
        r"охран\w* труда|безопасн\w* труд|безопасност\w* на производств|\bсуот\b",
        r"охран\w* труда|\bсуот\b",
    ),
    "alloys": (r"\bсплав\w*", r"\bсплав\w*|\w+\s+сплав\w*"),
    "alloy_theory": (r"теори\w* сплав\w*|основ\w* (?:теори\w* )?сплав\w*", r"теори\w* сплав\w*"),
    "nonferrous": (r"цветн\w* металл\w*", r"цветн\w* металл\w*"),
    "alloy_testing": (r"(?:испытан|исследован)\w*.{0,24}(?:металл|сплав)", r"(?:испытан|исследован)\w*.{0,24}(?:металл|сплав)"),
    "wall_stone": (
        r"стенов\w* кам(?:ень|н\w*)|каменн\w+ (?:стенов\w+ )?блок\w* для (?:кладки )?стен",
        r"стенов\w* кам(?:ень|н\w*)",
    ),
    "hot_shrink": (r"термоусаж|термоусад|усаж\w*.{0,20}нагрев|горяч\w* усад",r"термоусаж|термоусад|горяч\w* усад"),
    "cold_shrink": (r"холодн\w* усад|без (?:нагрева|горелки)",r"холодн\w* усад"),
}
LANGUAGES = {
    "ru":r"русск\w*|russian", "en":r"английск\w*|english",
    "de":r"немецк\w*|german", "es":r"испанск\w*|spanish",
    "fr":r"французск\w*|french", "zh":r"китайск\w*|chinese",
}
SALE_FRAGMENT = re.compile(r"^(?:лиценз|год|подписк|электронн\w* постав|"
                           r"включающ|бессроч|цена|коробочн\w* верси|"
                           r"сетевая версия|на \d|\d+ рабоч|\d+ пользов)",re.I)
NAMING = re.compile(r"(?:называется|название(?: темы| модуля| курса)?\s*[-:]|"
                    r"в (?:плане|программе)\s+(?:записано|написано)\s*[:–-]?)"
                    r"\s*([^.;!?«»“”\n]{3,90})")


@dataclass(frozen=True)
class Requirement:
    kind: str
    value: object


@dataclass
class Result:
    status: str
    groups: list
    documented: list
    unknown: list


def codes(text):
    # Count expressions like 8-CPU and 40-часовой are dimensions, never model IDs.
    return {m[0] for m in DIGIT_CODE.finditer(text)
            if not re.fullmatch(r"\d+-(?:cpu|час\w*|бит\w*|й|я|е)", m[0])}


def words(text):
    return WORD.findall(normalize(text))


def contains_phrase(text, phrase):
    source = words(text)
    needle = words(phrase)
    return bool(needle) and any(
        all(forms(w) & forms(v) for w, v in zip(needle, source[i:]))
        for i in range(len(source) - len(needle) + 1)
    )


def subject_labels(card, axis):
    labels = set(values(card, axis))
    # Some educational catalog heads use a profession, without the word "курс".
    # The topic following the colon is still a named, verifiable catalog field.
    tail = card["name"].partition(":")[2]
    if tail:
        first = parts(tail)
        if first:
            labels.add(first[0])
    if axis in {"course","topic","purpose"}:
        # Imported educational titles can start with the publisher and follow
        # with the lesson name, without the word "course" in either segment.
        first_fields = card["name"].split("(",1)[0].split(",")[1:]
        labels.update(v.strip() for v in first_fields if v.strip() and not SALE_FRAGMENT.match(v.strip()))
    return [normalize(x) for x in labels if not SALE_FRAGMENT.match(x)]


def numeric_claims(text):
    for dimension, pattern in COUNT.items():
        for m in pattern.finditer(text):
            prefix = text[max(0,m.start()-25):m.start()]
            if re.search(r"(?:\bдо|\bот|более|свыше|меньше|минимум|максимум|\d\s*[-–]|[<>≤≥])\s*$",prefix):
                continue
            if re.match(r"\s*(?:и (?:более|выше)|[-–]\s*\d)",text[m.end():]):
                continue
            if dimension == "course_hours" and re.match(r"\s+(?:поддержк|сопровожден|обслужив)",text[m.end():]):
                continue
            n = int(m[1]) if m[1].isdecimal() else NUMBERS[m[1]]
            key = dimension
            if key == "ip" and re.search(r"дополнител|добавля|еще", text[max(0,m.start()-35):m.start()]):
                key = "additional_ip"
            yield Requirement(key, n)


def parse(axis, text, *, check_clauses=True):
    if axis not in QUESTIONS or not isinstance(text,str) or not text or len(text)>1200:
        return None
    text = normalize(text)
    if UNCERTAIN.search(text) or UNSUPPORTED_CONDITION.search(text) or re.search(r"\b(?:от|до)\s+"+NUMBER+r"\b",text):
        return None
    # A positive fact in a negated/disjunctive request cannot prove a match.
    rest = SUPPORT_NEG.sub("", text)
    rest = re.sub(r"без (?:нагрева|горелки|ограничения срока)", "", rest)
    if re.search(r"\b(?:не|без)\b|\d\s*-\s*\d\s+(?:лет|мест|час|пользоват)", rest):
        return None
    if re.search(r"час\w*\s+(?:поддержк|сопровожден|обслужив)|support (?:for|of)\b|"
                 r"поддержк\w*\s+(?:протокол|язык|технолог|шифрован|tls)|оплачива\w* отдельно",text):
        return None
    if "?" in text or re.search(r"совместимост|операционн\w* систем|сертификац",text):
        return None
    claims = set(numeric_claims(text))
    claims.update(Requirement("code",x) for x in codes(text))
    claims.update(Requirement("model",m[1]) for m in NAMED_MODEL.finditer(text))
    if axis in {"topic","purpose","course","edition"}:
        claims.update(Requirement("quote",next(v for v in match.groups() if v)) for match in QUOTED.finditer(text))
    if axis in {"course","topic","purpose","edition"} and not any(c.kind=="quote" for c in claims):
        name=NAMING.search(text)
        if name and 1 < len(words(name[1])) <= 8:
            claims.add(Requirement("quote",name[1].strip()))
    if axis in {"topic","course","purpose"}:
        claims.update(Requirement("topic",key) for key,(buyer,_) in TOPICS.items() if re.search(buyer,text))
    if SUPPORT_ASK.search(text):
        claims.add(Requirement("support",not bool(SUPPORT_NEG.search(text))))
    if UPGRADE_ASK.search(text):
        claims.add(Requirement("role","crossgrade"))
    if axis in {"edition","quantity"}:
        claims.update(Requirement("edition",k) for k,p in EDITION.items() if re.search(p,text))
    langs={k for k,pattern in LANGUAGES.items() if re.search(r"\b(?:"+pattern+r")\b",text)}
    if re.search(r"язык|локализаци",text) and not langs:
        return None
    claims.update(Requirement("language",k) for k in langs)
    flags=re.sub(r"\bна год\b","на 1 год",text)
    flags=re.sub(r"\bна месяц\b","на 1 месяц",flags)
    if re.search(r"(?:год\w*|месяц\w*)\s+(?:обновлен|сопровожден|поддержк)|(?:поддержк|сопровожден)\w* на \d",flags):
        return None
    for _,months in typed(flags,"term"):
        claims.add(Requirement("months",months))
    for _,grade in typed(text,"level"):
        claims.add(Requirement("grade",grade))
    # Never drop an unmatched equipment number, price, distance, voltage etc.
    # Compound codes and explicitly named labels already bind their own numbers.
    rest=NAMED_MODEL.sub(" ",text)
    rest=DIGIT_CODE.sub(" ",rest)
    rest=QUOTED.sub(" ",rest)
    for pattern in COUNT.values():
        rest=pattern.sub(" ",rest)
    rest=re.sub(r"(?<!\w)"+NUMBER+r"\s*(?:лет|год\w*|мес\w*|класс\w*)(?!\w)"," ",rest)
    if re.search(r"\d",rest):
        return None
    if check_clauses and claims:
        # If the buyer attached another condition, a partial match cannot
        # settle the request. Do not split conjunctions inside a quoted name.
        split_text=QUOTED.sub(" quotedlabel ",text)
        fragments=re.split(r"\s*;\s*|\s+(?:и|плюс)\s+",split_text)
        discourse=r"(?:именно |будем |хотим |нужно |его |ее |их |это |сам )*(?:изучать|освоить|разбирать|показывать|понимать)"
        for fragment in fragments[1:]:
            if "quotedlabel" in fragment or re.fullmatch(discourse+r"[. ]*",fragment):
                continue
            if not parse(axis,fragment,check_clauses=False):
                return None
    if any(c.kind=="language" for c in claims) and re.search(r"язык программирован|программировани",text):
        return None
    return claims


def property_state(observed, wanted):
    if not observed:
        return None
    return wanted in observed


def state(card, axis, requirement):
    kind,wanted = requirement.kind,requirement.value
    title = normalize(card["name"])
    if kind == "support":
        if SUPPORT_NEG.search(title):
            return wanted is False
        if SUPPORT_POS.search(title):
            return wanted is True
        return None
    if kind == "role":
        local = {normalize(v) for v in values(card,"role")}
        if UPGRADE.search(title) or any(UPGRADE.search(v) for v in local):
            return True
        return False if local else None
    if kind == "edition":
        evidence=" ".join(normalize(v) for v in values(card,"edition"))
        observed={k for k,p in EDITION.items() if re.search(p,evidence)}
        return property_state(observed,wanted)
    if kind in QUANTITIES or kind == "additional_ip":
        found={c.value for c in numeric_claims(title) if c.kind==kind}
        if kind=="additional_ip" and re.search(r"на дополнительный ip\b",title):
            found.add(1)
        return property_state(found,wanted)
    if kind == "language":
        offered = " ".join(normalize(v) for v in values(card,"language"))
        return property_state({k for k,p in LANGUAGES.items() if re.search(r"\b(?:"+p+r")\b",offered)},wanted)
    if kind == "months":
        observed = {n for v in values(card,"term") for _,n in typed(v,"term")}
        return property_state(observed,wanted)
    if kind == "grade":
        vals=values(card,"level")
        return property_state({n for v in vals for _,n in typed(v,"level")},wanted)
    labels=subject_labels(card,axis)
    if kind == "code":
        # Exact named equipment in a title. The neighboring course's scope
        # outside its published title is not part of this identity check.
        return wanted in codes(title) if labels else None
    if kind == "model":
        return contains_phrase(title,wanted) if labels else None
    if kind == "quote":
        return any(contains_phrase(v,wanted) for v in labels) if labels else None
    if kind == "topic":
        return any(re.search(TOPICS[wanted][1],v) for v in labels) if labels else None
    raise ValueError(kind)


def inspect_reply(db, groups, axis, text):
    claims = parse(axis,text)
    if claims is None:
        return Result("unconfirmed",groups,[],groups)
    cards=read_cards(db,groups)
    if not claims:
        status,matched=ground(db,groups,axis,text)
        if status not in ("selected","narrowed"):
            return Result("unconfirmed",groups,[],groups)
        matching_skus={s for group in matched for s in group}
        def known(sku):
            if axis in {"course","topic","purpose"}:
                return bool(subject_labels(cards[sku],axis))
            return bool(values(cards[sku],axis))
        missing=[g for g in groups if matching_skus.isdisjoint(g) and any(s in cards and not known(s) for s in g)]
        if missing:
            return Result("only_evidenced",groups,matched,missing)
        return Result(status,matched,matched,[])

    hits=[]; unknown=[]
    for group in groups:
        supported=[]; unverified=[]
        for sku in group:
            if sku not in cards:
                continue
            checks=[state(cards[sku],axis,req) for req in claims]
            if False in checks:
                continue
            if None in checks:
                unverified.append(sku)
            else:
                supported.append(sku)
        if supported:
            hits.append(supported)
        elif unverified:
            unknown.append(unverified)
    if hits and unknown:
        return Result("only_evidenced",groups,hits,unknown)
    if not hits:
        return Result("unconfirmed",groups,[],unknown)
    if len(hits)==1:
        return Result("selected",hits,hits,[])
    return Result("narrowed" if hits!=groups else "unconfirmed",hits,hits,[])


def resolve(db,groups,axis,text):
    result=inspect_reply(db,groups,axis,text)
    return result.status,result.groups
