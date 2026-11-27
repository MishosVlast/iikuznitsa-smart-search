"""Interpret a search and verify offers against the read-only catalog."""

import json
import re
import upgrade_search
from urllib.parse import urlsplit

from title_index import candidates as title_candidates, detail_candidates

from catalog_terms import (
    MAX_TERMS, WORDS, sound_key, product_identity_tokens, match_offer_words, fragment_tokens, fragment_match, candidate_rows, candidate_tier, head_tokens, identity_title, name_head, normalize,
    normalize_phrases, normalize_spelling, omitted_letters, one_edit, recover_names, same_catalog_title, title_parts, HEAD_END, title_identity, words,
)


FAMILY_ID = "121231"
FAMILY_NAME = "Astra Linux Special Edition"
FULL = "Полная версия"
SUPPORT = "Техподдержка"
RENEWAL = "Продление"
CROSS_GRADE = "Смена продукта"
RENEWAL_PHRASE = re.compile(r"\bпродлени[еяю]\s+(?:лицензи[июй]|подписки)\b")
CROSS_GRADE_PHRASE = re.compile(r"\bcross[\s-]+grade\b")

ASTRA = re.compile(
    r"\b(?:[aа]str[аa]|астр[ауыей]|арста|asrta|alse)"
    r"(?:\s+(?:linux|linxu|liunx|линукс|линкуc|линкус|линух))?"
    r"(?:\s+(?:special\s+edition|se|се|спешл\s+эдиш[ео]н))?\b"
)
ASTRA_PAIR = re.compile(
    r"\b([a-z]{4,8})\s+([a-z]{4,8})\b"
    r"|\b(ас[а-я]{2,6})\s+(л[а-я]{2,8})\b"
)
OTHER_PRODUCT = re.compile(r"\b(?:крипто\s*про|crypto\s*pro|cryptopro|csp|цсп|сканер\w*)\b")
SUPPORT_WORD = r"(?:(?:тех\s*|техническ\w*\s+)?поддержк\w*|support)"
BUNDLE_REQUEST = re.compile(r"\bс\s+(?:включенной\s+)?(?:тех\s*поддержкой|технической\s+поддержкой|"
                            r"поддержкой(?=\s*(?:$|на\s+\d)))\b")
BUNDLE_EVIDENCE = re.compile(r"(?:(?:\bлицензи[яию]\s*\+|\bвключает|\bвключая)\s+"
                             r"(?:тех\s*поддержк\w*|техническ\w*\s+поддержк\w*)|"
                             r"\bс\s+(?:включенной\s+)?(?:тех\s*поддержкой|технической поддержкой))")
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
    ("Рабочая станция", re.compile(r"\b(?:рабоч\w*\s+(?:станци|стацни)\w*|workstation)\b")),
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
    r"|\b\d+\s*(?:руб\w*|пользовател\w*|устройств\w*|рабоч\w*|шт\.?|пк|гб|gb|сотрудник\w*|users?|seats?|devices?|pcs?)\b"
    r"|\bна\s+\d{4,}\s+(?:год\w*|лет|месяц\w*)\b"
    r"|\b(?:до|от|свыше|минимум|максимум|более|менее|около)\s+\d)"
)
EXACT_COUNT = re.compile(
    r"(?<![\w.,+<>≤≥±-])([1-9]\d{0,3})\s+(пользовател(?:ь|я|ей)|устройств(?:о|а)?|сотрудник(?:а|ов)?|уз(?:ел|ла|лов)|nodes?|лицензи(?:я|ю|и|й)|licenses?|licences?|рабоч(?:ее|их)\s+мест(?:о|а)?|пк|users?|seats?|devices?|pcs?)\b"
)
COUNT_BOUND = re.compile(r"\b(?:до|от|свыше|минимум|максимум|более|менее|около|не|без|up to|at least|at most|more than|less than)\s*$")


def exact_count(text):
    matches = [match for match in EXACT_COUNT.finditer(text)
               if not (match[2].startswith(("лицензи", "licen")) and
                       re.search(r"\b(?:стоимость|цена|цена за|за|per|price per|cost per)\s*$",
                                 text[:match.start()]))]
    if len(matches) != 1 or COUNT_BOUND.search(text[:matches[0].start()]):
        return None
    count = matches[0]
    if any(
        item.span() != count.span() and item.start() < count.end() and count.start() < item.end()
        for item in NUMERIC_CONSTRAINT.finditer(text)
    ):
        return None
    return count


def count_value(match):
    unit = match[2]
    if unit.startswith(("пользовател", "user")):
        return match[1], "пользователь"
    if unit.startswith(("устройств", "device")):
        return match[1], "устройство"
    if unit.startswith(("лицензи", "licen")):
        return match[1], "лицензия"
    if unit.startswith(("уз", "node")):
        return match[1], "узел"
    if unit.startswith("сотрудник"):
        return match[1], "сотрудник"
    if unit.startswith("рабоч"):
        return match[1], "рабочее место"
    return match[1], "seat" if unit.startswith("seat") else "пк"


VERSION_LABEL = re.compile(r"(?<!\w)(?:версии|версия|version|v)\s*(?=\d+\.\d)")
NUMBER = re.compile(r"(?<![\w.])\d{6,}(?!\w|\.\d)")
EXPLICIT_ID = re.compile(r"(?:\b(?:sku|id|артикул(?:у|а|ом|е)?)\b(?:\s*[:№#]\s*|\s+)([\w-]+)|[#№]\s*(\d+))", re.IGNORECASE)
# Only grammatical words and request framing can be discarded after parsing.
FILLER = {
    "для", "на", "от", "и", "мне", "нужна", "нужен", "нужно", "найди", "купить",
    "покажи", "саму", "сама", "ищу", "заказать",
}
UNSUPPORTED_TERMS = {"без", "кроме", "не", "совместимость", "совместимый", "вместо", "аналог"}
FULL_ROLES = {FULL, "Full"}
OFFER = "SELECT id, group_id, name, url, params, available FROM offers"
MAX_NAME_ALTERNATIVES = 8


def duration_months(value):
    return {
        int(number) * (12 if unit.startswith(("год", "лет", "year")) else 1)
        for number, unit in DURATION.findall(normalize(value))
    }


def fix_astra_pair(match):
    first, second, brand, platform = match.groups()
    if brand:
        # Both fragments must support the same identity. Keep surrounding constraints.
        if brand in {"астр", "астра", "астры", "астру", "астре", "астрой"} or (
            one_edit(brand, "астра") and platform.startswith("линукс")
        ):
            for ending in ("ом", "а", "у", "е", ""):
                stem = platform[:-len(ending)] if ending and platform.endswith(ending) else platform
                prefix = "линукс"[:len(stem)]
                if len(stem) >= 3 and (stem == prefix or one_edit(stem, prefix) or one_edit(stem, "линукс")):
                    return "astra linux"
        return match.group()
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


EDITION_NAME = r"(?:enterprise|professional|standard|standart|basic|premium|pro|расширенн(?:ая|ый|ую|ой))"
EDITION_PHRASE = re.compile(rf"\b(?:редакци[яию]\s+({EDITION_NAME})|({EDITION_NAME})\s+редакци[яию])\b")


def edition_key(word):
    if word.startswith("расширенн"):
        return "расширенная"
    return word


def offer_editions(title, params):
    heading = normalize(HEAD_END.split(title, maxsplit=1)[0])
    structured = {edition_key(normalize(v)) for v in params.get("Редакция", ())
                  if v and normalize(v) != "другое или отсутствует"}
    if structured:
        return structured
    named = []
    named.extend(re.findall(rf"\b{EDITION_NAME}\b", heading))
    normalized = normalize(title)
    named.extend(re.findall(rf"\b({EDITION_NAME})\s+edition\b", normalized))
    for match in EDITION_PHRASE.finditer(normalized):
        named.append(match[1] or match[2])
    return {edition_key(normalize(v)) for v in named}


def interpret(query, known_id=None, *, infer_astra=True, infer_id=True, subscription=False):
    # Keep the original query and preserve every digit of ID and version.
    text = query
    id_match = EXPLICIT_ID.search(text)
    if id_match:
        offer_id = next(group for group in id_match.groups() if group is not None)
        text = text[:id_match.start()] + " " + text[id_match.end():]
    else:
        number = NUMBER.search(text) if infer_id and not NUMERIC_CONSTRAINT.search(text) else None
        offer_id = number.group() if number else None
        if number:
            text = text[:number.start()] + " " + text[number.end():]

    if known_id:
        offer_id = known_id
        text = ""
    text = ASTRA_PAIR.sub(fix_astra_pair, normalize_spelling(text))
    # The decimal separator in a CSP release name does not change the release.
    text = re.sub(r"(\b(?:крипт[оа][\s-]*про|crypto[\s-]*pro)\s+(?:csp|цсп)(?:\s+версии)?\s+\d+),(\d+)\b",
                  r"\1.\2", text)
    text = re.sub(r"\bред\s+ос\b", "редос", text)
    text = re.sub(r"\bна\s+год\b", "на 1 год", text)
    excluded = re.search(r"\bбез\s+([а-яё]{4,})\s*$", text)
    if excluded and len(fragment_tokens(text[:excluded.start()])) >= 2:
        text = text[:excluded.start()]
    else:
        excluded = None
    if excluded is None:
        prefix = re.match(r"^без\s+([а-яё]{4,})\s+(.+)$", text)
        if prefix and len(fragment_tokens(prefix[2])) >= 2:
            excluded = prefix
            text = prefix[2]
    editions = sorted({edition_key(m[1] or m[2]) for m in EDITION_PHRASE.finditer(text)})
    if editions:
        text = EDITION_PHRASE.sub(" ", text)
    bundle = BUNDLE_REQUEST.search(text)
    support_duration = bool(bundle and re.match(r"\s+на\s+\d+", text[bundle.end():]))
    if bundle:
        text = text[:bundle.start()] + " " + text[bundle.end():]
    quantity = exact_count(text)
    if quantity is not None:
        text = text[:quantity.start()] + " " + text[quantity.end():]
    has_numeric_constraint = bool(NUMERIC_CONSTRAINT.search(text))
    durations = sorted(duration_months(text))
    duration_fields = {
        "license" if match["license"] else "support" for match in DURATION_FIELD.finditer(text)
    }
    if support_duration:
        duration_fields.add("support")
    text = DURATION.sub(" ", text)
    if durations:
        text = DURATION_FIELD.sub(" ", text)
    astra_company = re.search(r"\b(\w+)\s+астра\b", text)
    publisher = re.search(r"\bгруппа\s+([а-я]{4,6})\b", text)
    astra = infer_astra and bool(ASTRA.search(text)) and not OTHER_PRODUCT.search(text) and not (publisher and one_edit(publisher[1], "астра")) and not (
        astra_company and (astra_company[1] == "группа" or one_edit(astra_company[1], "группа"))
    )
    if astra:
        text = re.sub(r"^установить\s+", "", text)
        text = ASTRA.sub(" ", text)
        # «Сертификат поддержки» still requires the catalog role «Техподдержка».
        text = re.sub(r"\bсертификат\w*(?=\s+(?:(?:тех\s*|техническ\w*\s+)?поддержк|support))", " ", text)
    explicit_full = bool(re.search(rf"\b{FULL_VERSION}\b", text))
    combined_roles = bool(ROLE_CONJUNCTION.search(text))
    renewal = bool(RENEWAL_PHRASE.search(text))
    cross_grade = bool(CROSS_GRADE_PHRASE.search(text))
    if cross_grade:
        text = CROSS_GRADE_PHRASE.sub(" ", text)
    roles, text = extract(text, ROLES)
    if renewal:
        text = re.sub(r"\bпродлени[еяю]\b", " ", text)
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
    if combined_roles or (explicit_full and (SUPPORT in roles or renewal or cross_grade)) or (renewal and cross_grade):
        unsupported.append("несколько ролей")
    if len(versions) > 1:
        unsupported.append("несколько версий")
    role = SUPPORT if SUPPORT in roles else FULL if bundle or roles or (astra and not offer_id) else None
    if renewal or cross_grade:
        if SUPPORT in roles:
            unsupported.append("несколько ролей")
        role = RENEWAL if renewal else CROSS_GRADE

    if (subscription and role == FULL and not bundle and not explicit_full
            and re.search(r"\b(?:подписк\w*|subscription)\b", query, re.I)
            and not re.search(r"\b(?:лицензи\w*|licen[sc]e)\b", query, re.I)):
        role = "Подписка"

    return {
        "mode": "exact_id" if offer_id else "verified_family" if astra else "lexical",
        "target": FAMILY_NAME if astra else None,
        "group_id": FAMILY_ID if astra else None,
        "offer_id": offer_id,
        "role": role,
        **({"requested_editions": editions} if editions else {}),
        "purpose": purposes,
        **({"bundled_support": True} if bundle else {}),
        **({"excluded": excluded[1]} if excluded else {}),
        "versions": versions,
        **({"quantity": list(count_value(quantity))} if quantity else {}),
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
    if role == CROSS_GRADE:
        return {"Перекрестное обновление", "Миграция"}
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


def verify(row, intent, correction=None, *, recovered_terms=None):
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
    if intent["role"] == CROSS_GRADE and role == "Миграция" and not CROSS_GRADE_PHRASE.search(normalize(name or "")):
        return None, "role"
    purposes = params.get("Назначение", set())
    for purpose in intent["purpose"]:
        allowed = SERVER_VALUES if purpose == SERVER else {WORKSTATION}
        other = {WORKSTATION} if purpose == SERVER else SERVER_VALUES
        if not (purposes & allowed) or purposes & other:
            return None, "purpose"

    title = name or ""
    if intent.get("excluded") and (re.search(r"\bне\s+без\b", normalize(title)) or not re.search(
        r"\bбез\s+" + re.escape(intent["excluded"]) + r"(?=\s*(?:$|[,;.)]|на\s+\d|продлени[еяю]\b))",
        normalize(title),
    )):
        return None, "exclusion"
    bundle_evidence = None
    if intent.get("bundled_support"):
        normalized = normalize(title)
        bundle_evidence = BUNDLE_EVIDENCE.search(normalized)
        if not bundle_evidence or re.search(r"\b(?:без|не включает|не включая)\b", normalized):
            return None, "bundled_support"
    if intent.get("requested_editions"):
        if (re.search(r"\b(?:from|to|переход с|обновление с|апгрейд с)\b", normalize(title))
                or not set(intent["requested_editions"]) <= offer_editions(title, params)):
            return None, "edition"
    version_title = title if intent["group_id"] else identity_title(title)
    version_evidence = set(VERSION.findall(VERSION_LABEL.sub(" ", version_title)))
    # Some feeds put the licensed version immediately after the model, e.g.
    # "Model (лицензия 23.5, ...)". Do not infer it from arbitrary suffixes.
    if intent["versions"] and not intent["group_id"]:
        license_version = re.match(r"^[^(),;]+\(\s*лицензия\s+(\d+(?:\.\d+)+)\s*[,)]", title, re.I)
        if license_version:
            version_evidence.add(license_version[1])
    for value in params.get("Версия", set()):
        if value:
            version_evidence.update(VERSION.findall(value))
    if intent["versions"] and version_evidence != set(intent["versions"]):
        return None, "version"

    if intent.get("quantity"):
        count = exact_count(normalize(title))
        number, unit = intent["quantity"]
        nodes = {v for v in params.get("К-во узлов", ()) if v.isdecimal()} if unit == "узел" else set()
        if nodes and number not in nodes:
            return None, "quantity"
        if count is not None and count_value(count)[1] == unit:
            if count_value(count)[0] != number:
                return None, "quantity"
        elif not nodes:
            return None, "quantity"

    required_duration = intent.get("duration_months")
    if required_duration is not None:
        duration_field = intent.get("duration_field")
        if duration_field == "support" or (duration_field is None and role == SUPPORT):
            durations = set().union(*(
                duration_months(value) for value in params.get("Срок техподдержки", ()) if value
            ))
            if duration_field == "support" and bundle_evidence:
                after = normalize(title)[bundle_evidence.end():]
                attached = re.match(r"\s*(?:на\s+)?(" + DURATION.pattern + r")", after)
                if attached:
                    durations.update(duration_months(attached[0]))
        elif role == SUPPORT:
            durations = set()
        elif duration_field == "license" or ROLES[0][1].search(normalize(title)):
            # An unlabelled number can refer to bundled support even on a license SKU.
            durations = set().union(*(
                duration_months(match.group()) for match in LICENSE_DURATION.finditer(normalize(title))
            ))
        else:
            durations = duration_months(title)
        if not durations and role != SUPPORT and duration_field != "support" and not ROLES[0][1].search(normalize(title)):
            durations = {months for value in params.get("Срок действия", ()) for months in duration_months(value)}
        if durations != {required_duration}:
            return None, "duration"

    terms = frozenset(intent["terms"]) if recovered_terms is None else recovered_terms
    if correction:
        original, replacement = correction
        terms = terms - {original} | {replacement}
    if terms:
        evidence = title_identity(title)
        if recovered_terms is not None:
            evidence = head_tokens(name_head(title)).keys()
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
        **({"hardware": True} if params.get("Тип продукта") == {"электроника"} else {}),
        "purpose": sorted(purposes),
        "version": sorted(version_evidence),
        "edition": sorted(params.get("Версия", set()) - {"другое или отсутствует"}),
        "architecture": sorted(params.get("Совместимая архитектура/платформа", set()) - {"другое или отсутствует"}),
        "support_level": sorted(params.get("Тип техподдержки", set()) - {"другое или отсутствует"}),
        "support_term": sorted(params.get("Срок техподдержки", set()) - {"другое или отсутствует"}),
    }, None


# Category IDs from the Softline feed. Match the entire request so an explicit
# budget, platform, number of seats or product version can never be discarded.
SHOPPING_TASKS = (
    (r"(?:открыть|распаковать) (?:zip|rar|архив)|архиватор", "Архиваторы", ("717","6")),
    (r"(?:(?:настроить|сделать|делать) )?(?:резервные копии|резервную копию|резервное копирование|б[эе]капы?)",
     "Резервное копирование", ("1033", "434126")),
    (r"(?:подключиться к компьютеру удаленно|удаленно подключиться к компьютеру|удаленный доступ к компьютеру)",
     "Удалённый доступ", ("327028", "327029", "327030")),
    (r"(?:защитить домашний компьютер от вирусов|антивирус для (?:дома|домашнего компьютера))",
     "Антивирус для дома", ("3775",)),
    (r"(?:защитить компьютеры компании от вирусов|антивирус для (?:организации|компании|офиса))",
     "Антивирус для организации", ("650",)),
)


def by_task(db, query):
    text = normalize(query).strip(" .!?")
    text = re.sub(r"^(?:мне )?(?:хочу|нужен|нужна|нужно|помогите|как|ищу)\s+", "", text)
    text = re.sub(r"^программа (?:чтобы|для)\s+", "", text)
    vendor = None
    brand = re.fullmatch(r"антивирус (касперск(?:ий|ого)|kaspersky|доктор веб|dr\.?web|pro32) (для .+)", text)
    if brand:
        word, audience = brand.groups()
        vendor = ("PRO32" if word == "pro32" else "Доктор Веб" if word in ("drweb","dr.web","доктор веб")
                  else "«Лаборатория Касперского»")
        text = "антивирус " + audience
    for pattern, label, categories in SHOPPING_TASKS:
        if not re.fullmatch(pattern, text):
            continue
        if not {"category_id", "vendor"} <= {row[1] for row in db.execute("PRAGMA table_info(offers)")}:
            return None
        intent = interpret("")
        intent.update(mode="task", target=f"{label} · {vendor}" if vendor else label, role=FULL)
        placeholders = ",".join("?" for _ in categories)
        cards = {}
        filters = f" WHERE available=1 AND category_id IN ({placeholders})"
        args = categories
        if vendor:
            filters += " AND vendor=?"
            args = (*categories, vendor)
        for row in db.execute(OFFER + filters + " ORDER BY id", args):
            if label == "Архиваторы":
                name = normalize(row[2] or "")
                if "архиватор" not in name and "winrar" not in name:
                    continue
                if text.endswith(("rar","zip")) and "winrar" not in name:
                    continue
            card, _ = verify(row, intent)
            # Dr.Web labels some initial licenses as «Базовая». Require an
            # explicit antivirus license and exclude renewals and server products.
            if not card and vendor == "Доктор Веб":
                name = normalize(row[2] or "")
                if ("антивирус" in name and "лицензия" in name and
                    not re.search(r"продлен|переход|сервер|gateway|mobile|без компонент", name)):
                    card, _ = verify(row, {**intent, "role": "Базовая"})
            if card:
                cards.setdefault(card["group_id"] or card["id"], card)
            if len(cards) == 4:
                break
        if cards:
            return {"interpretation": intent, "status": "ok" if len(cards)==4 else "partial",
                    "candidate_count": len(cards), "rejected": {}, "results": list(cards.values())}
    return None


EN_KEYS = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
RU_KEYS = "йцукенгшщзхъфывапролджэячсмитьбю"


def transliterated_name(db, query):
    tokens = set(re.findall(r"\b[а-яё]{4,}\b", query.casefold()))
    if not tokens or not db.execute("SELECT 1 FROM sqlite_master WHERE name='phonetic_names' AND type='table'").fetchone():
        return None
    replacements = {}
    for token in tokens:
        if token in UNSUPPORTED_TERMS or token in FILLER:
            continue
        rows = db.execute("SELECT word FROM phonetic_names WHERE key=? LIMIT 2", (sound_key(token),)).fetchall()
        if len(rows) != 1:
            continue
        word = rows[0][0]
        if word in {"support", "license", "server", "full", "version", "user", "home", "upgrade"}:
            continue
        if db.execute("SELECT 1 FROM identity_terms WHERE word=? LIMIT 1", (token,)).fetchone():
            continue
        replacements[token] = word
    if not replacements:
        return None
    return WORDS.sub(lambda match: replacements.get(match[0].casefold(), match[0]), query)


def repeated_letter_reading(db, query):
    """Repair a doubled letter only when exactly one catalog spelling exists."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='offer_terms' AND type='table'").fetchone():
        return query

    def restore(match):
        word = match[0].casefold()
        if not word.isalpha() or len(word) < 4 or not re.search(r"(.)\1", word):
            return match[0]
        exists = "SELECT 1 FROM offer_terms WHERE word=? LIMIT 1"
        if db.execute(exists, (word,)).fetchone():
            return match[0]
        candidates = {word[:i] + word[i + 1:] for i in range(1, len(word)) if word[i - 1] == word[i]}
        found = [candidate for candidate in candidates if db.execute(exists, (candidate,)).fetchone()]
        return found[0] if len(found) == 1 else match[0]

    return WORDS.sub(restore, query)


def contextual_reading(db, query):
    """Resolve one unknown word against titles containing all the other words."""
    phrase = set(fragment_tokens(query))
    if not 2 <= len(phrase) <= 12 or not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='offer_terms'"
    ).fetchone():
        return query
    unknown = [w for w in phrase if not db.execute(
        "SELECT 1 FROM offer_terms WHERE word=? LIMIT 1", (w,)
    ).fetchone()]
    if len(unknown) != 1 or len(unknown[0]) < 3 or not unknown[0].isalpha():
        return query
    original = unknown[0]
    anchors = phrase - {original}
    options = set()
    for index, (_, title) in enumerate(detail_candidates(db, anchors, 0)):
        if index >= 512:
            return query
        for word in set(fragment_tokens(title)) - anchors:
            if word.isalpha() and len(word) >= 4 and (one_edit(original, word)
                    or (len(original) >= 5 and omitted_letters(original, word))):
                options.add(word)
        if len(options) > 1:
            return query
    if not options:
        return query
    restored = options.pop()
    return WORDS.sub(lambda m: restored if normalize_spelling(m[0]) == original else m[0], query)


def corroborated_title(db, query, intent):
    """Resolve an entire catalog label, retaining punctuation and model numbers."""
    parts = title_parts(query)
    if not 3 <= len(parts) <= 64 or sum(w.isalpha() for w in parts) < 2:
        return []
    if re.search(r"\b(?:артикул|sku)\b|^\s*(?:id\b|№)|[#<>≤≥₽$€]", query, re.I):
        return []
    if set(intent["unsupported"]) - {"числовое условие"}:
        return []
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='title_anchors'").fetchone():
        return []
    best = None
    readings = set()
    matches = []
    for sku, _, title, url in title_candidates(db, parts):
        if not store_url(url):
            continue
        for label in (title, HEAD_END.split(title, maxsplit=1)[0]):
            words = title_parts(label)
            if not same_catalog_title(parts, words):
                continue
            rank = (parts != words, label != title)
            if best is None or rank < best:
                best, readings, matches = rank, set(), []
            if rank == best:
                readings.add(words)
                matches.append((sku, label))
            break
    if len(readings) != 1:
        return []
    cards = []
    for sku, label in sorted(set(matches)):
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        card, _ = verify(row, intent, recovered_terms=frozenset())
        if card and verify(row, interpret(label), recovered_terms=frozenset())[0]:
            cards.append(card)
    return cards


def volume_offers(db, query):
    # A printer series followed by its cartridge volume can look like a
    # grouped thousands value. Require the literal series, volume and unit
    # together in a cartridge title and check the manufacturer independently.
    match = re.fullmatch(
        r"([a-zа-яё][a-zа-яё .-]{1,30}?)\s+([a-z0-9-]*\d[a-z0-9-]*)\s+"
        r"([1-9]\d{0,3})[ -]*(мл|ml)", query.strip(), re.I)
    if not match:
        return []
    maker, model, amount, unit = match.groups()
    phrase = fragment_tokens(f"{model} {amount} {unit}")
    matches = []
    for sku, title in detail_candidates(db, phrase, 0):
        tokens = fragment_tokens(title)
        if (not tokens or tokens[0] not in {"картридж", "чернила", "чернильница"}
                or not any(tokens[i:i+len(phrase)] == phrase for i in range(len(tokens) - len(phrase) + 1))):
            continue
        vendor = db.execute("SELECT vendor FROM offers WHERE id=?", (sku,)).fetchone()[0]
        if not vendor or fragment_tokens(vendor) != fragment_tokens(maker):
            continue
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        card, _ = verify(row, interpret(""))
        if card:
            matches.append(card)
    return sorted(matches, key=lambda c: c["id"])


def directed_upgrade(db, query, upgrade, *, cross_grade=False, license_model="", seats="",
                     product_rows=None, diversify_versions=False, preferred_cards=(), article_rerank=None,
                     fifth_sku=None, show_fifth=False):
    intent = interpret("", infer_id=False, infer_astra=False)
    intent.update(mode="upgrade", target=query.strip())
    result = {"interpretation": intent, "status": "unconfirmed", "candidate_count": 0,
              "rejected": {}, "results": []}
    cards = []
    if license_model or seats:
        intent["license_model"] = license_model
        intent["seats"] = seats
    rows = upgrade_search.matching_rows(db, upgrade, OFFER) if product_rows is None else product_rows
    for row in rows:
        package = upgrade_search.altova_package(db, row)
        if license_model or seats:
            if not package or (license_model and package[0] != license_model) or (seats and package[1] != int(seats)):
                continue
        card, _ = verify(row, intent)
        if card and (not cross_grade or card["role"] == "Перекрестное обновление"):
            if package:
                card["license_package"] = f"{upgrade_search.LICENSE_MODELS[package[0]]} · {package[1]} польз."
            cards.append(card)
    if diversify_versions:
        cards = upgrade_search.cover_version_transition(cards)
        cards = upgrade_search.cover_source_options(cards)
        cards = upgrade_search.cover_parallel_routes(cards)
    if preferred_cards:
        preferred_urls = {card["url"] for card in preferred_cards}
        cards = [*preferred_cards, *(card for card in cards if card["url"] not in preferred_urls)]
    if article_rerank:
        cards = article_rerank(cards)
    if cards:
        update_cards(result, cards)
        if show_fifth and len(result["results"]) == 4:
            shown_urls = {card["url"] for card in result["results"]}
            fifth = next((card for card in cards if (fifth_sku is None or card["id"] == fifth_sku)
                          and card["url"] not in shown_urls), None)
            if fifth:
                result["results"].append(fifth)
        result["choose_offer"] = len(cards) > 1
    return result


def qualified_title(db, query):
    """Resolve compact model and edition requests against available offer titles."""
    text = REQUEST_PREFIX.sub("", query.strip()).casefold()
    capacity = re.search(r"\b(\d+)\s*(?:тб|tb)\b", text)
    edition = re.fullmatch(r"([a-z][a-z0-9 -]+) (standard|professional|enterprise)", text)
    if capacity:
        compact = text[:capacity.start()] + capacity[1] + "tb" + text[capacity.end():]
        if not re.fullmatch(r"[\w -]+", compact):
            return None
        terms = compact.split()
    elif edition:
        terms = text.split()
    else:
        return None
    if len(terms) < 2 or len(terms) > 12:
        return None
    cards = []
    for sku, title in detail_candidates(db, terms, 0):
        if edition and (not set(edition[1].split()) <= set(fragment_tokens(name_head(title)))
                        or not re.search(r"\bверсии\s+" + edition[2] + r"\b", title, re.I)):
            continue
        title_words = set(re.findall(r"\w+", title.casefold()))
        if not set(terms) <= title_words:
            continue
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        card, _ = verify(row, interpret("", sku))
        if card:
            cards.append(card)
    if not cards:
        return None
    result = {"interpretation": {**interpret(""), "mode":"catalog_title", "target":query},
              "candidate_count":0}
    update_cards(result, cards)
    result["choose_offer"] = len(cards) > 1
    return result


def search(db, query):
    query = normalize_offer_request(query)
    if not EXPLICIT_ID.match(query) and (literal := literal_title(db, query)):
        return literal
    qualified = qualified_title(db, query)
    if qualified:
        return qualified
    package = upgrade_search.package_request(query)
    if package:
        clean, model, seats, invalid = package
        if model and not invalid:
            clean = upgrade_search.correct_package_action(clean)
        upgrade = upgrade_search.request(clean)
        if upgrade is not None:
            return directed_upgrade(db, query, ((), (), ()) if invalid else upgrade,
                                    license_model=model, seats=seats)
        # Without both versions preserve the stated product and distinguish
        # an explicit upgrade request from a search for any matching license.
        action = upgrade_search.ACTION.search(clean)
        product = upgrade_search.tokens(upgrade_search.ACTION.sub(" ", clean))
        if model and 1 <= len(product) <= 5:
            rows = db.execute(OFFER + " WHERE available=1 AND url LIKE '%/altova/%' ORDER BY id")
            matches = [row for row in rows if upgrade_search.contains(product, set(upgrade_search.tokens(
                re.split(r"[,;(]", row[2] or "", maxsplit=1)[0])))]
            if matches:
                spec = ((), product, ())
                candidates = None if action else matches
                result = directed_upgrade(db, query, spec, license_model=model, seats=seats,
                                          product_rows=[] if invalid else candidates,
                                          diversify_versions=bool(action and seats and not invalid))
                visible = result["results"]
                rerank = None
                if action and seats:
                    rerank = upgrade_search.article_reranker(
                        visible, prefer_in_product=action[0] not in {"переход", "перейти"},
                    )
                fifth_product = None
                if action and not invalid and seats and action[0] not in {"переход", "перейти"}:
                    names = tuple(word for word in product if word != "altova")
                    if len(names) == 1:
                        fifth_product = next((name for name in ("umodel", "databasespy", "mapforce", "diffdog")
                                              if upgrade_search.contains(names, {name})), None)
                fifth_sku = "514227" if (fifth_product, model, seats) == ("umodel", "n", "50") else None
                if action and not invalid and (len(visible) < 4 or rerank or fifth_product):
                    # Check articles for open slots and missing source releases.
                    fallback = upgrade_search.matching_rows(db, spec, OFFER, clarify=True)
                    expanded = directed_upgrade(db, query, spec, license_model=model, seats=seats,
                                                product_rows=fallback, diversify_versions=bool(seats),
                                                preferred_cards=visible, article_rerank=rerank, fifth_sku=fifth_sku,
                                                show_fifth=bool(fifth_product))
                    if len(visible) < 4 or expanded["results"] != visible:
                        result = expanded
                if not action:
                    result["interpretation"]["mode"] = "license_package"
                if action and not invalid:
                    result["upgrade_product_query"] = clean
                return result
    upgrade = upgrade_search.request(query)
    if upgrade is not None:
        return directed_upgrade(db, query, upgrade)
    result = search_text(db, query)
    intent = result["interpretation"]
    # A bare product name can mean a first purchase. Keep role constraints
    # from the query and expose verified initial licenses before renewals.
    if intent["mode"] == "lexical" and not intent["role"] and tuple(intent["terms"]) in {
        ("вс", "сканер"), ("вс", "сканер", "эшелон"), ("вс", "нпо", "сканер", "эшелон"),
        ("бэкап", "кибер"), ("бэкап", "киберпротект"),
    }:
        initial = search_intent(db, {**intent, "role": FULL})
        if initial["results"]:
            update_cards(result, initial["results"] + result["results"])
    if not result["results"] and intent["mode"] != "vendor_code" and (cards := corroborated_title(db, query, intent)):
        result["interpretation"] = {**intent, "mode": "catalog_title", "target": query,
                                    "offer_id": None, "unsupported": []}
        update_cards(result, cards)
        result["choose_offer"] = len(cards) > 1
        return result
    if not result["results"] and intent["mode"] == "lexical" and (cards := volume_offers(db, query)):
        result["interpretation"] = {**intent, "unsupported": [], "target": query.strip()}
        update_cards(result, cards)
        result["choose_offer"] = len(cards) > 1
        return result
    if not result["results"] and intent["mode"] in {"lexical", "exact_id"} and not EXPLICIT_ID.search(query):
        # A plain number can be a quantity in the product name. A stated SKU
        # and an existing catalog ID always keep their original interpretation.
        number = intent.get("offer_id")
        literal_number = bool(number and not query.strip().isdecimal() and
                              not db.execute("SELECT 1 FROM offers WHERE id=?", (number,)).fetchone())
        if intent["mode"] == "lexical" or literal_number:
            reading = repeated_letter_reading(db, query)
            if reading == query and not intent["unsupported"]:
                reading = contextual_reading(db, query)
            if reading != query:
                retried = search_text(db, reading)
                if retried["results"]:
                    retried["spelling_query"] = reading
                    return retried
            revised = interpret(reading, infer_id=not literal_number, subscription=True)
            if literal_number or revised["role"] == "Подписка":
                cards = detailed_cards(db, reading, revised, infer_id=not literal_number, subscription=True)
                if cards:
                    result["interpretation"] = revised
                    update_cards(result, cards)
                    if len(result["results"]) > 1:
                        result["choose_offer"] = True
                    if reading != query:
                        result["spelling_query"] = reading
    if not result["results"] and intent["mode"] in {"lexical", "exact_id"} and not EXPLICIT_ID.search(query):
        inferred = intent.get("offer_id")
        if not inferred or not db.execute("SELECT 1 FROM offers WHERE id=?", (inferred,)).fetchone():
            reading = interpret(query, infer_id=False, subscription=True)
            extra = detailed_cards(db, query, reading, extended=True, infer_id=False, subscription=True)
            if extra:
                result["interpretation"] = reading
                update_cards(result, extra)
                result["choose_offer"] = len(extra) > 1
    if result["results"] or result.get("suggestions") or result.get("variant_picker"):
        return result
    if result["interpretation"]["mode"] in {"exact_id", "vendor_code"}:
        return result
    alternate = transliterated_name(db, query)
    if alternate:
        candidate = search_text(db, alternate)
        if candidate["results"]:
            candidate["transliterated_query"] = alternate
            return candidate
    text = query.casefold().strip()
    # Change the keyboard only for text typed entirely in one layout.
    if len(text) < 4 or len(text) > 120 or not re.fullmatch(r"[а-яёa-z\s.,;'\[\]]+", text):
        return result
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 4:
        return result
    if all(ch in EN_KEYS for ch in letters):
        alt = text.translate(str.maketrans(EN_KEYS,RU_KEYS))
    elif all(ch in RU_KEYS for ch in letters):
        alt = text.translate(str.maketrans(RU_KEYS,EN_KEYS))
    else:
        return result
    corrected = search_text(db, alt)
    if corrected["results"] or corrected.get("suggestions") or corrected.get("variant_picker"):
        corrected["layout_query"] = alt
        return corrected
    return result


def fragment_cards(db, query, intent):
    if intent["mode"] != "lexical" or intent["unsupported"] or not re.fullmatch(r"[\w .-]+", query):
        return []
    phrase = fragment_tokens(query)
    if not 3 <= len(phrase) <= 6 or not any(w.isalpha() and len(w) >= 4 for w in phrase):
        return []
    matches = []
    for sku, title in detail_candidates(db, phrase):
        heading = HEAD_END.split(title, maxsplit=1)[0]
        match = fragment_match(phrase, heading)
        if not match:
            continue
        window, distance = match
        # A platform after "for" or "для" alone does not identify the product.
        if not any(w.isalpha() and len(w) >= 3 and w in product_identity_tokens(title)
                   for w in window):
            continue
        corrected = query
        if distance:
            before, after = next((a,b) for a,b in zip(phrase,window) if a != b)
            corrected = re.sub(r"\b" + re.escape(before) + r"\b", after, normalize_spelling(query), count=1)
        fixed = interpret(corrected)
        if fixed["mode"] != "lexical" or fixed["unsupported"]:
            continue
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        # The entire input fragment is already present, in order, in the raw
        # heading. Canonical rewrites (e.g. "для семьи" -> "family") may
        # replace those very tokens. Still verify every structured condition.
        if fixed != intent and not verify(row, intent, recovered_terms=frozenset())[0]:
            continue
        card, _ = verify(row, fixed, recovered_terms=frozenset())
        if card:
            matches.append(((distance, len(fragment_tokens(heading)), len(title), sku), card))
    matches.sort(key=lambda item: item[0])
    return [card for _, card in matches]


# A license word, a quantity or a delivery term alone cannot identify a product.
GENERIC_IDENTITY = frozenset("компания группа системы лицензия лицензии версия электронная "
                             "электронный курс цена стандарт professional standard edition "
                             "software для the for and inc ltd".split())


COUNT_UNIT = re.compile(r"(?:мест\w*|пользовател\w*|устройств\w*|ядер|ядр[ао]|узл\w*|"
                       r"дн\w*|месяц\w*|год\w*|лет|пк|гб|тег\w*|seats?|users?|months?|years?|cores?|gb)")


def numeric_context_matches(phrase, title, numeric_terms):
    """A model number or a value and its unit must occur together in the offer."""
    tokens = fragment_tokens(title)
    adjacent = set(zip(tokens, tokens[1:]))
    for i, word in enumerate(phrase):
        if word not in numeric_terms:
            continue
        left = i > 0 and (phrase[i-1], word) in adjacent
        right = i + 1 < len(phrase) and (word, phrase[i+1]) in adjacent
        # A model year immediately after the named model in its heading is
        # literal catalog evidence (e.g. "RasterDesk 2022"). The following
        # duration word still has to match independently in the same title.
        if (left and re.fullmatch(r"(?:19|20)\d{2}", word) and len(phrase[i-1]) >= 4
                and phrase[i-1].isalpha() and i + 1 < len(phrase)
                and phrase[i+1] in {"год", "года", "году"}
                and (phrase[i-1], word) in set(zip(
                    fragment_tokens(name_head(title)), fragment_tokens(name_head(title))[1:]))):
            continue
        if i + 1 < len(phrase) and COUNT_UNIT.fullmatch(phrase[i+1]):
            if not right:
                return False
        elif not (left or right):
            return False
    return True


MODEL_BUNDLE = re.compile(r"(?<![\w+])[a-z][a-z0-9]{2,}(?:\+[a-z][a-z0-9]{2,})+(?![\w+])", re.I)


def rank_license_packages(cards, intent):
    """For a stated pack size prefer a named product over a larger software bundle."""
    quantity = intent.get("quantity")
    if not quantity or quantity[1] != "лицензия" or len(cards) < 2:
        return cards
    requested = set(intent["terms"])

    def unrequested_component(card):
        heading = HEAD_END.split(card["name"], maxsplit=1)[0].casefold()
        for bundle in MODEL_BUNDLE.findall(heading):
            models = set(bundle.split("+"))
            if models & requested and models - requested:
                return True
        return False

    return sorted(cards, key=unrequested_component)


def detailed_cards(db, query, intent, *, extended=False, parsed=False, infer_astra=True, infer_id=True, subscription=False):
    if intent["mode"] != "lexical" or set(intent["unsupported"]) - {"числовое условие"} or not re.fullmatch(r"[\w .-]+", MODEL_BUNDLE.sub("model", query)):
        return []
    phrase = tuple(intent["terms"]) if parsed else fragment_tokens(query)
    if "с" in phrase and not re.search(r"\bс\b.+\bна\b", query, re.I):
        phrase = tuple(word for word in phrase if word != "с")
    if not 2 <= len(set(phrase)) <= 8 or len(phrase) > 8:
        return []
    ranked = []
    scope_only = True
    max_missing = 2 if len(set(phrase)) >= 3 else 1
    for sku, title in detail_candidates(db, phrase, max_missing):
        repairs = match_offer_words(phrase, title)
        if repairs is None or len(repairs) > max_missing:
            continue
        repaired = tuple(repairs.get(w, w) for w in phrase)
        matched = set(repaired)
        identity = product_identity_tokens(title)
        anchors = {w for w in matched & identity if len(w) >= 3 and
                   not w.isdecimal() and w not in GENERIC_IDENTITY}
        has_model_anchor = bool(anchors)
        if extended and not anchors:
            heading = fragment_tokens(name_head(title))
            # Some product lines are named after the platform ("Navicat for PostgreSQL").
            for first, second in zip(repaired, repaired[1:]):
                if first == "for" and len(second) >= 3 and (first, second) in zip(heading, heading[1:]):
                    anchors.add(second)
                elif (len(first) >= 4 and len(second) >= 4 and first.isalpha() and second.isalpha()
                      and not {first, second}.intersection(GENERIC_IDENTITY)
                      and (first, second) in zip(heading, heading[1:])):
                    anchors.update((first, second))
            # A multipart manufacturer code is also an identity anchor.
            for first, second in zip(phrase, phrase[1:]):
                if first.isdecimal() and second.isdecimal() and len(second) >= 5 and re.search(
                    rf"(?<!\w){first}-{second}(?!\w)", title
                ):
                    anchors.update((first, second))
        if not anchors:
            continue
        if len(repairs) == 2 and anchors.isdisjoint(phrase):
            # Two independently corrected identity words can corroborate
            # one another if a distinct qualifier was typed exactly.
            qualifier = {w for w in set(phrase) & matched if len(w) >= 5 and
                         not w.isdecimal() and w not in GENERIC_IDENTITY}
            if len(anchors) < 2 or not qualifier:
                continue
        fixed = intent
        if repairs:
            corrected = WORDS.sub(lambda m: repairs.get(m[0], m[0]), normalize_spelling(query))
            fixed = interpret(corrected, infer_astra=infer_astra, infer_id=infer_id, subscription=subscription)
        if fixed["mode"] != "lexical" or fixed["unsupported"]:
            continue
        # A bare number must stay attached to its qualifier; otherwise a
        # product version, seat count and support term could be interchanged.
        numeric = {w for w in fixed["terms"] if w.isdecimal()}
        if numeric and not numeric_context_matches(repaired, title, numeric):
            # A shopper can type the model name followed by its catalog code,
            # or move a pack size to the front. Require the literal labeled size
            # or a terminal article number, together with the product identity.
            if not extended or len(numeric) != 1:
                continue
            number = next(iter(numeric))
            pack = (len(anchors) >= 2 and len(numeric) + len(anchors) == len(matched)
                    and re.search(rf"\bна {number} (?:пк|пользователей|устройств)\b", normalize(title)))
            article = len(number) >= 6 and re.search(rf"[,;]\s*{number}\s*$", title)
            if not (pack or article):
                continue
        title_conditions = normalize(title)
        if fixed.get("excluded"):
            title_conditions = re.sub(r"\bбез\s+" + re.escape(fixed["excluded"]) + r"\b", "", title_conditions)
        if extended:
            # A separate negative catalog clause can describe an omitted accessory.
            # Keep it disqualifying if the query asks for any of the excluded words.
            def unrelated_exclusion(match):
                overlap = matched.intersection(fragment_tokens(match[1]))
                return match[0] if overlap else " "
            title_conditions = re.sub(r"(?<=[,;])\s*без\s+([^,;.()]+?)(?=\s+на\s+\d|[,;.()]|$)",
                                      unrelated_exclusion, title_conditions)
        if re.search(r"\b(?:без|не|кроме|вместо|исключая|without|except|excluding)\b", title_conditions):
            continue
        # A source edition listed in an upgrade is not evidence that the
        # customer will receive it. Directed conversions need a separate rule.
        if re.search(r"\b(?:from|вместо|переход с|обновление с|апгрейд с)\b", normalize(title)):
            continue
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        if fixed != intent and not verify(row, intent, recovered_terms=frozenset())[0]:
            continue
        card, _ = verify(row, fixed, recovered_terms=frozenset())
        if card:
            tokens = fragment_tokens(title)
            nearby = set(zip(tokens, tokens[1:]))
            adjacent = sum(pair in nearby for pair in zip(repaired, repaired[1:]))
            rank = (len(repairs), -adjacent, -len(matched & identity), len(identity - matched), len(title), sku)
            ranked.append((rank, repaired, card))
            scope_only = scope_only and not has_model_anchor
    if extended and scope_only and len({card["group_id"] for _, _, card in ranked}) > 4:
        # Platform or use-case words alone cannot justify choosing four of
        # many different families. Leave the full query open for refinement.
        return []
    ranked.sort(key=lambda entry: entry[0])
    strong = [card for rank, _, card in ranked if rank[0] < 2]
    if strong:
        if not intent.get("duration_months") and not intent.get("quantity"):
            return varied_license_terms(strong)
        return rank_license_packages(strong, intent)
    if len({reading for _, reading, _ in ranked}) == 1:
        return [card for _, _, card in ranked]
    return []


def varied_license_terms(cards):
    """Surface available periods when one capacity ladder occupies the first page."""
    if len(cards) <= 4:
        return cards
    first = cards[:4]
    heading = name_head(first[0]["name"])

    def dimensions(card):
        title = normalize(card["name"])
        months = duration_months(title)
        capacity = re.findall(r"\b(\d+)\s+(core[s]?|users?|seats?|ядер|ядра|пользователей)\b", title)
        if len(months) == 1 and len(capacity) == 1:
            return next(iter(months)), capacity[0]
        return None

    points = [dimensions(c) for c in first]
    if (not all(points) or any(name_head(c["name"]) != heading for c in first)
            or len({v[0] for v in points}) != 1 or len({v[1] for v in points}) < 2):
        return cards
    periods = {points[0][0]}
    representatives = [cards[0]]
    for card in cards[4:]:
        point = dimensions(card)
        if (point and point[1] == points[0][1] and point[0] not in periods
                and name_head(card["name"]) == heading and card["role"] == first[0]["role"]):
            representatives.append(card)
            periods.add(point[0])
            if len(representatives) == 4:
                break
    selected = {c["id"] for c in representatives}
    return representatives + [c for c in cards if c["id"] not in selected]


VENDOR_LABEL = re.compile(r"(?:(?:артикул|код) производителя|партномер|part number|p/n)"
                          r"(?:\s*[:№#]\s*|\s+)(.+)", re.I)
ARTICLE_LABEL = re.compile(r"артикул(?:\s*[:№#]\s*|\s+)(.+)", re.I)


def named_astra_cards(db, query, intent):
    # "Astra <product>" may identify another product from the same publisher.
    # Only use this interpretation with a corroborating two-word product name.
    match = re.search(r"\bastra\s+([a-z]{4,})\b", query, re.I)
    if not match or intent["purpose"] or intent["versions"]:
        return []
    word = match[1].casefold()
    if one_edit(word, "linux") or word in {"special", "edition", "support", "license"}:
        return []
    lexical = interpret(query, infer_astra=False)
    cards = detailed_cards(db, query, lexical, parsed=True, infer_astra=False)
    found = []
    for card in cards:
        heading = HEAD_END.split(card["name"], maxsplit=1)[0]
        pair = re.search(r"\bastra\s+([a-z]{4,})\b", heading, re.I)
        if pair and (word == pair[1].casefold() or one_edit(word, pair[1].casefold())) and card["group_id"] != FAMILY_ID:
            found.append(card)
    return found


def by_vendor_code(db, query):
    labelled = VENDOR_LABEL.fullmatch(query)
    generic = None if labelled else ARTICLE_LABEL.fullmatch(query)
    prefix = labelled or generic
    code = (prefix[1] if prefix else query).strip().casefold()
    if not prefix and (len(code) < 4 or not any(c.isdigit() for c in code)):
        return None
    if generic and db.execute("SELECT 1 FROM offers WHERE id=?", (code,)).fetchone():
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vendor_codes'").fetchone():
        return None
    offers = db.execute("SELECT offer_id FROM vendor_codes WHERE code=? ORDER BY offer_id", (code,)).fetchall()
    if not offers and not labelled:
        return None
    intent = interpret("")
    intent.update(mode="vendor_code", target=f"Артикул производителя {code}")
    cards = []
    for sku, in offers:
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        if row:
            card, _ = verify(row, intent)
            if card:
                cards.append(card)
    if not cards and not labelled:
        return None
    return {"interpretation": intent, "status": "ok" if cards else "no_matches",
            "candidate_count": len(cards), "rejected": {}, "results": cards[:4]}


COUNT_LABELS = {"узел": "Узлов", "лицензия": "Лицензий", "пользователь": "Пользователей", "сотрудник": "Сотрудников",
                "устройство": "Устройств", "рабочее место": "Рабочих мест", "пк": "ПК", "seat": "Мест"}


def offer_question(cards, intent):
    """Partition verified offers only when every card has a comparable answer."""
    if len(cards) <= 4 or len(cards) > 1000 or intent["mode"] != "lexical":
        return None
    axes = []
    if not intent.get("quantity"):
        counts = [exact_count(normalize(c["name"])) for c in cards]
        if all(counts):
            values = [count_value(match) for match in counts]
            units = {unit for _, unit in values}
            if len(units) == 1:
                unit = units.pop()
                axes.append((COUNT_LABELS[unit], [int(n) for n, _ in values]))
    if not intent.get("role") and all(c.get("role") for c in cards):
        axes.append(("Тип лицензии", [c["role"] for c in cards]))
    headings = [HEAD_END.split(c["name"], maxsplit=1)[0].strip() for c in cards]
    if all(3 <= len(h) <= 90 for h in headings) and 2 <= len(set(headings)) <= 10:
        axes.append(("Название продукта", headings))
    options = []
    for label, answers in axes:
        groups = {}
        for answer, card in zip(answers, cards):
            groups.setdefault(answer, []).append(card)
        if 2 <= len(groups) <= 16:
            # Prefer the question with the smallest worst remaining group.
            options.append((max(map(len, groups.values())), label, groups))
    if not options:
        return None
    _, label, groups = min(options, key=lambda option: option[0])
    return {"label": label, "groups": [
        {"value": str(answer), "total": len(group), "cards": [
            {"id": c["id"], "name": c["name"]} for c in group]}
        for answer, group in sorted(groups.items())]}


def update_cards(result, ranked):
    by_url = {}
    for card in ranked:
        by_url.setdefault(card["url"], card)
    ranked = list(by_url.values())
    result.pop("offer_question", None)
    if len(ranked) > 4 and (question := offer_question(ranked, result["interpretation"])):
        result["offer_question"] = question
    result["results"] = ranked[:4]
    result["candidate_count"] = max(result["candidate_count"], len(by_url))
    result["status"] = "ok" if len(by_url) >= 4 else "partial"
    if result.get("suggestions"):
        visible = {card["id"] for card in result["results"]}
        result["suggestions"] = [card for card in result["suggestions"] if card["id"] not in visible]


REQUEST_PREFIX = re.compile(
    r"^(?:пожалуйста[, ]+)?(?:покажи(?:те)?|найди(?:те)?|подбери(?:те)?|купить|ищу|"
    r"(?:мне )?нуж(?:ен|на|но|ны))\s+(?:мне\s+)?(?:пожалуйста[, ]+)?", re.I
)
OFFER_REQUEST_PREFIX = re.compile(
    r"^(?:пожалуйста[, ]+)?(?:покаж(?:и|ите)|найд(?:и|ите)|подбер(?:и|ите)|ищу)\s+"
    r"(?:мне\s+)?(?:(?:предложение|товар|позицию|карточку)\s+)?(?:по\s+)?"
    r"(?=(?:артикул(?:у|а)?|sku|id)\b\s*[:№#]?\s*\d+\b)", re.I,
)


def normalize_offer_request(query):
    return OFFER_REQUEST_PREFIX.sub("", query.strip())


def literal_title(db, query):
    """Resolve the full stored label before interpreting it as buying instructions."""
    label = normalize(REQUEST_PREFIX.sub("", query.strip()).strip())
    parts = title_parts(label)
    if not 2 <= len(parts) <= 64 or not any(word.isalpha() for word in parts):
        return None
    cards = []
    for sku, _, title, url in title_candidates(db, parts):
        if normalize(title or "").strip() != label or not store_url(url):
            continue
        row = db.execute(OFFER + " WHERE id=?", (sku,)).fetchone()
        card, _ = verify(row, interpret("", sku))
        if card:
            cards.append(card)
    if not cards:
        return None
    intent = {**interpret(""), "mode": "catalog_title", "target": label}
    result = {"interpretation": intent, "candidate_count": 0}
    update_cards(result, cards)
    result["choose_offer"] = len(cards) > 1
    return result


def search_text(db, query):
    query = REQUEST_PREFIX.sub("", query.strip()).strip()
    # A complete offer title may contain a version, seat count and license
    # language. Resolve a unique literal match before parsing those fields.
    if re.search(r"[,(:;]", query) and len(query.split()) >= 4:
        parts = title_parts(query)
        if len(parts) <= 64:
            exact = [sku for sku, _, title, url in title_candidates(db, parts)
                     if normalize(title).strip() == normalize(query) and store_url(url)]
            if len(exact) == 1:
                return search_intent(db, interpret("", exact[0]))
    known_id = None
    if query.isdecimal() and db.execute("SELECT id FROM offers WHERE id = ?", (query,)).fetchone():
        known_id = query
    if not known_id:
        coded = by_vendor_code(db, query)
        if coded is not None:
            return coded
    task_result = by_task(db, query) if not known_id else None
    if task_result:
        return task_result
    intent = interpret(query, known_id)
    result = search_intent(db, intent)
    shown = result["results"]
    phrase = fragment_tokens(query)
    if 3 <= len(phrase) <= 6 and (len(shown) < 4 or any(
        not fragment_match(phrase, HEAD_END.split(c["name"], maxsplit=1)[0]) for c in shown
    )):
        extra = fragment_cards(db, query, intent)
        if extra:
            # Prefer ordered phrase matches, preserving prior display order for ties.
            matching = {card["id"] for card in extra}
            ordered = [c for c in shown if c["id"] in matching] + extra + shown
            update_cards(result, ordered)
    if len(result["results"]) < 4:
        extra = detailed_cards(db, query, intent)
        if not extra and (intent["role"] or intent.get("quantity") or intent.get("requested_editions") or intent.get("duration_months")) and intent["mode"] == "lexical":
            # Match the product name separately. verify() still checks the
            # requested supply conditions on every candidate.
            extra = detailed_cards(db, query, intent, parsed=True)
        if extra:
            ambiguous = not result["results"] and len({card["url"] for card in extra}) > 1
            update_cards(result, result["results"] + extra)
            if ambiguous:
                result["choose_offer"] = True
    shown = result["results"]
    if (len(shown) == 4 and len(set(phrase)) >= 3 and intent["mode"] == "lexical"
            and len({(c["name"], c["role"]) for c in shown}) == 1):
        # Preserve equivalent SKUs unless another product better matches
        # the query in the first words of its displayed model name.
        original = set(fragment_tokens(name_head(shown[0]["name"]))[:4])
        representative = None
        visible = shown[0]
        repairs = match_offer_words(phrase, visible["name"])
        for alternative in detailed_cards(db, query, intent):
            prefix = set(fragment_tokens(name_head(alternative["name"]))[:4])
            if len(prefix.intersection(phrase)) > len(original.intersection(phrase)):
                update_cards(result, shown[:3] + [alternative] + shown[3:])
                result["choose_offer"] = True
                break
            # Four identically titled supplies hide other product families. If
            # both support the same spelling and model words, reserve one slot.
            if (representative is None and repairs and alternative["group_id"] and visible["group_id"]
                    and alternative["group_id"] != visible["group_id"]
                    and alternative["role"] == visible["role"]
                    and prefix.intersection(phrase) == original.intersection(phrase)
                    and match_offer_words(phrase, alternative["name"]) == repairs):
                representative = alternative
        else:
            if representative:
                update_cards(result, shown[:3] + [representative] + shown[3:])
                result["choose_offer"] = True
    if not result["results"] and intent["group_id"] == FAMILY_ID:
        named = named_astra_cards(db, query, intent)
        if named:
            result["interpretation"] = interpret(query, infer_astra=False)
            update_cards(result, named)
    alternatives = result.get("suggestions", [])
    if (not result["results"] and alternatives and intent["mode"] == "lexical"
            and not intent["unsupported"] and len(intent["terms"]) >= 2
            and all("role" in card for card in alternatives)
            and len({name_head(card["name"]) for card in alternatives}) == 1):
        # recover_cards has already verified these SKU. They agree on the
        # restored name; it is the offer/edition, not the spelling, that varies.
        update_cards(result, alternatives)
        result["choose_offer"] = len(alternatives) > 1
    if query == "365" and not known_id and not result["results"]:
        # Short product-line name in the brief. The buyer has not selected
        # a subscription type. Offer the editions actually in this snapshot.
        editions = {}
        reading = interpret("Microsoft 365")
        for row in db.execute(OFFER + " WHERE available=1 AND name LIKE 'Microsoft 365 %' ORDER BY id"):
            title = normalize(row[2])
            label = ("семейная" if "для семьи" in title or " family" in title else
                     "персональная" if "персональн" in title or " personal" in title else None)
            if label and label not in editions:
                card, _ = verify(row, reading)
                if card:
                    editions[label] = card
        if editions:
            result["interpretation"] = reading
            update_cards(result, [editions[k] for k in ("семейная", "персональная") if k in editions])
            result["choose_offer"] = len(editions) > 1
    if query.isdecimal() or result.get("suggestions") or intent.get("bundled_support"):
        return result
    shown = result["results"]
    if shown and (len(shown) < 4 or len({name_head(c["name"]) for c in shown}) != 1):
        return result
    # Offer a catalog navigation hint only when the entire typed product name
    # is corroborated. These links never trigger automatic cross-selling.
    if re.search(r"\b(?:sku|артикул)\b|^\s*(?:id\b|[№#])", query, re.I):
        return result
    if re.search(r"\b(?:без|кроме|вместо)\b|[<>≤≥]", query, re.I):
        return result
    parts = title_parts(query)
    if not parts or len(parts) > 64 or (len(parts) == 1 and len(parts[0]) < 6):
        return result
    hints = []
    common_heading = None
    one_heading = True
    visible_ids = {c["id"] for c in shown}
    for sku, family, title, url in title_candidates(db, parts):
        if sku in visible_ids or not store_url(url):
            continue
        if not (same_catalog_title(parts, title_parts(title)) or
                same_catalog_title(parts, title_parts(HEAD_END.split(title, maxsplit=1)[0]))):
            continue
        heading = name_head(title).strip()
        if common_heading is None:
            common_heading = heading
        one_heading = one_heading and common_heading == heading
        hints.append({"id": sku, "group_id": family, "name": title, "url": url})
        if len(hints) > 60:
            return result
    if hints and one_heading and not shown and not intent["unsupported"] and not intent["offer_id"]:
        # Several offers can share a heading (editions, delivery options,
        # periods). Verify each row against both readings before displaying it.
        verified = []
        for hint in hints:
            row = db.execute(OFFER + " WHERE id=?", (hint["id"],)).fetchone()
            heading = HEAD_END.split(row[2], maxsplit=1)[0]
            restored = row[2] if same_catalog_title(parts, title_parts(row[2])) else heading
            fixed = interpret(restored)
            if fixed["unsupported"] or fixed["offer_id"]:
                continue
            original_card, _ = verify(row, intent, recovered_terms=frozenset())
            corrected_card, _ = verify(row, fixed, recovered_terms=frozenset())
            if original_card and corrected_card:
                verified.append(corrected_card)
        if verified:
            shown = verified[:4]
            result.update(results=shown, status="ok" if len(shown)==4 else "partial",
                          candidate_count=len(verified))
            if len(verified) > 1:
                result["choose_offer"] = True
            visible = {card["id"] for card in shown}
            hints = [hint for hint in hints if hint["id"] not in visible]
    if len(hints) + len(shown) > MAX_NAME_ALTERNATIVES:
        if one_heading:
            result["variant_picker"] = hints
    elif hints:
        result["suggestions"] = hints
        result["catalog_title_hint"] = True
    return result


def recover_cards(db, intent):
    terms = frozenset(intent["terms"])
    if not terms or intent["mode"] != "lexical" or intent["unsupported"]:
        return [], []
    matches = sorted(recover_names(db, terms, matching_roles(intent["role"])),
                     key=lambda match: (match[2], int(match[0])))
    best_score = None
    families = {}
    for offer_id, family, score, corrected in matches:
        if best_score is not None and score > best_score:
            break
        row = db.execute(OFFER + " WHERE id = ?", (offer_id,)).fetchone()
        card, _ = verify(row, intent, recovered_terms=corrected)
        if card is None:
            continue
        best_score = score
        families.setdefault(family, {}).setdefault(card["url"], card)
        if len(families) > MAX_NAME_ALTERNATIVES:
            return [], []

    if len(families) > 1:
        return [], [next(iter(cards.values())) for cards in families.values()]
    return list(next(iter(families.values()), {}).values()), []



def more_name_matches(cards, terms):
    """Offer more families when the already verified cards share one short name."""
    by_family = {}
    headings = {name_head(card["name"]) for card in cards[:4]}
    if len(headings) != 1 or len(terms) < 2:
        return []
    visible = {card["group_id"] for card in cards[:4]}
    for card in cards[4:]:
        family = card["group_id"]
        if family and family not in visible and name_head(card["name"]) in headings:
            by_family.setdefault(family, card)
        if len(visible) + len(by_family) > MAX_NAME_ALTERNATIVES:
            return []
    return list(by_family.values())


def search_intent(db, intent):
    intent = intent.copy()
    cards = []
    seen_urls = set()
    rejected = {}
    spelling_match = False
    for row, correction in (() if intent["unsupported"] else offers_for(db, intent)):
        card, reason = verify(row, intent, correction)
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
        elif card["url"] not in seen_urls:
            seen_urls.add(card["url"])
            cards.append(card)
            spelling_match = spelling_match or correction is not None

    suggestions = []
    if not cards:
        cards, suggestions = recover_cards(db, intent)
    elif spelling_match and len(cards) > 4 and intent["mode"] == "lexical":
        suggestions = more_name_matches(cards, intent["terms"])

    if intent["offer_id"] and cards and not intent["target"]:
        intent["target"] = cards[0]["name"]
        intent["group_id"] = cards[0]["group_id"]
    cards = rank_license_packages(cards, intent)
    question = offer_question(cards, intent) if len(cards) > 4 else None
    result_count = len(cards)
    shown = 1 if intent["offer_id"] else 4
    if result_count:
        status = "partial" if result_count < shown else "ok"
    elif rejected or any(intent.get(key) for key in ("group_id", "role", "purpose", "versions", "unsupported", "duration_months", "quantity")):
        status = "unconfirmed"
    else:
        status = "no_matches"

    return {
        "interpretation": intent,
        "status": status,
        **({"offer_question": question} if question else {}),
        "candidate_count": result_count,
        "rejected": rejected,
        "results": cards[:shown],
        **({"suggestions": suggestions} if suggestions else {}),
    }
