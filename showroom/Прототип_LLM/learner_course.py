"""Match the learner's stated work objective to an available course."""
import re
from night_addons import fetch
from night_policy import norm, price_limits, price_within, result

QUESTION = "Чему хочет научиться сотрудник? Какую задачу он будет решать после курса?"
TRAINING = re.compile(r"\b(?:курс|обуч|учитьс|учиться|учитс|учеб|заняти|слушател|ученик)\w*")
INVITE = re.compile(r"\b(?:код|ключ|приглашени|ваучер|доступ|ссылк|сертификат)\w*")
MANAGER = re.compile(r"\b(?:руководител|начальни[кц]|директор|шеф|менеджер|заведующ)\w*")
STAFF = re.compile(r"\b(?:сотрудни[кц]|работни[кц]|коллег|специалист|подчиненн|инженер|администратор|стажер|бухгалтер|технолог|конструктор)\w*")
COURSES = (
    ("499946", "Ведение электронного архива", r"(?:электронн|цифров)\w*\s+архив|архив\w*\s+(?:чертеж|документ)|архивир\w*\s+(?:чертеж|техническ\w*\s+документ)"),
    ("499950", "Система управления проектами", r"управл\w*\s+проект|(?:планир|вести|координир)\w*\s+проект|проектн\w*\s+(?:управлен|планирован)|(?:планир|контрол|отслеж)\w*\s+(?:сроки|этапы|задачи)\s+проект"),
    ("499942", "трудовому и материальному нормированию", r"(?:нормирован|нормирова)\w*\s+(?:труд|материал|расход)|(?:трудов|материальн)\w*\s+нормирован|норм\w*\s+(?:труда|времени|расхода материалов)"),
)


ENROLLED_QUESTION = "Кто уже зачислен на курс?"
APPIUS = re.compile(r"\b(?:appius|аппиус)\b")
STATUS = re.compile(
    r"\b(?:заявк\w*|зачисл\w*|утвердил\w*|утвержд\w*|назначил\w*|назначен\w*|подтвердил\w*)"
    r"|спис\w+ (?:ожидани\w*|слушател\w*|кандидат\w*)"
)
APPOINTMENT = (
    r"(?:зачислил\w*|зачислен\w*|утвердил\w*|утвержден\w*|назначил\w*|назначен\w*"
    r"|подтвердил\w*|подтвержден\w*)"
)
LISTENER = r"(?:слушател\w*|участник\w*|на курс\w*|учиться|как слушател\w*)"
PENDING = re.compile(
    r"спис\w+ (?:ожидани\w*|кандидат\w*)|резерв\w*|предварительн\w*"
    r"|\bне\s+(?:был\w*\s+)?(?:зачисл\w*|утверд\w*|назнач\w*|подтверд\w*)"
    r"|\b(?:отменил\w*|отменено|аннулировал\w*|исключил\w*|снял\w*|снят\w*)"
)
PERSON_GOAL = re.compile(
    r"^([а-я]{3,25})\s+(?:(?:хочет|нужн\w*|изучает|осваивает|планирует|"
    r"предстоит|будет|интересует\w*|долж\w*|занимается|отвечает)\b|[-–—:])\s*(.+)$"
)


def enrollment_request(text):
    return bool(APPIUS.search(text) and STATUS.search(text) and TRAINING.search(text))


def person_form(name):
    # Match the common case endings of first names in the buyer's wording.
    if name.endswith(("а", "я")):
        return rf"{name[:-1]}(?:а|я|у|ю|ы|и|е|ой|ей)"
    return rf"{name}(?:а|у|е|ом)?"


def enrollment_course(db, text, reading, reply):
    clauses = [part.strip() for part in re.split(r"[.;!?]|,\s*(?:а|но)\s+", norm(text))]
    goals = {match[1]: match[2] for part in clauses if (match := PERSON_GOAL.fullmatch(part))}
    confirmed = []
    for name in goals:
        person = person_form(name)
        appointment = re.compile(
            rf"\b{person}\b\s+(?:(?:уже|официально|отдельно|действительно)\s+)*"
            rf"(?:{APPOINTMENT}|в (?:действующем )?списке слушателей)"
            rf"|\b(?:{APPOINTMENT})\s+(?:(?:уже|официально|отдельно)\s+)*{person}\b"
        )
        for clause in clauses:
            if PENDING.search(clause) and re.search(rf"\b{person}\b", clause):
                if name in confirmed:
                    confirmed.remove(name)
                continue
            if not appointment.search(clause):
                continue
            if (re.search(LISTENER, clause) or re.search(r"зачисл|списке слушателей", clause)) and name not in confirmed:
                confirmed.append(name)
    if reply:
        named = [name for name in goals if re.fullmatch(person_form(name), norm(reply).strip(" .!"))]
        if len(named) == 1:
            confirmed = named
    if len(confirmed) == 1:
        return course_for(db, text, reading, goals[confirmed[0]], objective_is_confirmed=True)
    answer = result("ask", reading)
    answer.update(question=ENROLLED_QUESTION, needs_dialogue=True)
    return answer


def learner_request(text):
    if not (TRAINING.search(text) and INVITE.search(text) and MANAGER.search(text) and STAFF.search(text)):
        return False
    # A manager explicitly named as the learner is a different buying scenario.
    learns = r"(?:учиться|обучаться|заниматься)\s+будет|(?:будет|буду)\s+(?:учиться|обучаться|заниматься)"
    return not re.search(rf"(?:{learns})\s+(?:сам\s+)?{MANAGER.pattern}|{MANAGER.pattern}\s+(?:{learns})", text)


def course_for(db, text, reading, reply, *, objective_is_confirmed=False):
    question = result("ask", reading)
    question["question"] = QUESTION
    if not reply:
        return question
    clauses = re.split(r"[.;!?]|,\s*(?:а\s+|но\s+)?|\s+(?:а|но)\s+", norm(reply))
    goals = [c for c in clauses if not MANAGER.search(c)]
    employee_goals = [c for c in goals if STAFF.search(c)]
    # Explicit assignments take precedence over another person's goals.
    stated = " ".join(employee_goals) if any(re.search(p,c) for c in employee_goals for _,_,p in COURSES) else " ".join(goals)
    if objective_is_confirmed:
        stated = norm(reply)
    eligible = re.sub(r"\bне\s+(?:нуж\w*\s+)?(?:управл\w*\s+проект\w*|электронн\w*\s+архив\w*|нормирован\w*\s+труд\w*)", "", stated)
    topics = [(sku, title) for sku,title,pattern in COURSES if re.search(pattern,eligible)]
    if len(topics)>1:
        question["question"] = "Какую задачу сотруднику нужно освоить первой: " + " или ".join(t for _,t in topics) + "?"
        return question
    if not stated.strip():
        return question
    selected = []
    if topics and not re.search(r"\b(?:jira|джира|asana|linux|линукс|excel|бесплатн|очно\b)", eligible):
        sku,title = topics[0]
        card = fetch(db,sku)
        if (card and card["url"] == f"https://store.softline.ru/appius/-{sku}/"
                and norm(title) in norm(card["name"])
                and all(price_within(card["price"], limit) for limit in price_limits(text) if limit)):
            selected.append(card)
    answer = result("pick" if selected else "empty", reading, selected)
    answer["needs_dialogue"] = True
    if selected:
        answer.update(capability_note=f"Для задачи сотрудника подходит дистанционный курс APPIUS BIM & PLM «{topics[0][1]}».", capability_source=selected[0]["url"])
    else:
        answer["empty_reason"] = "Для указанной учебной задачи и условий в демонстрационном каталоге подходящий курс не подтверждён. Можно уточнить задачу или программу."
    return answer
