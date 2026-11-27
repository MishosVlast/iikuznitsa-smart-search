"""Check source and destination against separate clauses of catalog upgrade offers."""

from functools import lru_cache, partial
import json
import re
from urllib.parse import urlsplit

from catalog_terms import normalize_spelling, one_edit

TOKEN = re.compile(r"[^\W_]+(?:\.[^\W_]+)*")
VERSION = re.compile(r"v?\d+(?:\.\d+)*")
EDITIONS = {"basic", "pro", "professional", "enterprise", "standard", "expert", "premium"}
LABELS = {"версии", "версию", "версия", "версией", "version", "v", "редакции", "редакцию", "edition"}
ACTION = re.compile(r"\b(?:обновление|обновить|переход|перейти|апгрейд|upgrade|update)\b")
PAIR = re.compile(r"\b(?:from\s+(.+?)\s+to\s+(.+)|[сc]\s+(.+?)\s+(?:на|до)\s+(.+))$", re.I)
RANGE = re.compile(r"\b(?:older|earlier|later|newer|or|или|ранее|выше|ниже)\b")
ROLES = {"Обновление", "Перекрестное обновление", "Миграция"}


def tokens(text):
    return tuple(TOKEN.findall(normalize_spelling(text)))


def correct_package_action(text):
    """Recognize a mistyped upgrade verb at the edge of a product phrase."""
    if ACTION.search(text):
        return text
    words = list(TOKEN.finditer(text))
    if len(words) < 2:
        return text
    for word in (words[0], words[-1]):
        value = word[0]
        if value.isalpha() and one_edit(value, "обновить"):
            return text[:word.start()] + "обновить" + text[word.end():]
    return text


def version_token(word):
    return word.lstrip("v") if VERSION.fullmatch(word) else word


def sides(match):
    return (match[1], match[2]) if match[1] else (match[3], match[4])


def request(query):
    text = normalize_spelling(query.strip())
    # A version arrow supplies the same two boundaries as "с … на …".
    arrow = re.fullmatch(r"(.+?)(\bv?\d+(?:\.\d+)*(?:\s+[a-z]+)?)\s*(?:->|→)\s*(v?\d+(?:\.\d+)*(?:\s+[a-z]+)?)", text)
    if arrow:
        text = f"{arrow[1]} с {arrow[2]} на {arrow[3]}"
    pair = PAIR.search(text)
    if not pair:
        return None
    source, destination = sides(pair)
    fields = [tuple(version_token(w) for w in tokens(side) if w not in LABELS)
              for side in (source, destination)]
    if not all(any(VERSION.fullmatch(w) or w in EDITIONS for w in side) for side in fields):
        return None
    # Unsupported operators must not silently become an exact version.
    if re.search(r"[<>≤≥+/]|\d\s*[-–—]\s*\d", text):
        return (), (), ()
    prefix = tokens(ACTION.sub(" ", text[:pair.start()]))
    return prefix, *fields


def contains(needles, haystack):
    return all(w in haystack or (len(w) >= 5 and w.isalpha() and w not in EDITIONS
               and any(v.isalpha() and one_edit(w, v) for v in haystack))
               for w in needles)


ALTOVA_PRODUCTS = {
    "a": "authentic desktop", "d": "diffdog", "g": "schemaagent", "k": "missionkit",
    "m": "mapforce", "s": "xmlspy", "t": "databasespy", "u": "umodel", "v": "stylevision",
}
ALTOVA_EDITIONS = {"s": "basic", "p": "professional", "e": "enterprise"}
ALTOVA_ROUTE = re.compile(r"/altova/([a-z]+)(\d{2})([a-z])-([a-z]+)(\d{2})([a-z])-[cin]\d{3}-")
PRODUCT_WORDS = {word for name in ALTOVA_PRODUCTS.values() for word in name.split()}


def article_endpoints(db, row, clause, requested_source=()):
    """Recover endpoints from a verified vendor article, respecting visible title evidence."""
    match = ALTOVA_ROUTE.match(urlsplit(row[3] or "").path.lower())
    if not match:
        return None
    visible = re.split(r"\bto\b", clause, maxsplit=1)
    endpoints = []
    for offset, description in zip((1, 4), (visible + [""])[:2]):
        product = ALTOVA_PRODUCTS.get(match[offset])
        edition = ALTOVA_EDITIONS.get(match[offset + 2])
        ungraded = match[offset] == "g" and match[offset + 2] == "z"
        if not product or (not edition and not ungraded):
            return None
        year = "20" + match[offset + 1]
        words = set(tokens(description.split(",")[0]))
        identity = {"altova", *product.split()}
        if edition:
            identity.add(edition)
        if (words & (PRODUCT_WORDS | EDITIONS)) - identity:
            return None
        if any(w.isdigit() and len(w) == 4 and w != year for w in words):
            return None
        # A range in the title is evidence for its edition only.
        if not RANGE.search(description):
            identity.add(year)
        elif offset == 1 and ungraded and re.search(r"\(" + year + r" and older\)", description):
            # The article identifies the cutoff; the title confirms inclusion
            # of earlier releases. Accept only an explicitly supplied year.
            identity.update(w for w in requested_source if re.fullmatch(r"20\d{2}", w) and w <= year)
        endpoints.append(identity)
    return endpoints if altova_package(db, row) else None


def matching_rows(db, spec, offer_sql, *, clarify=False):
    prefix, source, destination = spec
    if not any(w.isalpha() and w not in EDITIONS for w in prefix + source + destination):
        return
    # Select the small set of transition clauses, including Latin c in Russian feeds.
    rows = db.execute(offer_sql + """ WHERE available=1 AND
        (name LIKE '%from %' OR name LIKE '% версии %на версию %'
         OR name LIKE '% версии %до версии %') ORDER BY id""")
    for row in rows:
        title = normalize_spelling(row[2])
        if not ROLES.intersection(v for k, v in json.loads(row[4] or '[]') if k == "Тип лицензии"):
            continue
        # In Russian listings products appear in the heading, editions in the
        # supply clause. English listings name the two products independently.
        clause = re.search(r"\bfrom\s+|\b[сc]\s+версии\s+", title)
        if not clause:
            continue
        if clarify and title[clause.start():].startswith("from "):
            # The original product constrains the installed side. The answer
            # may name a different destination, or give just its edition.
            raw = title[clause.end():]
            if contains(prefix or source, set(tokens(raw.split(" to ", 1)[0]))):
                endpoints = article_endpoints(db, row, raw, source)
                if endpoints:
                    before, after = endpoints
                    if contains(prefix + source, before) and contains(destination, after):
                        yield row
                    continue
        pair = PAIR.fullmatch(title[clause.start():])
        english = title[clause.start():].startswith("from ")
        if pair:
            left, right = sides(pair)
        else:
            # Some feed names stop midway through the English description.
            # Use a separately labeled destination in the heading only.
            target = re.search(r"\((?:переход на|обновление до версии)\s+([^()]+)\)", title[:clause.start()])
            if not english or not target:
                continue
            left = re.sub(r"\s+to\s*$", "", title[clause.end():])
            if " to " in left or "(" in left:
                continue
            right = target[1]
        if RANGE.search(left) or RANGE.search(right):
            continue
        heading = set(tokens(title[:clause.start()].split("(", 1)[0]))
        if english:
            shared = set()
        else:
            shared = heading - EDITIONS
            shared = {w for w in shared if not VERSION.fullmatch(w)}
        evidence = []
        for side in (left, right):
            # Duration, quantity and eligibility following the endpoint are
            # not evidence of the version being purchased.
            side = re.split(r"[,;(]|\s+(?:на|для|без|with|for)\s+", side, maxsplit=1)[0]
            evidence.append({version_token(w) for w in tokens(side)} | shared)
        before, after = evidence
        # A leading product name applies to both numeric versions. When the
        # destination names its own product, the prefix identifies the source.
        named_destination = any(w.isalpha() and w not in EDITIONS for w in destination)
        prefix_scope = before if named_destination else before & after
        if contains(source, before) and contains(destination, after) and contains(prefix, prefix_scope):
            yield row

LICENSE_MODELS = {"c": "Concurrent Users", "i": "Installed Users", "n": "Named Users"}


def altova_package(db, row):
    """Decode a package only for a confirmed Altova manufacturer article."""
    sku, _, title, url, _, _ = row
    path = urlsplit(url or "").path
    article = re.fullmatch(r"/altova/([a-z0-9-]+)-" + re.escape(sku) + r"/?", path, re.I)
    if not article:
        return None
    code = article[1].lower()
    segments = re.findall(r"-([cin])(\d{3})(?=-|$)", code)
    if len(segments) != 1:
        return None
    model, number = segments[0]
    seats = int(number)
    if not seats:
        return None
    explicit_models = re.findall(r"\b(concurrent|installed|named) users?\b", title, re.I)
    explicit_sizes = re.findall(r"\b(\d+)\s+пользовател(?:ей|я|ь)\b", title, re.I)
    if any(v[0].lower() != model for v in explicit_models) or any(int(v) != seats for v in explicit_sizes):
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vendor_codes'").fetchone():
        return None
    if not db.execute("SELECT 1 FROM vendor_codes WHERE code=? AND offer_id=?", (code, sku)).fetchone():
        return None
    return model, seats


# Normalize only license vocabulary and only inside the package parser.
PACKAGE_WORDS = {
    "concurrent": ("concurrent", "одновременный", "одновременных", "одновременного", "конкурентных"),
    "installed": ("installed", "установленных"),
    "named": ("named", "именных", "именного", "именованных", "именованного", "именной", "именованный"),
    "users": ("user", "users", "пользователь", "пользователя", "пользователей"),
    "installs": ("установка", "установки", "установок", "installations"),
}
MODEL_WORD = r"(?:concurrent|installed|named)"
PACKAGE_UNIT = rf"(?:{MODEL_WORD}\s+users|users|installs)"
PACKAGE_PHRASE = re.compile(
    rf"\b(?:(?:(?:модель|тип)\s+лицензии|лицензия)\s+)?(?:(?:на|для|for)\s+)?(?:(?P<n>[0-9]+)\s+(?P<unit>{PACKAGE_UNIT})\b"
    rf"|(?P<label>{MODEL_WORD}\s+users)\b(?:\s*[:,]\s*|\s+)(?P<post>[0-9]+)\b(?:\s+users\b)?"
    rf"|(?P<model>{MODEL_WORD})\s+users\b)"
)


@lru_cache(maxsize=8192)
def package_word(word):
    for label, forms in PACKAGE_WORDS.items():
        if word in forms:
            return label
    if len(word) >= 4:
        matches = {label for label, forms in PACKAGE_WORDS.items()
                   if any(len(form) >= 5 and one_edit(form, word) for form in forms)}
        if len(matches) == 1:
            return matches.pop()
    return word


def package_request(query):
    text = normalize_spelling(query)
    words = re.sub(r"[^\W\d_]+", lambda m: package_word(m[0]), text)
    matches = list(PACKAGE_PHRASE.finditer(words))
    if not matches:
        return None
    models, sizes = set(), set()
    retained = []
    offset = 0
    for match in matches:
        retained.append(words[offset:match.start()])
        offset = match.end()
        unit = (match["unit"] or match["label"] or match["model"]).split()[0]
        if unit != "users":
            models.add(unit[0])
        size = match["n"] or match["post"]
        if size and re.fullmatch(r"(?:19|20)\d{2}", size) and match["n"] and unit in ("named", "installed", "concurrent"):
            # In "to MissionKit 2026 Installed Users for 5 users" the first
            # number belongs to the destination; a second phrase supplies the size.
            prefix = words[:match.end("n")]
            if request(prefix) and any(other is not match and (other["n"] or other["post"]) for other in matches):
                retained.append(words[match.start():match.end("n")])
                size = None
        if size:
            sizes.add(size)
        retained.append(" ")
    clean = ("".join(retained) + words[offset:]).strip(" ,:;")
    # Keep unsupported comparisons and alternatives from becoming exact packages.
    invalid = (len(models) > 1 or len(sizes) > 1 or any(not re.fullmatch(r"[1-9][0-9]{0,2}", n) for n in sizes)
               or re.search(r"\b(?:без|кроме|от|минимум|максимум|более|менее|или|not|except|up to|at least)\b|[<>≤≥±]|\d(?:\s*[-–—/+]\s*|[.,])\d+\s+(?:(?:concurrent|installed|named)\s+)?(?:users|installs)", words)
               or any(re.search(r"\bдо\s*$", words[:m.start()]) for m in matches))
    return clean, next(iter(models), ""), next(iter(sizes), ""), bool(invalid)


SOURCE_YEAR = re.compile(r"\bfrom\s+[^,()]*?\b(20\d{2})\b")
SOURCE_CUTOFF = re.compile(r"\bfrom\s+[^,()]*?\((20\d{2}) and(?: older\)|$)")


def source_year_and_template(card):
    title = normalize_spelling(card["name"])
    match = SOURCE_YEAR.search(title)
    if not match:
        return None, title
    return match[1], title[:match.start(1)] + "{year}" + title[match.end(1):]


def cover_version_transition(cards):
    """Expose one evidenced version increase if four supplies conceal it."""
    if len(cards) <= 4:
        return cards

    def heading(card):
        return card["role"], normalize_spelling(card["name"]).partition(",")[0]

    def destination(card):
        title = normalize_spelling(card["name"])
        source = SOURCE_YEAR.search(title)
        target = re.search(r"\((?:переход на|обновление до версии)\s+([^()]+)\)", title)
        if not target:
            target = re.search(r"\bto\s+([^,;()]+)$", title)
        if not source or not target:
            return None
        year = re.search(r"\b(20\d{2})\b", target[1])
        if year and int(source[1]) < int(year[1]):
            return tuple(tokens(target[1]))
        return None

    first = cards[:4]
    represented = {destination(c) for c in first}
    # Replace only a repeated supply heading. Preserve its first representative
    # and any existing card showing a confirmed version increase.
    seen = set()
    replace = None
    for index, card in enumerate(first):
        key = heading(card)
        if key in seen and destination(card) is None:
            replace = index
        seen.add(key)
    if replace is not None:
        for index, card in enumerate(cards[4:], 4):
            target = destination(card)
            if target and target not in represented:
                # Two otherwise identical routes can start in different years.
                # Keep the less represented year when promoting the new route.
                years = [source_year_and_template(c) for c in first]
                retained_year, template = years[replace]
                promoted_year, _ = source_year_and_template(card)
                display_years = [year for year, _ in years] + [promoted_year]
                if retained_year:
                    for pos, (year, other_template) in enumerate(years):
                        if (year and other_template == template and first[pos]["role"] == first[replace]["role"]
                                and display_years.count(year) > display_years.count(retained_year)):
                            replace = pos
                            break
                ranked = cards.copy()
                ranked[replace], ranked[index] = ranked[index], ranked[replace]
                return ranked
    return cards


def article_route(card, *, source_pattern=SOURCE_YEAR):
    # For cards with a verified Altova package, the two article
    # segments identify product, release year and edition on each side.
    path = urlsplit(card["url"]).path.lower()
    match = ALTOVA_ROUTE.match(path)
    if match and card.get("license_package"):
        source = match.group(1, 2, 3)
        year = source_pattern.search(normalize_spelling(card["name"]))
        if year and year[1] == "20" + source[1]:
            return source, match.group(4, 5, 6)
    return None


def repeated_cross_grade_slots(cards):
    """Find redundant cross-grade routes on a full screen with no ordinary update."""
    if len(cards) != 4 or any(card["role"] != "Перекрестное обновление" for card in cards):
        return ()
    routes = [article_route(card) for card in cards]
    if None in routes:
        return ()
    # The same editions and destination release can be listed twice for
    # different installed releases. Keep both years when the screen compares
    # destinations for just one installed edition.
    paths = [(source[0], source[2], target) for source, target in routes]
    if len(set(paths)) != 2 or len({edition for _, edition, _ in paths}) != 2:
        return ()
    return tuple(i for i in range(3, -1, -1) if paths.count(paths[i]) > 1)


def cover_regular_update(cards, slots):
    """Show an ordinary update while keeping the installed release and destination product."""
    alternatives = [(i, article_route(card)) for i, card in enumerate(cards[4:], 4)
                    if card["role"] == "Обновление"]
    for slot in slots:
        source, target = article_route(cards[slot])
        for index, route in alternatives:
            if not route:
                continue
            start, end = route
            if (start == source and end[0] == start[0] == target[0]
                    and end[2] == start[2] and start[1] < end[1] == target[1]):
                cards[slot], cards[index] = cards[index], cards[slot]
                return cards
    return cards


def article_reranker(cards, *, prefer_in_product=False):
    """Choose whether a full screen has room for a different source release."""
    slots = repeated_cross_grade_slots(cards)
    if slots:
        return partial(cover_regular_update, slots=slots)
    if len(cards) != 4:
        return None
    routes = [article_route(card) for card in cards]
    if None in routes:
        return None

    migrations = [(i, source[0]) for i, (source, target) in enumerate(routes) if source[0] != target[0]]
    slots = []
    for i in range(3, -1, -1):
        source, target = routes[i]
        product, year, edition = source
        if product != target[0] or edition == target[2] or year >= target[1]:
            continue
        remaining = routes[:i] + routes[i + 1:]
        same_source = [end for start, end in remaining if start == source]
        if not same_source:
            continue
        newer = next((start for start, end in remaining
                      if start[0] == product and start[2] == edition and start[1] > year and end == target), None)
        if newer and any(start == source and end[0] != product and (newer, end) in remaining
                         for start, end in remaining):
            # Keep both release years when they compare the same two destinations.
            continue
        ordinary = (product, target[1], edition) in same_source
        if newer or (len(same_source) >= 2 and ordinary):
            # For "update", prefer the requested product. Use the slot of
            # the optional migration to keep both source years in the top four.
            slot = i
            alternative = None
            if prefer_in_product and len(migrations) == 1 and migrations[0][1] == product:
                slot = migrations[0][0]
                if newer:
                    newer_slot = routes.index((newer, target))
                    alternative = next(
                        ((j, (newer, end), newer_slot)
                         for j, (start, end) in reversed(list(enumerate(routes)))
                         if start == source and end[0] == product
                         and end[1] == target[1] and end[2] not in {edition, target[2]}),
                        None,
                    )
            slots.append((slot, source, target[1], alternative))
    return partial(cover_older_update, slots=slots) if slots else None


def has_single_equivalent_migration(routes):
    """Recognize one migration destination offered for two installed releases."""
    migrations = {(source, target) for source, target in routes if source[0] != target[0]}
    if len(migrations) != 2:
        return False
    (first, target), (other, other_target) = migrations
    return first[0] == other[0] and first[2] == other[2] == target[2] and target == other_target


def cover_older_update(cards, slots):
    """Cover an older source without dropping the latest cross-grade release."""
    alternatives = [(i, article_route(card, source_pattern=SOURCE_CUTOFF))
                    for i, card in enumerate(cards[4:], 4) if card["role"] == "Обновление"]
    for slot, (product, year, edition), target_year, alternative in slots:
        for i, route in alternatives:
            if not route:
                continue
            source, target = route
            # A matching cutoff is useful even if the feed truncates the
            # range label. It does not expand explicit version eligibility.
            if (source[0] == product and source[2] == edition and source[1] < year
                    and target == (product, target_year, edition)):
                if alternative is not None:
                    routes = {route for card in cards if (route := article_route(card))}
                    if has_single_equivalent_migration(routes):
                        alternate_slot, later_route, newer_slot = alternative
                        # When both editions are available from either release,
                        # keep one card per edition and offer an older update.
                        slot = newer_slot if later_route in routes else alternate_slot
                cards[slot], cards[i] = cards[i], cards[slot]
                return cards
    return cards


def cover_source_options(cards):
    """Balance installed editions and release years for an unspecified upgrade."""
    if len(cards) <= 4:
        return cards

    visible = [article_route(card) for card in cards[:4]]
    for index, card in enumerate(cards[4:], 4):
        incoming = article_route(card)
        if not incoming or incoming in visible:
            continue
        source, target = incoming
        if source[1] >= target[1] or not any(r and r[0] == source for r in visible):
            continue
        # Hold the target product/edition and license role fixed. Prefer the
        # earlier release only where the same installed edition already has a
        # different upgrade option on screen.
        same_year_source = (source[0], target[1], source[2])
        for pos, existing in enumerate(visible):
            if existing == (same_year_source, target) and cards[pos]["role"] == card["role"]:
                ranked = cards.copy()
                replace = edition_swap_slot(cards, visible, pos, source, target)
                ranked[replace], ranked[index] = ranked[index], ranked[replace]
                return ranked
    return cards


def edition_swap_slot(cards, visible, original, source, target):
    """Keep both source years for an edition change if the screen has room."""
    if source[0] != target[0] or source[2] == target[2]:
        return original
    current_source = visible[original][0]
    for slot, route_pair in enumerate(visible):
        if slot == original or not route_pair or cards[slot]["role"] != cards[original]["role"]:
            continue
        start, end = route_pair
        if start == current_source and end[0] != start[0]:
            # Another card already offers this migration destination.
            if any(r and r[1] == end for i, r in enumerate(visible) if i != slot):
                return slot
        if start == source and end[:2] == target[:2] and end[2] not in (start[2], target[2]):
            # Two destination editions compete for the same installed release.
            # Show both years of one route before a second destination edition.
            return slot
    return original

def cover_parallel_routes(cards):
    """Offer a second destination supported across both visible source releases."""
    if len(cards) <= 4:
        return cards
    routes = [article_route(card) for card in cards]
    visible = routes[:4]
    if None in visible:
        return cards
    positions = {}
    for i, route in enumerate(routes):
        if route:
            positions.setdefault(route, i)
    for first, destination in visible:
        sources = {s for s, t in visible if t == destination and (s[0], s[2]) == (first[0], first[2])}
        if len(sources) != 2:
            continue
        # Consider destinations in their original ranked order.
        for _, target in positions:
            if target == destination or target[1] != destination[1]:
                continue
            corners = {(s, target) for s in sources}
            if not corners <= positions.keys() or corners <= set(visible):
                continue
            # With two missing releases, show the earlier upgrade first.
            earliest = min(corners.difference(visible), key=lambda pair: pair[0][1])
            incoming = positions[earliest]
            for slot, (s, t) in enumerate(visible):
                if s in sources and t in (target, destination):
                    continue
                if sum(end[0] == t[0] for _, end in visible) == 1:
                    continue
                ranked = cards.copy()
                ranked[slot], ranked[incoming] = ranked[incoming], ranked[slot]
                return ranked
    return cards
