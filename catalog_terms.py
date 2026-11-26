"""Conservative title matching for the local catalog."""

from functools import lru_cache
import heapq
import re


WORDS = re.compile(r"[^\W_]+")
IDENTITY_END = re.compile(
    r"[,:(;]|\b(?:для|на|под|совместим\w*|из состава|for|compatible with)\b"
)
MAX_CANDIDATES = 128
MAX_TERMS = 16
CYRILLIC = re.compile("[а-я]")
LATIN = re.compile("[a-z]")
TO_CYRILLIC = str.maketrans("aceopxykmhtb", "асеорхукмнтв")
TO_LATIN = {value: key for key, value in TO_CYRILLIC.items()}

# Equivalences for catalog terminology and common product-name spellings.
PHRASES = (
    (re.compile(r"\b(?:для дома и бизнеса|home and business|home business)\b"), "homebusiness"),
    (re.compile(r"\b(?:для семьи|семейн\w*|family edition)\b"), "family"),
    (re.compile(r"\b(?:крипто[\s-]*про|crypto[\s-]*pro)\b"), "cryptopro"),
    (re.compile(r"\b(?:макс|max)[\s-]*(?:патрол|patrol)\b"), "maxpatrol"),
)
EQUIVALENTS = {
    "майкрософт": "microsoft",
    "офис": "office",
    "касперский": "kaspersky",
    "смол": "small",
    "смолл": "small",
    "секьюрити": "security",
    "энидеск": "anydesk",
    "анидеск": "anydesk",
    "цсп": "csp",
    "мтс": "mts",
    "линк": "link",
    "cyber": "кибер",
    "бекап": "бэкап",
    "backup": "бэкап",
}


def normalize(text):
    return text.casefold().replace("ё", "е")


def fix_mixed_word(match):
    word = match.group()
    latin = len(LATIN.findall(word))
    cyrillic = len(CYRILLIC.findall(word))
    if latin and cyrillic:
        return word.translate(TO_CYRILLIC if cyrillic > latin else TO_LATIN)
    return word


def normalize_spelling(text):
    return WORDS.sub(fix_mixed_word, normalize(text))


def normalize_phrases(text):
    text = normalize_spelling(text)
    for pattern, replacement in PHRASES:
        text = pattern.sub(replacement, text)
    return text


def words(text):
    return frozenset(EQUIVALENTS.get(word, word) for word in WORDS.findall(text))


def identity_title(name):
    title = normalize_phrases(name)
    return IDENTITY_END.split(title, maxsplit=1)[0]


@lru_cache(maxsize=65536)
def title_identity(name):
    return words(identity_title(name))


@lru_cache(maxsize=32768)
def one_edit(left, right):
    """Recognize one insertion, deletion, substitution or adjacent swap."""
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) > len(right):
        left, right = right, left
    index = 0
    while index < len(left) and left[index] == right[index]:
        index += 1
    if len(left) != len(right):
        return left[index:] == right[index + 1:]
    return index < len(left) and (
        left[index + 1:] == right[index + 1:]
        or left[index:index + 2] == right[index:index + 2][::-1]
        and left[index + 2:] == right[index + 2:]
    )


def may_correct(word):
    return len(word) >= 5 and word.isalpha()


def candidate_tier(identity, terms):
    missing = terms - identity
    if not missing:
        return "", ""
    if len(missing) != 1:
        return None
    term = next(iter(missing))
    if not may_correct(term):
        return None
    replacements = [
        word for word in identity - terms
        if word.isalpha() and one_edit(term, word)
    ]
    if len(replacements) == 1:
        return term, replacements[0]
    return None


def candidate_rows(db, terms, id_query, roles):
    """Fetch bounded title matches. Use an unambiguous correction as a fallback."""
    if not terms:
        return
    exact = []
    vendor_matches = []
    corrected = []
    correction = None
    ambiguous = False
    short_brand = len(terms) == 1 and all(term.isalpha() and len(term) <= 3 for term in terms)
    query = "SELECT id, name, vendor FROM offers WHERE available = 1 AND name IS NOT NULL"
    if roles:
        # Keep unrelated renewals and support from filling the candidate window
        # before the individually verified offers are reached.
        placeholders = ", ".join("?" for _ in roles)
        query += f"""
            AND EXISTS (
                SELECT 1 FROM json_each(offers.params)
                WHERE json_extract(value, '$[0]') = 'Тип лицензии'
                  AND json_extract(value, '$[1]') IN ({placeholders})
            )
        """
    for offer_id, name, vendor in db.execute(query, tuple(sorted(roles))):
        identity = title_identity(name)
        tier = ("", "") if terms <= identity else (
            candidate_tier(identity, terms) if not exact and not ambiguous else None
        )
        if tier is None:
            continue
        rank = (len(identity - terms), len(name), offer_id)
        if not tier[0]:
            keep_best(exact, rank)
            if short_brand and terms <= words(normalize_phrases(vendor or "")):
                keep_best(vendor_matches, rank)
        elif not exact and not ambiguous:
            if correction is None or correction == tier:
                correction = tier
                keep_best(corrected, rank)
            else:
                ambiguous = True
                corrected.clear()
    matches = vendor_matches or exact or corrected
    if not matches:
        return
    ordered_ids = [offer_id for _, _, _, offer_id in sorted(matches, reverse=True)]
    placeholders = ", ".join("?" for _ in ordered_ids)
    rows = {row[0]: row for row in db.execute(id_query + f" WHERE id IN ({placeholders})", ordered_ids)}
    for offer_id in ordered_ids:
        if offer_id in rows:
            yield rows[offer_id], correction if not exact else None


def keep_best(matches, rank):
    # The window is small. Maintaining a heap of the best ranks avoids
    # growing memory with the number of offers for a broad query.
    offer_id = rank[2]
    entry = (-rank[0], -rank[1], -int(offer_id), offer_id)
    if len(matches) < MAX_CANDIDATES:
        heapq.heappush(matches, entry)
    else:
        heapq.heappushpop(matches, entry)
