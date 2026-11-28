"""Two documented purchasing capabilities on the public catalogue snapshot."""
import re
from dataclasses import replace
from decimal import Decimal

from night_policy import ALIASES, WORD_NUM, analyze, attributes, norm, product_rows, result, segments, verified
from night_addons import fetch
from learner_course import learner_request, course_for, enrollment_request, enrollment_course
from display_adapter import adapter_offer, mentions_pair
from desktop_tasks import APPLICATIONS, desktop_task, task_offer

OCR_SOURCE = "https://store.softline.ru/contentai/cr15-1s1w01-324027/"
SESSION_SOURCE = "https://support.anydesk.com/docs/how-many-simultaneous-connections-are-included-with-my-license"
IMAGE = re.compile(r"фото|скан\w*|снимк|снимок|картинк|изображени|скриншот|\bjpe?g\b")
TEXT = re.compile(r"текст|текста|букв|напечатан|перепечат|\bword\b|ворд|docx")
EXTRACT = re.compile(r"распозна|извле|достать|вытащ|получ|скопир|копир|редактир|правк|перенес|перевес|преобраз|перепечат|оцифр|преврат|выдел|сделать")
PARALLEL = re.compile(r"одновременн|параллельн|в одно (?:и то же )?время|разом|синхронно")
COUNTS = {**WORD_NUM, "двум": 2, "двое": 2, "двоим": 2, "вдвоем": 2, "трое": 3}
COUNT = r"(\d+|" + "|".join(COUNTS) + r")"
LINK = r"(?:подключени|соединени|сесси|сеанс)"
PERSON = r"(?:специалист|сотрудник|оператор|техник|администратор|инженер|пользовател|компьютер|клиент|рабоч\w+ мест|пк)"
QUALIFIERS = r"\s+(?:(?:одновременн|параллельн|исходящ|удаленн|активн|разн)\w*\s+){0,3}"
LINK_COUNT = re.compile(r"\b" + COUNT + QUALIFIERS + LINK)
PEOPLE_COUNT = re.compile(r"\b" + COUNT + QUALIFIERS + PERSON)


# Six-digit catalogue identifiers may be adjacent to SKU, № or punctuation.
SKU = re.compile(r"(?<!\d)\d{6}(?!\d)(?!\s*(?:₽|руб|р\.))")
KNOWN_TARIFF_SKUS = {"402265", "402266", "402267"}
PRICE_COMPARISON = re.compile(r"сравн|сопостав|дешев|дорож|разниц|выгодн|отлич|цен|что дешевле")


APPIUS_COURSES = {
    "499946": "Ведение электронного архива",
    "499950": "Система управления проектами",
}
COURSE_DURATION = re.compile(r"\b(\d+)\s+ак\.\s*час(?:а|ов)?\b")
DURATION_QUESTION = re.compile(
    r"длительност|продолжительност|\bдлится\b|\bдлятся\b|час\w*|короче|дольше"
    r"|времени|быстрее|займет|займут"
)


def compare_course_duration(db, ids, reading):
    cards = []
    hours = {}
    for sku in ids:
        card = fetch(db, sku)
        if not card or card["url"] != f"https://store.softline.ru/appius/-{sku}/":
            continue
        cards.append(card)
        duration = COURSE_DURATION.search(norm(card["name"]))
        if duration:
            hours[sku] = int(duration[1])

    answer = result("pick" if cards else "empty", reading, cards)
    if not cards:
        answer["empty_reason"] = "Карточки этих курсов APPIUS недоступны в демонстрационном каталоге."
        return answer
    if len(hours) != 2:
        note = "В каталоге не удалось подтвердить длительность обоих курсов."
    else:
        shortest, longest = sorted(ids, key=hours.__getitem__)
        difference = hours[longest] - hours[shortest]
        if difference:
            note = (f"Курс «{APPIUS_COURSES[shortest]}» (арт. {shortest}) короче на "
                    f"{difference} ак. ч. ({hours[shortest]} против {hours[longest]} ак. ч.).")
        else:
            note = f"Оба курса занимают по {hours[shortest]} ак. ч."
    return dict(answer, capability_note=note, capability_source=cards[0]["url"])


def compare_tariffs(db, ids, reading):
    if len(ids) != 2 or ids[0] == ids[1]:
        decision = result("empty", reading)
        decision["empty_reason"] = "Для сравнения укажите два разных артикула тарифов AnyDesk."
        return decision
    cards = [fetch(db, sku) for sku in ids]
    labels = []
    for card in cards:
        match = card and re.fullmatch(r"AnyDesk \(лицензия на 1 год\), (Solo|Standard|Advanced)", card["name"], re.I)
        if not match:
            decision = result("empty", reading)
            decision["empty_reason"] = "Для сравнения нужны два доступных годовых тарифа AnyDesk с ценой в рублях. Проверьте артикулы."
            return decision
        labels.append(match[1])
    prices = [Decimal(str(card["price"])) for card in cards]
    cheaper = None if prices[0] == prices[1] else labels[prices.index(min(prices))]
    decision = result("pick", reading, cards)
    decision["tariff_comparison"] = (cheaper, abs(prices[0] - prices[1]))
    return decision


def capability(text):
    text = norm(text)
    if enrollment_request(text):
        return "appius_enrollment"
    if learner_request(text):
        return "learner_course"
    ids = SKU.findall(text)
    if len(ids) == 2 and set(ids) == APPIUS_COURSES.keys() and DURATION_QUESTION.search(text):
        return "course_duration"
    if len(ids) >= 2 and (ALIASES["I05"].search(text) or KNOWN_TARIFF_SKUS.intersection(ids) and PRICE_COMPARISON.search(text)):
        return "tariff_comparison"
    remote = re.search(r"удаленн\w* (?:доступ|подключени|поддержк|управлени)", text)
    if re.search(r"без anydesk|не (?:нужен |подходит )?anydesk", text):
        return None
    if ALIASES["I05"].search(text) or remote and not re.search(r"rustdesk|teamviewer|radmin|supremo|без anydesk", text):
        if (PARALLEL.search(text) and re.search(LINK + "|" + PERSON + "|подключа|подключи", text)
                and not re.search(r"не одновременно|по очереди|поочередно|входящ|не нужны? (?:две|два)", text)):
            return "sessions"
        return None
    if mentions_pair(text):
        return "display_adapter"
    if task := desktop_task(text):
        return task
    if re.search(r"купить сканер|нужен сканер|нанести текст|наложить текст|добавить надпись", text):
        return None
    if re.search(r"не (?:нуж\w* |надо )?распозна|без распознавания|не (?:нужен |нужна )?finereader", text):
        return None
    if re.search(r"\bfine\s*reader\b|файнридер|\bocr\b", text) or IMAGE.search(text) and TEXT.search(text) and EXTRACT.search(text):
        return "ocr"
    return None


def decision_for(db, text, reading, kind, reply):
    if kind == "course_duration":
        return compare_course_duration(db, SKU.findall(text), reading)
    if kind == "appius_enrollment":
        return enrollment_course(db, text, reading, reply)
    if kind == "learner_course":
        return course_for(db, text, reading, reply)
    if kind == "tariff_comparison":
        ids = SKU.findall(text)
        if reply and len(SKU.findall(reply)) >= 2:
            ids = SKU.findall(reply)
        return compare_tariffs(db, ids, reading)
    if re.search(r"(?:\bsku|\bартикул\w*|№|#)\s*\d", text):
        return None
    if kind == "display_adapter":
        return adapter_offer(db, text, reading, reply)
    if kind in APPLICATIONS:
        return task_offer(db, kind, text, reading) if not reading.family else None
    if kind == "sessions":
        if not reading.family:
            reading = analyze("AnyDesk. " + text)
        if reading.family != "I05" or reading.role == "addon":
            return None
        counts = list(LINK_COUNT.finditer(text)) or list(PEOPLE_COUNT.finditer(text))
        token = counts[-1][1] if counts else None
        if reply and re.fullmatch(COUNT, norm(reply).strip(" .!")):
            token = norm(reply).strip(" .!")
        if token is None and re.search(r"\b(?:вдвоем|двое)\b", text):
            token = "двое"
        if token is None:
            answer = result("ask", reading)
            answer["question"] = "Сколько исходящих подключений должны работать одновременно?"
            return answer
        needed = int(token) if token.isdigit() else COUNTS[token]
        limits = {"solo": 1, "standard": 1, "advanced": 2}
        explanation = ("В AnyDesk Advanced включены два одновременных исходящих подключения. "
                       "Solo и Standard включают по одному. Для двух подключений в Standard "
                       "потребуется отдельно купить дополнительное подключение.")
        # User and endpoint counts can occur alongside an explicit session count.
        # A concurrency requirement has already been established above.
        attrs = dict(reading.attrs)
        if attrs.get("quantity", (None, None))[1] == needed:
            attrs.pop("quantity")
        filters = replace(reading, attrs=attrs)
        cards = [c for c in product_rows(db, "I05")
                 if limits.get(norm(c["name"]).split(", ")[-1], 0) >= needed > 0
                 and verified(c, filters, "base")]
        source = SESSION_SOURCE
    else:
        if reading.family:
            return None
        card = fetch(db, "324027")
        attrs = attributes(None, segments(text), 0, None)
        filters = replace(reading, attrs=attrs)
        cards = []
        if card and card["url"] == OCR_SOURCE and "finereader 15 standard" in norm(card["name"]):
            # The catalogue labels this exact offer for individual purchasers.
            description = db.execute("SELECT description FROM offers WHERE id=?", (card["id"],)).fetchone()[0]
            row = dict(card, params={k:[v] for k,v in card["params"]}, description=description or "")
            incompatible = re.search(r"mac\s?os|макос|linux|линукс|android|андроид|iphone|айфон|для (?:компани|организаци|офиса|юрлиц)|юридическ\w* лиц|корпоративн|рукопис|бесплатн|бизнеса|для предприятия|для работы в компании|\b(?:business|corporate)\b", text)
            if not incompatible and verified(row, filters, "new"):
                cards.append(row)
        explanation = ("FineReader 15 Standard распознаёт печатный текст на фото и сканах. "
                       "Результат можно скопировать в Word и редактировать. "
                       "Эта годовая поставка для Windows рассчитана на физическое лицо.")
        source = OCR_SOURCE
    answer = result("pick" if cards else "empty", filters, cards)
    answer["capability_note"] = explanation
    answer["capability_source"] = source
    return answer
