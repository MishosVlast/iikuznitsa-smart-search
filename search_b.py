"""Interpret a search and verify offers against the read-only catalog."""

import json
import re
from urllib.parse import urlsplit

from search_a import search as lexical_search, tokens


FAMILY_ID = "121231"
FAMILY_NAME = "Astra Linux Special Edition"
FULL = "Полная версия"
SUPPORT = "Техподдержка"

ASTRA = re.compile(
    r"\b(?:[aа]str[аa]|астр[ауыей]|арста|asrta|alse)"
    r"(?:\s+(?:linux|linxu|liunx|линукс|линкуc|линкус))?"
    r"(?:\s+(?:special\s+edition|se|се|спешл\s+эдиш[ео]н))?\b"
)
OTHER_PRODUCT = re.compile(r"\b(?:крипто\s*про|crypto\s*pro|csp|сканер\w*)\b")
ROLES = (
    (SUPPORT, re.compile(r"\b(?:(?:тех\s*|техническ\w*\s+)?поддержк\w*|support)\b")),
    (FULL, re.compile(r"\b(?:полн\w*\s+верси\w*|full\s+version|лицензи\w*|ос)\b")),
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
VERSION_LABEL = re.compile(r"(?<!\w)(?:версии|версия|version|v)\s*(?=\d)")
NUMBER = re.compile(r"(?<![\w.])\d{6,}(?!\w|\.\d)")
EXPLICIT_ID = re.compile(r"(?:\b(?:sku|id|артикул)\s*[:№#]?\s*([\w-]+)|[#№]\s*(\d+))", re.IGNORECASE)
# Only grammatical words and request framing can be discarded after parsing.
FILLER = {"для", "на", "мне", "нужна", "нужен", "нужно", "найди", "купить", "покажи", "саму", "сама"}
OFFER = "SELECT id, group_id, name, url, params, available FROM offers"


def normalize(value):
    return value.casefold().replace("ё", "е")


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
        number = NUMBER.search(text)
        offer_id = number.group() if number else None
        if number:
            text = text[:number.start()] + " " + text[number.end():]

    if known_id:
        offer_id = known_id
        text = ""
    text = normalize(text)
    astra = bool(ASTRA.search(text)) and not OTHER_PRODUCT.search(text)
    if astra:
        text = ASTRA.sub(" ", text)
        # «Сертификат поддержки» still requires the catalog role «Техподдержка».
        text = re.sub(r"\bсертификат\w*(?=\s+(?:(?:тех\s*|техническ\w*\s+)?поддержк|support))", " ", text)
    explicit_full = bool(re.search(r"\b(?:полн\w*\s+верси\w*|full\s+version)\b", text))
    roles, text = extract(text, ROLES if astra or offer_id else ROLES[:1])
    purposes, text = extract(text, PURPOSES) if astra or offer_id else ([], text)
    text = VERSION_LABEL.sub(" ", text)
    versions = sorted(set(VERSION.findall(text)))
    text = VERSION.sub(" ", text)
    remaining = sorted(tokens(text) - FILLER)
    unsupported = sorted(set(remaining) & {"без", "кроме", "не", "совместимость", "совместимый", "вместо", "аналог"})
    if explicit_full and SUPPORT in roles:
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
        "terms": remaining,
        "unsupported": unsupported,
    }


def store_url(url):
    try:
        parts = urlsplit(url or "")
        return parts.scheme == "https" and parts.netloc == "store.softline.ru" and bool(parts.path.strip("/"))
    except ValueError:
        return False


def offers_for(db, intent):
    if intent["offer_id"]:
        return db.execute(OFFER + " WHERE id = ?", (intent["offer_id"],))
    if intent["group_id"]:
        return db.execute(OFFER + " WHERE group_id = ? AND available = 1 ORDER BY id", (intent["group_id"],))
    candidate_query = " ".join(intent["terms"] + intent["versions"])
    candidates = lexical_search(db, candidate_query)
    return (
        db.execute(OFFER + " WHERE id = ?", (candidate["id"],)).fetchone()
        for candidate in candidates
    )


def verify(row, intent):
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
    if intent["role"] and role != intent["role"]:
        return None, "role"
    purposes = params.get("Назначение", set())
    for purpose in intent["purpose"]:
        allowed = SERVER_VALUES if purpose == SERVER else {WORKSTATION}
        other = {WORKSTATION} if purpose == SERVER else SERVER_VALUES
        if not (purposes & allowed) or purposes & other:
            return None, "purpose"

    version_evidence = set(VERSION.findall(name or ""))
    for value in params.get("Версия", set()):
        version_evidence.update(VERSION.findall(value))
    if not set(intent["versions"]) <= version_evidence:
        return None, "version"

    if intent["terms"]:
        evidence = tokens(normalize(name or ""))
        if intent["mode"] != "lexical":
            for key in ("Версия", "Назначение", "Совместимая архитектура/платформа", "Сертификаты и стандарты"):
                for value in params.get(key, ()):
                    if value != "другое или отсутствует":
                        evidence.update(tokens(normalize(value)))
        if not set(intent["terms"]) <= evidence:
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
    for row in (() if intent["unsupported"] else offers_for(db, intent)):
        card, reason = verify(row, intent)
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
    elif rejected or any(intent[key] for key in ("group_id", "role", "purpose", "versions", "unsupported")):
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
