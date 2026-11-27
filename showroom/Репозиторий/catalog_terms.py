"""Conservative title matching for the local catalog."""

from collections import Counter
from functools import lru_cache
import heapq
from itertools import chain
import re


WORDS = re.compile(r"[^\W_]+")
IDENTITY_END = re.compile(
    r"[,:(;]|\b(?:для|на|под|совместим\w*|из состава|for|compatible with)\b"
)
HEAD_END = re.compile(r"[,:(;]")
RUSSIAN_WORD = re.compile(r"[а-я]+")
CASE_ENDINGS = (
    "иями", "ями", "ами", "иях", "ием", "ию", "ия", "ии", "ий",
    "ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ую", "юю",
    "ый", "ой", "ей", "ом", "ем", "ам", "ям", "ах", "ях",
    "ов", "ев", "ым", "им", "а", "я", "у", "ю", "ы", "и", "е", "о", "ь",
)
MAX_CANDIDATES = 128
MAX_TERMS = 16
CYRILLIC = re.compile("[а-я]")
LATIN = re.compile("[a-z]")
TO_CYRILLIC = str.maketrans("aceopxykmhtb", "асеорхукмнтв")
TO_LATIN = {value: key for key, value in TO_CYRILLIC.items()}

# Equivalences for catalog terminology and common product-name spellings.
PHRASES = (
    (re.compile(r"\bред\s+ос\b"), "редос"),
    (re.compile(r"\b(?:ms|мс)\s+(?:office|офис)\b"), "microsoft office"),
    (re.compile(r"\b(?:для дома и бизнес+а|home\s*(?:and|&)\s*business|home business|хоум энд бизнес)\b"), "homebusiness"),
    (re.compile(r"\b(?:для семьи|семейн\w*(?:\s+редакция)?|family edition|фэмили)\b"), "family"),
    (re.compile(r"\b(?:microsoft|майкрософт)\s+365\s+персональн\w*\b"), "microsoft 365 personal"),
    (re.compile(r"\b(?:крипт[оа][\s-]*про|crypto[\s-]*pro)\b"), "cryptopro"),
    (re.compile(r"\bcryptopro\s+цср\b"), "cryptopro csp"),
    (re.compile(r"\b(?:макс|max)[\s-]*(?:патрол|патроул|patroll?)\b"), "maxpatrol"),
    (re.compile(r"\bmaxpatrol[\s-]+(?:epp|епп)\b"), "maxpatrol endpoint protection platform"),
    (re.compile(r"\b(?:any[ -]+desk|[эа]ни[ -]*д[еэ]ск)\b"), "anydesk"),
    (re.compile(r"\b(?:кибер[ -]*б[эе]кап|cyber[ -]*backup)\b"), "кибер бэкап"),
    (re.compile(r"\bсканер[ -]+в\s?эс\b"), "сканер вс"),
    (re.compile(r"\b(?:мтс|mts)[ -]+(?:линк|link)\s+(?:видеовстречи|для видеоконференций)\b"), "mts link"),
)
EQUIVALENTS = {
    "майкрософт": "microsoft",
    "офис": "office",
    "оффис": "office",
    "касперский": "kaspersky",
    "смол": "small",
    "смолл": "small",
    "секьюрити": "security",
    "энидеск": "anydesk",
    "анидеск": "anydesk",
    "криптопро": "cryptopro",
    "макспатрол": "maxpatrol",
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


def catalog_names(db, roles, terms=(), required=0):
    query = "SELECT id, name, vendor, group_id FROM offers WHERE available = 1 AND name IS NOT NULL"
    parameters = []
    if required:
        markers = ",".join("?" for _ in terms)
        query += f""" AND id IN (
            SELECT offer_id FROM identity_terms WHERE word IN ({markers})
            GROUP BY offer_id HAVING count(*) >= ?
        )"""
        parameters.extend(sorted(terms))
        parameters.append(required)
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
        parameters.extend(sorted(roles))
    return db.execute(query, parameters)


def identity_candidates(db, roles, terms):
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='identity_terms' AND type='table'").fetchone()
    if not indexed:
        return catalog_names(db, roles)
    exact = catalog_names(db, roles, terms, len(terms))
    first = exact.fetchone()
    if first is not None:
        return chain((first,), exact)
    # A single edited word can change no more than one required term.
    return catalog_names(db, roles, terms, len(terms) - 1)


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
    for offer_id, name, vendor, _ in identity_candidates(db, roles, terms):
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


# Common aliases remain explicit. Inflected forms and misspellings are matched
# against words in the current snapshot, without storing queries per product.
ALIAS_FORMS = {
    canonical: tuple(alias for alias, value in EQUIVALENTS.items() if value == canonical)
    for canonical in set(EQUIVALENTS.values())
}


@lru_cache(maxsize=16384)
def russian_stems(word):
    if not RUSSIAN_WORD.fullmatch(word):
        return frozenset()
    return frozenset({word, *(
        word[:-len(ending)] for ending in CASE_ENDINGS
        if word.endswith(ending) and len(word) - len(ending) >= 3
    )})


def adjacent_swap(left, right):
    if len(left) != len(right):
        return False
    for index, (first, second) in enumerate(zip(left, right)):
        if first != second:
            return left[index:index + 2] == right[index:index + 2][::-1] and left[index + 2:] == right[index + 2:]
    return False


LICENSE_NOUN = re.compile(r"лицензи(?:я|и|ю|ей|й|ям|ями|ях)")
LETTER_NUMBER = re.compile(r"([^\W\d_]+)([0-9]*)")


@lru_cache(maxsize=16384)
def letters(word):
    return Counter(word)


def within_edits(left, right, limit):
    if abs(len(left) - len(right)) > limit:
        return False
    if sum((letters(left) - letters(right)).values()) + sum((letters(right) - letters(left)).values()) > 2 * limit:
        return False
    previous_row = list(range(len(right) + 1))
    row_before_previous = None
    for i, first in enumerate(left, 1):
        row = [i]
        for j, second in enumerate(right, 1):
            value = min(row[-1] + 1, previous_row[j] + 1, previous_row[j - 1] + (first != second))
            if i > 1 and j > 1 and first == right[j - 2] and left[i - 2] == second:
                value = min(value, row_before_previous[j - 2] + 1)
            row.append(value)
        row_before_previous, previous_row = previous_row, row
    return previous_row[-1] <= limit


def omitted_letters(query, candidate):
    if len(candidate) - len(query) != 2 or query[0] != candidate[0] or query[-1] != candidate[-1]:
        return False
    remaining = iter(candidate[1:-1])
    return all(char in remaining for char in query[1:-1])


@lru_cache(maxsize=65536)
def word_cost(query, candidate):
    parsed = LETTER_NUMBER.fullmatch(query), LETTER_NUMBER.fullmatch(candidate)
    if any(part is None for part in parsed) or parsed[0][2] != parsed[1][2]:
        return None
    query, candidate = parsed[0][1], parsed[1][1]
    forms = (candidate, *ALIAS_FORMS.get(candidate, ()))
    if any(russian_stems(query) & russian_stems(form) for form in forms):
        return 1
    for form in forms:
        if min(len(query), len(form)) >= 5 and one_edit(query, form):
            return 2
        if len(query) >= 4 and adjacent_swap(query, form):
            return 2
    for form in forms:
        shortest = min(len(query), len(form))
        if len(query) >= 5 and omitted_letters(query, form):
            return 3
        if shortest >= 7 and query[0] == form[0] and within_edits(query, form, 2):
            return 3
        if shortest >= 4 and len(query) == len(form) <= 6 and letters(query) == letters(form):
            if within_edits(query, form, 2):
                return 3
        if shortest >= 10 and query[:2] == form[:2] and within_edits(query, form, 3):
            return 4
    return None


@lru_cache(maxsize=65536)
def name_head(name):
    return normalize_phrases(HEAD_END.split(name, maxsplit=1)[0])


@lru_cache(maxsize=16384)
def head_tokens(head):
    return Counter(EQUIVALENTS.get(word, word) for word in WORDS.findall(head))


def name_match(head, identity, terms, *, role_checked=False):
    tokens = head_tokens(head)
    missing = terms - tokens.keys()
    if len(missing) > 3 or any(not LETTER_NUMBER.fullmatch(term) for term in missing):
        return None

    replacements = {}
    total_cost = 0
    edits = 0
    strong = 0
    exact = terms - missing
    used = set(exact)
    for query in sorted(missing):
        options = sorted(
            (cost, word) for word in tokens
            if (word not in used or (word in terms and tokens[word] > 1 and word not in replacements.values()))
            and (cost := word_cost(query, word)) is not None
        )
        if not options or (len(options) > 1 and options[0][0] == options[1][0]):
            return None
        cost, word = options[0]
        replacements[query] = word
        used.add(word)
        total_cost += cost
        edits += cost >= 2
        strong += cost >= 3

    matched = frozenset(used)
    if role_checked:
        # The offer verifier checks the role separately. License grammar
        # inside a catalog title need not also appear among the search terms.
        identity = frozenset(
            word for word in identity if not (
                LICENSE_NOUN.fullmatch(word) or word in {"license", "licence"}
            )
        )
    if not matched <= identity and not identity <= matched:
        # A word after a qualifier can refine a proven name, but cannot
        # supply its identity. For example, "X for Y" cannot satisfy just Y.
        return None
    if missing and len(terms) == 1 and identity != matched:
        return None
    single_omission = len(terms) == 1 and any(
        len(query) >= 5 and query.isalpha() and word.isalpha() and omitted_letters(query, word)
        for query, word in replacements.items()
    )
    if edits > 2 or (edits == 2 and not exact) or strong > 1 or (strong and not (exact or single_omission)):
        return None
    return (total_cost, len(tokens.keys() - matched)), matched


def recover_names(db, terms, roles):
    """Rank a stronger name match only after the regular verified search is empty."""
    matches = {}
    for offer_id, name, _, family in catalog_names(db, roles):
        key = (name_head(name), title_identity(name))
        if key not in matches:
            matches[key] = name_match(*key, terms, role_checked=bool(roles))
        match = matches[key]
        if match is not None:
            score, corrected = match
            yield offer_id, family or offer_id, score, corrected


@lru_cache(maxsize=65536)
def title_parts(text):
    # Keep every digit, unit and punctuation mark, including range operators.
    return tuple(re.findall(r"[a-zа-я]+|[0-9]+|[^\s]", normalize_spelling(text)))


def same_catalog_title(query, title):
    if abs(len(query) - len(title)) == 1:
        shorter, longer = (query,title) if len(query) < len(title) else (title,query)
        for i in range(len(longer)-1):
            a,b = longer[i:i+2]
            if min(len(a),len(b)) >= 2 and a.isalpha() and b.isalpha():
                if shorter == longer[:i] + (a+b,) + longer[i+2:]:
                    return True
        return False
    if len(query) != len(title):
        return False
    different = [(a, b) for a, b in zip(query, title) if a != b]
    if not different:
        return True
    if len(different) != 1:
        return False
    before, after = different[0]
    if not before.isalpha() or not after.isalpha() or min(len(before), len(after)) < 4:
        return False
    # Short tokens can encode an edition or interface; only allow a transposition.
    if adjacent_swap(before, after):
        return True
    return min(len(before), len(after)) >= 5 and (
        one_edit(before, after) or omitted_letters(before, after)
        or (before[:2] == after[:2] and within_edits(before, after, 2))
    )


# Connectors may be omitted in a product fragment. Keep numbers and negation.
FRAGMENT_FILLER = {"для", "на", "по", "за", "из", "и", "ооо", "ао", "inc", "llc", "ltd"}


@lru_cache(maxsize=32768)
def fragment_tokens(title):
    return tuple(token for token in WORDS.findall(normalize_spelling(title))
                 if token not in FRAGMENT_FILLER)


def fragment_match(query, heading):
    """Match a contiguous piece of the heading with at most one misspelled word."""
    tokens = fragment_tokens(heading)
    size = len(query)
    if size > len(tokens) or sum(word in tokens for word in query) < size - 1:
        return None
    for start in range(len(tokens) - size + 1):
        window = tokens[start:start + size]
        changed = [(i, a, b) for i, (a, b) in enumerate(zip(query, window)) if a != b]
        if not changed:
            return window, 0
        if len(changed) == 1:
            _, a, b = changed[0]
            if min(len(a), len(b)) >= 4 and a.isalpha() and b.isalpha() and one_edit(a, b):
                return window, 1
    return None


@lru_cache(maxsize=65536)
def product_identity_tokens(title):
    # In these literal catalog headings the noun after "на" names the
    # product being licensed. In other headings it can denote compatibility.
    heading = re.sub(r"^(?:лицензи[яию]|право на использование)\s+(?:на\s+)?"
                     r"(?:программное обеспечение\s+|по\s+)?", "", normalize_spelling(title))
    return frozenset(fragment_tokens(identity_title(heading)))


@lru_cache(maxsize=65536)
def offer_words(title):
    return frozenset(fragment_tokens(title))


def match_offer_words(phrase, title):
    """Return unambiguous word repairs. Models containing digits stay literal."""
    vocabulary = offer_words(title)
    missing = set(phrase) - vocabulary
    if len(missing) > 2:
        return None
    # A three-letter fragment alone is too broad. Require two other literal
    # words in this offer and a unique four-letter expansion by insertion.
    context = vocabulary.intersection(phrase)
    if len(missing) == 1 and len(context) >= 2:
        original = next(iter(missing))
        if len(original) == 3 and original.isalpha():
            expansions = [word for word in vocabulary if len(word) == 4 and word.isalpha()
                          and one_edit(original, word)]
            if len(expansions) == 1:
                return {original: expansions[0]}
        # Sometimes the buyer spells the same word twice, once correctly.
        # Both occurrences must also be present in the offer title.
        if len(original) >= 4 and original.isalpha():
            repeated = [word for word in context if word.isalpha() and one_edit(original, word)
                        and fragment_tokens(title).count(word) >= 2]
            if len(repeated) == 1 and not any(one_edit(original, word) for word in vocabulary - context):
                return {original: repeated[0]}
    minimum = 5 if len(missing) == 2 else 4
    repairs = {}
    for original in missing:
        if not original.isalpha() or len(original) < minimum:
            return None
        pool = [word for word in vocabulary.difference(phrase) if word.isalpha() and len(word) >= minimum]
        stems = {stem for stem in russian_stems(original) if len(stem) >= 4}
        options = [word for word in pool if stems.intersection(russian_stems(word))]
        if not options:
            options = [word for word in pool if one_edit(original, word) or
                       (len(missing) == 1 and len(original) >= 5 and omitted_letters(original, word))]
        if len(options) != 1 or options[0] in repairs.values():
            return None
        repairs[original] = options[0]
    return repairs


CYRILLIC_SOUND = str.maketrans({
    "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e","ж":"zh","з":"z",
    "и":"i","й":"i","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r",
    "с":"s","т":"t","у":"u","ф":"f","х":"h","ц":"ts","ч":"ch","ш":"sh",
    "щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya",
})


def sound_key(word):
    """A conservative cross-script key; digits and punctuation are never repaired."""
    text = word.casefold().translate(CYRILLIC_SOUND)
    text = text.replace("mail", "meil").replace("ck", "k").replace("ph", "f")
    text = re.sub(r"c(?=[eiy])", "s", text)
    text = re.sub(r"c(?!h)", "k", text)
    text = text.replace("x", "ks").replace("w", "v")
    text = re.sub(r"([^aeiou])\1+", r"\1", text)
    return text
