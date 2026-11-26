"""Offer one role clarification and one documented add-on over Search B."""

import re
from uuid import uuid4

from search_b import (
    FULL, OFFER, ROLES, SUPPORT, WORKSTATION, normalize, search as search_b, search_intent, verify,
)


ROLE_OPTIONS = {"full": FULL, "support": SUPPORT}
BASE_ID = "458203"
ADDON_ID = "470907"
SOURCE = "https://kb.rutoken.ru/pages/viewpage.action?pageId=86049306"


def shown_ids(result):
    return [card["id"] for card in result["results"]]


def role_results(db, result):
    intent = result["interpretation"]
    return {
        option: search_intent(db, {**intent, "role": role})
        for option, role in ROLE_OPTIONS.items()
    }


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


def recommendation(db, result):
    if BASE_ID not in shown_ids(result):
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
    if ADDON_ID in shown_ids(result):
        return {"status": "already_shown"}

    return {
        "status": "shown",
        "base_id": BASE_ID,
        "card": addon,
        "reason": "USB-токен позволяет создавать неизвлекаемые ключи электронной подписи с КриптоПро CSP 5.0 R3.",
        "condition": "Для рабочего места Windows с USB, если нужен аппаратный ключ. Используйте поддерживаемую сборку 5.0 R3, режим ФКН с защитой канала и отдельную лицензию КриптоПро CSP.",
        "source": SOURCE,
    }


def search(db, query):
    result = search_b(db, query)
    result["clarification"] = clarification(db, query, result)
    result["recommendation"] = recommendation(db, result)
    return result
