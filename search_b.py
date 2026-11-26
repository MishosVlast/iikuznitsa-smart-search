"""Interpret a search and verify offers against the read-only catalog."""

import json
import re
from urllib.parse import urlsplit

from catalog_terms import (
    MAX_TERMS, candidate_rows, candidate_tier, identity_title, normalize,
    normalize_phrases, normalize_spelling, one_edit, title_identity, words,
)


FAMILY_ID = "121231"
FAMILY_NAME = "Astra Linux Special Edition"
FULL = "Полная версия"
SUPPORT = "Техподдержка"

ASTRA = re.compile(
    r"\b(?:[aа]str[аa]|астр[ауыей]|арста|asrta|alse)"
    r"(?:\s+(?:linux|linxu|liunx|линукс|линкуc|линкус))?"
    r"(?:\s+(?:special\s+edition|se|се|спешл\s+эдиш[ео]н))?\b"
)
ASTRA_PAIR = re.compile(r"\b([a-z]{4,8})\s+([a-z]{4,8})\b")
OTHER_PRODUCT = re.compile(r"\b(?:крипто\s*про|crypto\s*pro|cryptopro|csp|цсп|сканер\w*)\b")
SUPPORT_WORD = r"(?:(?:тех\s*|техническ\w*\s+)?поддержк\w*|support)"
LICENSE_WORD = r"(?:лицензи\w*|лицензий|license|licence|подписк\w*|subscription)"
OS_WORD = r"(?:ос|операционн\w*\s+систем\w*|os)"
FULL_VERSION = r"(?:полн\w*\s+верси\w*|full\s+version)"
FULL_WORD = rf"(?:{FULL_VERSION}|{LICENSE_WORD}|{OS_WORD})"
ROLES = (
    (SUPPORT, re.compile(rf"\b{SUPPORT_WORD}\b")),
    (FULL, re.compile(rf"\b{FULL_WORD}\b")),
)
ROLE_CONJUNCTION = re.compile(
    rf"\b(?:{FULL_WORD}\s+(?:и|или|and|or)\s+{SUPPORT_WORD}"
    rf"|{SUPPORT_WORD}\s+(?:и|или|and|or)\s+{FULL_WORD})\b"
)
PURPOSES = (
    ("Рабочая станция", re.compile(r"\b(?:рабоч\w*\s+станци\w*|workstation)\b")),
    ("Сервер", re.compile(r"\b(?:сервер\w*|server)\b")),
)
WORKSTATION = "Рабочая станция"
SERVER = "Сервер"
SERVER_VALUES = {
    SERVER, "Сервер с 2 сокетами + ВМ", "Сервер с 2 сокетами",
    "Виртуальный сервер", "Сервер с СУБД",
}
VERSION = re.compile(r"(?<![\w.])\d+(?:\.\d+)+(?!\w|\.\d)")
DURATION = re.compile(
    r"(?<![\w.,+-])([0-9]{1,3})\s*(год(?:а|ов)?|лет|мес(?:яц(?:а|ев)?)?\.?"
    r"|years?|months?)(?!\w)"
)
DURATION_FIELD = re.compile(rf"\bсрок\s+(?:{SUPPORT_WORD}|(?P<license>{LICENSE_WORD}))\b")
LICENSE_DURATION = re.compile(
    rf"\b{LICENSE_WORD}(?:\s+на)?\s*{DURATION.pattern}"
)
NUMERIC_CONSTRAINT = re.compile(
    r"(?:[<>≤≥±₽€$%]|\d\s*[-–—/]\s*\d|\d[ \u00a0\u202f]+\d{3}\b"
    r"|\b\d+\s*(?:руб\w*|пользовател\w*|устройств\w*|рабоч\w*|шт\.?|пк|гб|gb)\b"
    r"|\b(?:до|от|свыше|минимум|максимум|более|менее|около)\s+\d)"
)
VERSION_LABEL = re.compile(r"(?<!\w)(?:версии|версия|version|v)\s*(?=\d)")
NUMBER = re.compile(r"(?<![\w.])\d{6,}(?!\w|\.\d)")
EXPLICIT_ID = re.compile(r"(?:\b(?:sku|id|артикул)\s*[:№#]?\s*([\w-]+)|[#№]\s*(\d+))", re.IGNORECASE)
# Only grammatical words and request framing can be discarded after parsing.
FILLER = {
    "для", "на", "от", "и", "мне", "нужна", "нужен", "нужно", "найди", "купить",
    "покажи", "саму", "сама", "ищу", "заказать",
}
UNSUPPORTED_TERMS = {"без", "кроме", "не", "совместимость", "совместимый", "вместо", "аналог"}
FULL_ROLES = {FULL, "Full"}
OFFER = "SELECT id, group_id, name, url, params, available FROM offers"


def duration_months(value):
    return {
        int(number) * (12 if unit.startswith(("год", "лет", "year")) else 1)
        for number, unit in DURATION.findall(normalize(value))
    }


def fix_astra_pair(match):
    first, second = match.groups()
    if first == "astra" and one_edit(second, "linux"):
        return "astra linux"
    if second == "linux" and one_edit(first, "astra"):
        return "astra linux"
    return match.group()


def extract(text, patterns):
    matched = []
    for value, pattern in patterns:
        if pattern.search(text):
            matched.append(value)
            text = pattern.sub(" ", text)
    return matched, text


def interpret(query, known_id=None):
    # Keep the original query and preserve every digit of ID and version.
    text = query
    id_match = EXPLICIT_ID.search(text)
    if id_match:
        offer_id = next(group for group in id_match.groups() if group is not None)
        text = text[:id_match.start()] + " " + text[id_match.end():]
    else:
        number = None if NUMERIC_CONSTRAINT.search(text) else NUMBER.search(text)
        offer_id = number.group() if number else None
        if number:
            text = text[:number.start()] + " " + text[number.end():]

    if known_id:
        offer_id = known_id
        text = ""
    text = ASTRA_PAIR.sub(fix_astra_pair, normalize_spelling(text))
    text = re.sub(r"\bна\s+год\b", "на 1 год", text)
    has_numeric_constraint = bool(NUMERIC_CONSTRAINT.search(text))
    durations = sorted(duration_months(text))
    duration_fields = {
        "license" if match["license"] else "support" for match in DURATION_FIELD.finditer(text)
    }
    text = DURATION.sub(" ", text)
    if durations:
        text = DURATION_FIELD.sub(" ", text)
    astra = bool(ASTRA.search(text)) and not OTHER_PRODUCT.search(text)
    if astra:
        text = ASTRA.sub(" ", text)
        # «Сертификат поддержки» still requires the catalog role «Техподдержка».
        text = re.sub(r"\bсертификат\w*(?=\s+(?:(?:тех\s*|техническ\w*\s+)?поддержк|support))", " ", text)
    explicit_full = bool(re.search(rf"\b{FULL_VERSION}\b", text))
    combined_roles = bool(ROLE_CONJUNCTION.search(text))
    roles, text = extract(text, ROLES)
    purposes, text = extract(text, PURPOSES) if astra or offer_id else ([], text)
    text = VERSION_LABEL.sub(" ", text)
    versions = sorted(set(VERSION.findall(text)))
    text = VERSION.sub(" ", text)
    remaining = sorted(words(normalize_phrases(text)) - FILLER)
    unsupported = sorted(set(remaining) & UNSUPPORTED_TERMS)
    if has_numeric_constraint or len(durations) > 1 or len(duration_fields) > 1:
        unsupported.append("числовое условие")
    if len(remaining) > MAX_TERMS:
        unsupported.append("длинный запрос")
    if remaining and all(term.isdecimal() for term in remaining) and not (offer_id or astra):
        unsupported.append("число без названия товара")
    if combined_roles or (explicit_full and SUPPORT in roles):
        unsupported.append("несколько ролей")
    if len(versions) > 1:
        unsupported.append("несколько версий")
    role = SUPPORT if SUPPORT in roles else FULL if roles or (astra and not offer_id) else None

    return {
        "mode": "exact_id" if offer_id else "verified_family" if astra else "lexical",
        "target": FAMILY_NAME if astra else None,
        "group_id": FAMILY_ID if astra else None,
        "offer_id": offer_id,
        "role": role,
        "purpose": purposes,
        "versions": versions,
        **({"duration_months": durations[0]} if durations else {}),
        **({"duration_field": next(iter(duration_fields))} if durations and len(duration_fields) == 1 else {}),
        "terms": remaining,
        "unsupported": unsupported,
    }


def store_url(url):
    try:
        parts = urlsplit(url or "")
        return parts.scheme == "https" and parts.netloc == "store.softline.ru" and bool(parts.path.strip("/"))
    except ValueError:
        return False


def matching_roles(role):
    return FULL_ROLES if role == FULL else {role} if role else set()


def offers_for(db, intent):
    if intent["offer_id"]:
        for row in db.execute(OFFER + " WHERE id = ?", (intent["offer_id"],)):
            yield row, None
    elif intent["group_id"]:
        for row in db.execute(OFFER + " WHERE group_id = ? AND available = 1 ORDER BY id", (intent["group_id"],)):
            yield row, None
    else:
        yield from candidate_rows(db, frozenset(intent["terms"]), OFFER, matching_roles(intent["role"]))


def verify(row, intent, correction=None):
    offer_id, group_id, name, url, raw_params, available = row
    if not available or (intent["group_id"] and group_id != intent["group_id"]):
        return None, "availability_or_family"
    if not store_url(url):
        return None, "store_url"

    params = {}
    for key, value in json.loads(raw_params or "[]"):
        params.setdefault(key, set()).add(value)

    roles = params.get("Тип лицензии", set())
    role = next(iter(roles)) if len(roles) == 1 else None
    allowed_roles = matching_roles(intent["role"])
    if allowed_roles and role not in allowed_roles:
        return None, "role"
    purposes = params.get("Назначение", set())
    for purpose in intent["purpose"]:
        allowed = SERVER_VALUES if purpose == SERVER else {WORKSTATION}
        other = {WORKSTATION} if purpose == SERVER else SERVER_VALUES
        if not (purposes & allowed) or purposes & other:
            return None, "purpose"

    title = name or ""
    version_title = title if intent["group_id"] else identity_title(title)
    version_evidence = set(VERSION.findall(version_title))
    for value in params.get("Версия", set()):
        if value:
            version_evidence.update(VERSION.findall(value))
    if intent["versions"] and version_evidence != set(intent["versions"]):
        return None, "version"

    required_duration = intent.get("duration_months")
    if required_duration is not None:
        duration_field = intent.get("duration_field")
        if duration_field == "support" or (duration_field is None and role == SUPPORT):
            durations = set().union(*(
                duration_months(value) for value in params.get("Срок техподдержки", ()) if value
            ))
        elif role == SUPPORT:
            durations = set()
        elif duration_field == "license" or ROLES[0][1].search(normalize(title)):
            # An unlabelled number can refer to bundled support even on a license SKU.
            durations = set().union(*(
                duration_months(match.group()) for match in LICENSE_DURATION.finditer(normalize(title))
            ))
        else:
            durations = duration_months(title)
        if durations != {required_duration}:
            return None, "duration"

    terms = frozenset(intent["terms"])
    if correction:
        original, replacement = correction
        terms = terms - {original} | {replacement}
    if terms:
        evidence = title_identity(title)
        if intent["group_id"]:
            evidence = words(normalize_phrases(title))
            for key in ("Версия", "Назначение", "Совместимая архитектура/платформа", "Сертификаты и стандарты"):
                for value in params.get(key, ()):
                    if value and value != "другое или отсутствует":
                        evidence |= words(normalize_phrases(value))
        if not terms <= evidence:
            # Exact-ID lookups may use a spelling variant in the accompanying
            # name, while retaining the same ID and every explicit constraint.
            typo = candidate_tier(evidence, terms) if intent["offer_id"] and not intent["group_id"] else None
            if not typo:
                return None, "terms"

    return {
        "id": offer_id,
        "group_id": group_id,
        "name": name or offer_id,
        "url": url,
        "role": role,
        "purpose": sorted(purposes),
        "version": sorted(version_evidence),
        "edition": sorted(params.get("Версия", set()) - {"другое или отсутствует"}),
        "architecture": sorted(params.get("Совместимая архитектура/платформа", set()) - {"другое или отсутствует"}),
        "support_level": sorted(params.get("Тип техподдержки", set()) - {"другое или отсутствует"}),
        "support_term": sorted(params.get("Срок техподдержки", set()) - {"другое или отсутствует"}),
    }, None


def search(db, query):
    known_id = None
    if query.isdecimal() and db.execute("SELECT id FROM offers WHERE id = ?", (query,)).fetchone():
        known_id = query
    return search_intent(db, interpret(query, known_id))


def search_intent(db, intent):
    intent = intent.copy()
    cards = []
    seen_urls = set()
    rejected = {}
    for row, correction in (() if intent["unsupported"] else offers_for(db, intent)):
        card, reason = verify(row, intent, correction)
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
        elif card["url"] not in seen_urls:
            seen_urls.add(card["url"])
            cards.append(card)

    if intent["offer_id"] and cards and not intent["target"]:
        intent["target"] = cards[0]["name"]
        intent["group_id"] = cards[0]["group_id"]
    result_count = len(cards)
    shown = 1 if intent["offer_id"] else 4
    if result_count:
        status = "partial" if result_count < shown else "ok"
    elif rejected or any(intent.get(key) for key in ("group_id", "role", "purpose", "versions", "unsupported", "duration_months")):
        status = "unconfirmed"
    else:
        status = "no_matches"

    return {
        "interpretation": intent,
        "status": status,
        "candidate_count": result_count,
        "rejected": rejected,
        "results": cards[:shown],
    }
