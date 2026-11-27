"""Clarify roles or upgrade versions and recommend documented add-ons."""

import json
import re
import upgrade_search
from uuid import uuid4

from workflow_addons import deployment_addons
from catalog_addons import choices
from signature_addons import signature_addons, signature_workstation

from nested_addons import enabled, nested_cards
from search_b import (
    FULL, OFFER, ROLES, SUPPORT, WORKSTATION, normalize, directed_upgrade, search as search_b, search_intent, verify,
)


ROLE_OPTIONS = {"full": FULL, "support": SUPPORT}
BASE_ID = "458203"
ADDON_ID = "470907"
SOURCE = "https://kb.rutoken.ru/pages/viewpage.action?pageId=86049306"
ADDON_DECLINE = re.compile(
    r"\b(?:без дополнени\w*|дополнени\w* не нужн\w*|ничего дополнительно(?: не нужн\w*)?)\b", re.I,
)
MAIN_ONLY = re.compile(r"\bтолько основн\w* (?:товар\w*|лицензи\w*|поставк\w*)\b", re.I)


def product_query(query):
    """Keep instructions about add-ons separate from the product request."""
    requested, removed = ADDON_DECLINE.subn("", query)
    return requested.strip(" ,.;:") if removed else query


def shown_ids(result):
    return [card["id"] for card in result["results"]]


def role_results(db, result):
    intent = result["interpretation"]
    return {
        option: search_intent(db, {**intent, "role": role})
        for option, role in ROLE_OPTIONS.items()
    }


def upgrade_question(db, query):
    words = upgrade_search.tokens(query)
    if not 2 <= len(words) <= 8:
        return None
    actions = {"обновление", "обновить", "перейти", "переход", "upgrade", "update", "апгрейд"}
    action_words = {w for w in words if w in actions or (
        len(w) >= 6 and any(w[:2] == a[:2] and upgrade_search.one_edit(w, a) for a in actions))}
    if not action_words or upgrade_search.request(query) is not None:
        return None
    model = tuple(w for w in words if w not in action_words and w != "перекрестное")
    if not model or not any(w.isalpha() and len(w) >= 3 for w in model):
        return None
    cross = "перекрестное" in words
    for row in upgrade_search.matching_rows(db, ((), model, ()), OFFER, clarify=True):
        if not cross or ["Тип лицензии", "Перекрестное обновление"] in json.loads(row[4]):
            package = upgrade_search.altova_package(db, row)
            return {"kind": "upgrade", "model": model, "cross_grade": cross, "token": uuid4().hex,
                    "source_year_product": bool(package and re.search(r"/altova/g\d{2}z-", row[3], re.I)),
                    "package_options": bool(package)}
    return None


def answer_upgrade(db, question, source, destination, license_model="", seats=""):
    # The two controls supply the endpoints separately. Keep the original model
    # even when the shopper names a different destination product.
    for value in (source, destination):
        if not re.fullmatch(r"[\w .-]{1,80}", value) or re.search(r"\d\s*-\s*\d", value):
            return None
    license_model = license_model or question.get("license_model", "")
    seats = seats or question.get("seats", "")
    if license_model or seats:
        if not question.get("package_options"):
            return None
        if license_model and license_model not in upgrade_search.LICENSE_MODELS:
            return None
        if seats and not re.fullmatch(r"[1-9][0-9]{0,2}", seats):
            return None
    fields = [tuple(upgrade_search.version_token(w) for w in upgrade_search.tokens(v)
                    if w not in upgrade_search.LABELS) for v in (source, destination)]
    year_product = (question.get("source_year_product") and re.fullmatch(r"20\d{2}", source.strip())
                    and " ".join(fields[1]) in upgrade_search.ALTOVA_PRODUCTS.values())
    if not year_product and not all(any(upgrade_search.VERSION.fullmatch(w) or w in upgrade_search.EDITIONS for w in side)
               for side in fields):
        return None
    model = question["model"]
    label = f"{' '.join(model)} с {source} на {destination}"
    spec = (tuple(model), *fields)
    rows = upgrade_search.matching_rows(db, spec, OFFER, clarify=True)
    selected = directed_upgrade(db, label, spec, product_rows=rows, cross_grade=question["cross_grade"],
                                license_model=license_model, seats=seats)
    selected.pop("offer_question", None)
    selected["clarification"] = None
    selected["recommendation"] = recommendation(db, selected)
    return selected


def clarification(db, query, result):
    intent = result["interpretation"]
    if (
        intent["mode"] != "verified_family" or intent["purpose"] != [WORKSTATION]
        or intent["terms"] or intent["unsupported"] or not result["results"]
        or any(pattern.search(normalize(query)) for _, pattern in ROLES)
    ):
        return None

    branches = {option: shown_ids(branch) for option, branch in role_results(db, result).items()}
    if not all(branches.values()) or branches["full"] != shown_ids(result):
        return None
    if set(branches["full"]) & set(branches["support"]):
        return None
    return {"token": uuid4().hex, "branches": branches}


def card_group(card):
    if card.get("kind") == "g3410_ink":
        return "g3410_ink"
    return card.get("variant_group") or card["id"]


def recommendation(db, result, query="", excluded=()):
    if ADDON_DECLINE.search(query) or MAIN_ONLY.search(query):
        return {"status": "declined"}
    related = _recommendation(db, result, query, excluded)
    blocked = []
    if re.search(r"без (?:ру)?токен|(?:ру)?токен.{0,14}(?:уже есть|не нужен)|уже (?:есть|купил\w*) (?:ру)?токен", query, re.I):
        blocked.append(r"рутокен")
    if re.search(r"\b(?:linux|линукс\w*|macos|android|ios)\b|без windows", query, re.I):
        blocked.append(r"рутокен|криптопро tsp client")
    if re.search(r"без облак|обла\w*.{0,45}(?:запрещ|нельзя|не разреш|не допуска|не согласован)", query, re.I):
        blocked.append(r"облачн")
    if blocked and related.get("status") in {"options", "shown"}:
        pattern = re.compile("|".join(blocked), re.I)
        if related["status"] == "options":
            related["choices"] = [c for c in related["choices"] if not pattern.search(c["name"])]
            if not related["choices"]:
                return {"status": "declined"}
        elif pattern.search(related["card"]["name"]):
            return {"status": "declined"}
    if related.get("status") == "options" and enabled(db):
        related["browse_nested"] = True
    return related


def _recommendation(db, result, query="", excluded=()):
    if len(result["results"]) != 1 or any(result.get(field) for field in (
        "choose_offer", "suggestions", "variant_picker", "offer_question",
    )):
        return {"status": "base_not_confirmed"}
    base = result["results"][0]
    depth = len(excluded)
    excluded = set(excluded) | set(shown_ids(result))
    has_matrix = enabled(db)
    if depth == 0:
        targeted = deployment_addons(db, base, query, excluded)
        if targeted:
            return {"status": "options", "base_id": base["id"], "choices": targeted}
    if has_matrix:
        record = db.execute("SELECT expanded FROM nested_products WHERE sku=?", (base["id"],)).fetchone()
        if record and (depth >= 2 or record[0]) and (base["id"] != BASE_ID or ADDON_ID in excluded):
            if base["id"] in {"146454", "339685"}:
                specific = choices(db, base, excluded)
                if len({card_group(c) for c in specific or []}) >= 4:
                    return {"status": "options", "base_id": base["id"], "choices": specific}
            cards = nested_cards(db, base["id"], excluded)
            if cards:
                return {"status": "options", "base_id": base["id"], "choices": cards}
    if BASE_ID not in shown_ids(result):
        if result["results"]:
            base = result["results"][0]
            title = signature_workstation(base)
            if title:
                cards = signature_addons(db, base, query, excluded)
                if cards:
                    return {"status": "options", "base_id": base["id"], "base_name": title, "choices": cards}
            cards = choices(db, base, excluded)
            if has_matrix and len({card_group(c) for c in cards or []}) < 4:
                alternatives = nested_cards(db, base["id"], excluded)
                if len(alternatives) >= 4:
                    cards = alternatives
            if cards:
                return {"status": "options", "base_id": base["id"], "choices": cards}
        return {"status": "base_not_confirmed"}

    base = next(card for card in result["results"] if card["id"] == BASE_ID)
    if (
        base["group_id"] != "22268" or base["role"] != "Дистрибутив"
        or not re.search(r"КриптоПро CSP версии 5\.0 R3 \(Исполнения - Base\), на DVD", base["name"])
    ):
        return {"status": "base_identity_unconfirmed"}

    row = db.execute(OFFER + " WHERE id = ?", (ADDON_ID,)).fetchone()
    if row is None:
        return {"status": "addon_missing"}
    addon, reason = verify(row, {
        "group_id": "413744", "role": "Full", "purpose": [], "versions": ["3.0"], "terms": [],
    })
    if reason or not re.fullmatch(
        r"Актив Рутокен ЭЦП 3\.0 3120, версия 3120, сертификат ФСБ, индивидуальная упаковка", addon["name"],
    ):
        return {"status": "addon_unconfirmed"}
    if ADDON_ID in excluded:
        return {"status": "already_shown"}

    if has_matrix:
        extras = nested_cards(db, BASE_ID, excluded | {ADDON_ID})
        token = dict(addon, task="Хранить ключ электронной подписи на токене",
                     reason="Рутокен ЭЦП 3.0 3120 поддерживает неизвлекаемый ключ. Для рабочего места Windows проверьте сборку CSP 5.0 R3, режим ФКН с защитой канала и наличие отдельной лицензии CSP.",
                     source=SOURCE)
        return {"status": "options", "base_id": BASE_ID, "choices": [token, *extras[:3]]}

    return {
        "status": "shown",
        "base_id": BASE_ID,
        "card": addon,
        "reason": "USB-токен позволяет создавать неизвлекаемые ключи электронной подписи с КриптоПро CSP 5.0 R3.",
        "condition": "Для рабочего места Windows с USB, если нужен аппаратный ключ. Используйте поддерживаемую сборку 5.0 R3, режим ФКН с защитой канала и отдельную лицензию КриптоПро CSP.",
        "source": SOURCE,
    }


def search(db, query, *, recommendation_query=None, exclude_addon_ids=()):
    requested = product_query(query)
    result = search_b(db, requested)
    result["clarification"] = (clarification(db, requested, result)
                               or upgrade_question(db, result.get("upgrade_product_query", requested)))
    if result.get("upgrade_product_query") and result.get("clarification"):
        for key in ("license_model", "seats"):
            result["clarification"][key] = result["interpretation"].get(key, "")
    result["recommendation"] = ({"status": "base_not_confirmed"} if (result["clarification"] or {}).get("kind") == "upgrade"
                                else recommendation(db, result, recommendation_query or query, exclude_addon_ids))
    return result
