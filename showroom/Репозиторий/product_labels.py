"""Use current display labels when rendering stored and fresh search results."""


def product_label(card):
    return card.get("catalog_label") or card.get("display_name") or card["name"]


def apply_catalog_labels(db, result):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='product_labels' AND type='table'").fetchone():
        return
    cards = [card for section in ("results", "suggestions", "variant_picker") for card in result.get(section, [])]
    for group in (result.get("offer_question") or {}).get("groups", []):
        cards.extend(group["cards"])
    related = result.get("recommendation") or {}
    for card in related.get("choices", []):
        cards.append(card)
        cards.extend(card.get("other_models", []))
    if related.get("card"):
        cards.append(related["card"])
    ids = {card["id"] for card in cards}
    if not ids:
        return
    placeholders = ",".join("?" for _ in ids)
    labels = {
        sku: (label, facts) for sku, label, facts in db.execute(
            f"SELECT sku, label, facts FROM product_labels WHERE sku IN ({placeholders})", tuple(ids)
        )
    }
    for card in cards:
        entry = labels.get(card["id"])
        if entry:
            card["catalog_label"], facts = entry
            if card.get("facts") and facts:
                card["facts"] = facts


def separate_offer(cards):
    """Classify a secondary offer only when its matching base is also visible."""
    ids = {card["id"] for card in cards}
    if {"402266", "404144"} <= ids:
        return "404144", "Расширение Custom Namespace для тарифа AnyDesk Standard"
    if {"195981", "195982"} <= ids:
        return "195982", "Альтернатива Family для одного пользователя — Microsoft 365 Personal"
    return None, ""
