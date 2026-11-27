"""Ground a buyer's free answer in the displayed alternatives, entirely locally."""
import re
from functools import lru_cache

from ask52_facts import read_cards, values
from catalog_terms import russian_stems


AXES = {
    "course", "edition", "audience", "format", "role", "term", "vendor",
    "purpose", "level", "topic", "quantity", "language",
}

# These are conversational framing words. Every other meaningful token must
# have evidence in an actual value of the chosen attribute on the same SKU.
FRAMING = frozenset("""
я мы у нас мне нам вы вам это этот эта эту эти этого такое такой такая тот ту то те
да конечно именно только пожалуйста нужен нужна нужно нужны нужную нужен будет будем
интересует интересуют ищу ищем хотим хочу выбираем выбираю возьму берем беру
должен должна быть были есть чтобы бы про по для из на в во к ко с со и а о об
относительно касается речь идет идёт идет речь шла подразумеваю имеется в виду
обучение обучения курс курса курсе курсом модуль модуля программу программы урок урока занятие занятий предмет предмету
тема тему теме вопрос задачу задачи обучаться изучать изучить освоить освоению научиться
практиковаться рассказывать научить разбирать разобраться работать работаем учиться обучиться обучить показать
вариант варианта версию редакцию наименование называется указано написано
содержании задание требуется требуется понадобится запланировали подтвердили
планируем попросили нужен займемся запросили подбираем посвящен посвященный
действительно ответ мой наш нашей нашего поставить взять приобрести покупаем
количестве количество количеством всего составит ровно срок сроком сроки
примером например направление направление касается речь хочется всего
""".split())

# Exclusions, disjunctions and intervals require a different structured filter.
AMBIGUOUS = re.compile(
    r"\b(?:не|нет|ни|без|кроме|либо|или|никак\w*|затрудняюсь|сомневаюсь|"
    r"возможно|наверное|приблизительно|около|примерно|свыше|минимум|максимум)\b"
    r"|\b(?:от|до)\s+(?:\d|одн|дв|тр|четыр|пят)|\d\s*[-–—…]\s*\d|[<>≤≥]"
)
TOKEN = re.compile(r"[a-zа-я0-9]+(?:[.][a-zа-я0-9]+)*", re.I)

# Plain card values may use digits while the customer says the number in words.
NUMBERS = {
    "один":1, "одна":1, "одну":1, "одно":1, "одного":1, "одной":1,
    "два":2, "две":2, "двух":2, "три":3, "трех":3, "четыре":4,
    "четырех":4, "пять":5, "пяти":5, "шесть":6, "семь":7, "восемь":8,
    "девять":9, "десять":10, "двенадцать":12, "двадцать":20, "сто":100,
}
TIME_UNIT = {
    "год":12, "года":12, "годы":12, "лет":12, "месяц":1, "месяца":1,
    "месяцев":1, "месяцы":1, "мес":1, "months":1, "month":1, "years":12, "year":12,
}

# Equate a named operation with its verb, retaining separate identities for
# nearby operations. No SKU, catalog group or buyer-specific choice is stored.
EQUIVALENTS = (
    (r"шлиф(?:ов|ует|уем|уют|ую)\w*|шлифовать", "шлифование"),
    (r"сверл(?:ен|и|ю|ят|им|ить|ов)\w*", "сверление"),
    (r"фрезер(?:ов|уе|ую)\w*", "фрезерование"),
    (r"монтир\w*|монтаж\w*", "монтаж"),
    (r"ремонт(?:ир\w*|а|у|ом|е)?", "ремонт"),
    (r"обслужив\w*", "обслуживание"),
    (r"измер(?:ен|я|ить)\w*", "измерение"),
    (r"математик\w*|математическ\w*", "математика"),
    (r"химическ\w*|хими[яиюе]", "химия"),
    (r"истори[яиюе]|историческ\w*", "история"),
    (r"биологи[яиюе]|биологическ\w*", "биология"),
    (r"профессиональн\w*|professional", "professional"),
    (r"базов\w*|basic", "базовая"),
    (r"стандарт(?:н\w*)?|standard", "standard"),
    (r"командн\w*|team", "team"),
    (r"сетев\w*", "сетевая"),
    (r"продл(?:ен|ева|ить)\w*|renewal", "продление"),
    (r"обновл(?:ен|я|ю)\w*|upgrade", "обновление"),
    (r"бессрочн\w*|perpetual", "бессрочный"),
    (r"коробочн\w*|коробк\w*", "коробочная"),
    (r"электронн\w*", "электронная"),
    (r"физическ\w*", "физическая"),
    (r"академическ\w*", "академическая"),
    (r"коммерческ\w*", "коммерческая"),
    (r"некоммерческ\w*|нко", "некоммерческая"),
    (r"государственн\w*", "государственная"),
    (r"пользовател\w*|юзер\w*|users?", "пользователь"),
    (r"процессор\w*|cpus?", "процессор"),
    (r"ноутбук\w*", "ноутбук"),
    (r"компьютер\w*|пк|pcs?", "компьютер"),
    (r"рабоч(?:ее|его|их|ие|ем)мест\w*", "рабочееместо"),
    (r"английск\w*|english", "английский"),
    (r"русск\w*|russian", "русский"),
)
PATTERNS = [(re.compile(pattern), word) for pattern, word in EQUIVALENTS]


@lru_cache(maxsize=8192)
def forms(token):
    for pattern, value in PATTERNS:
        if pattern.fullmatch(token):
            return frozenset({value})
    # The project normalizer handles inflection. A three-letter stem is too
    # short to discriminate a buyer's topic safely.
    stems = {s for s in russian_stems(token) if len(s) >= 4}
    return frozenset({token, *stems})


ORDINAL_ROOTS = ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят", "одиннадцат")
GRADE_RANGE = re.compile(r"\b(\d{1,2})\s*[-–—]\s*(\d{1,2})\s*класс\w*")

@lru_cache(maxsize=16384)
def tokens(value, axis):
    normalized = value.casefold().replace("ё", "е")
    normalized = re.sub(r"\bрабоч(ее|его|их|ие|ем)\s+мест", r"рабоч\1мест", normalized)
    normalized = re.sub(r"\bnon[- ]floating\b", "nonfloating", normalized)
    if axis == "level":
        for grade, root in enumerate(ORDINAL_ROOTS, start=1):
            normalized = re.sub(rf"\b{root}[а-яь]*\s+класс\w*", f"{grade} класс", normalized)
    if axis == "term":
        normalized = re.sub(r"\b(?:годов(?:ая|ой|ую|ое)|на год)\b", "1 год", normalized)
        for prefix, number in (("двух", 2), ("трех", 3), ("пяти", 5)):
            normalized = re.sub(rf"\b{prefix}летн\w*", f"{number} лет", normalized)
    words = TOKEN.findall(normalized)
    result = []
    i = 0
    while i < len(words):
        w = str(NUMBERS.get(words[i], words[i]))
        if w.isdecimal() and i + 1 < len(words) and words[i+1] in TIME_UNIT:
            result.append(frozenset({f"months={int(w) * TIME_UNIT[words[i+1]]}"}))
            i += 2
        else:
            if w not in FRAMING:
                result.append(forms(w))
            i += 1
    return result


def fits(requirements, fact, axis):
    evidence = tokens(fact, axis)
    if axis == "level":
        # A grade inside an explicit range is covered, including its endpoints.
        r = GRADE_RANGE.search(fact.casefold())
        if r and 1 <= int(r[1]) <= int(r[2]) <= 11:
            evidence = [*evidence, *(frozenset({str(n)}) for n in range(int(r[1]), int(r[2])+1))]
    return all(any(forms_needed & observed for observed in evidence) for forms_needed in requirements)


def resolve(db, groups, axis, text):
    """Return the matching offer subsets, preserving group and offer order."""
    if axis not in AXES or not isinstance(text, str) or len(text) > 1200:
        return "unsupported", groups
    if not text.strip() or AMBIGUOUS.search(text.casefold().replace("ё", "е")):
        return "unknown", groups
    requirements = tokens(text, axis)
    # An unexplained number cannot establish whether the buyer meant a version,
    # an amount, or a seat count. Bare quantities work on a quantity question.
    bare_number = bool(requirements) and all(all(t.isdecimal() for t in term) for term in requirements)
    if not requirements or bare_number and axis != "quantity":
        return "unsupported", groups

    cards = read_cards(db, groups)
    if bare_number:
        dimensions = {
            tuple(t for t in tokens(fact, axis) if not all(w.isdecimal() for w in t))
            for card in cards.values() for fact in values(card, axis)
        }
        if len(dimensions) != 1 or not next(iter(dimensions), ()):
            return "unsupported", groups
    remaining = []
    unresolved = False
    literal_subject = axis in {"course", "topic"}
    for group in groups:
        keep = []
        incomplete = False
        for sku in group:
            if sku not in cards:
                continue
            facts = values(cards[sku], axis)
            if not facts:
                incomplete = True
            if any(fits(requirements, fact, axis) for fact in facts):
                keep.append(sku)
        if keep:
            remaining.append(keep)
        elif incomplete and not literal_subject:
            # Absence of a term, seat count or licence type does not disprove it.
            unresolved = True
    if unresolved or not remaining:
        return "unsupported", groups
    if len(remaining) == 1:
        return "selected", remaining
    if remaining == groups:
        return "unknown", groups
    return "narrowed", remaining
