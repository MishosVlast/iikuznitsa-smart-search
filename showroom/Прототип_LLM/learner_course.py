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


def learner_request(text):
    if not (TRAINING.search(text) and INVITE.search(text) and MANAGER.search(text) and STAFF.search(text)):
        return False
    # A manager explicitly named as the learner is a different buying scenario.
    learns = r"(?:учиться|обучаться|заниматься)\s+будет|(?:будет|буду)\s+(?:учиться|обучаться|заниматься)"
    return not re.search(rf"(?:{learns})\s+(?:сам\s+)?{MANAGER.pattern}|{MANAGER.pattern}\s+(?:{learns})", text)


def course_for(db, text, reading, reply):
    question = result("ask", reading)
    question["question"] = QUESTION
    if not reply:
        return question
    clauses = re.split(r"[.;!?]|,\s*(?:а\s+|но\s+)?|\s+(?:а|но)\s+", norm(reply))
    goals = [c for c in clauses if not MANAGER.search(c)]
    employee_goals = [c for c in goals if STAFF.search(c)]
    # Explicit assignments take precedence over another person's goals.
    stated = " ".join(employee_goals) if any(re.search(p,c) for c in employee_goals for _,_,p in COURSES) else " ".join(goals)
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
