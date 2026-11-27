"""Normalize only explicit grammatical roles. Unknown obligations stay under the strict verifier."""
import re
from reply9_rules import normalize, parse, UNSUPPORTED_CONDITION, UNCERTAIN

ORDINAL={
    "перв":1,"втор":2,"трет":3,"четверт":4,"пят":5,"шест":6,
    "седьм":7,"восьм":8,"девят":9,"десят":10,"одиннадцат":11,
}

def current_grade(s):
    m=re.search(r"(?:поступил\w*|переш\w*|переведен\w*|учатся|учится)\s+(?:теперь\s+)?в\s+([а-я-]+)(?:\s+класс\w*)?[.!]?\s*$",s)
    if not m:return None
    n=next((n for root,n in ORDINAL.items() if re.fullmatch(root+"(?:ый|ой|ий|ом|ем)",m[1])),None)
    return f"{n} класс" if n else None

def interpretation(axis,reply):
    """Return the exact positive condition and leave other constraints intact."""
    s=normalize(reply)
    if UNSUPPORTED_CONDITION.search(s) or UNCERTAIN.search(s) or "?" in s or re.search(
        r"\b(?:если|при условии|вместе|плюс|заодно|кроме|совместим\w*|только при)\b",s):
        return None
    if axis=="level":
        # Previous grade is permissible background only when no other requirement is present.
        if re.fullmatch(r"(?:[а-я ,]+\b(?:окончил\w*|закончил\w*) [а-я]+ и |)(?:поступил\w*|переш\w*|переведен\w*|учатся|учится)\s+(?:теперь\s+)?в\s+[а-я-]+(?:\s+класс\w*)?[.!]?",s):
            return current_grade(s)
    if axis=="term":
        # Separate rejected time intervals only in the dedicated closing clause.
        parts=re.fullmatch(r"([^.!?]+)[.!]\s*ни (?:месяц|квартал|год),? ни (?:месяц|квартал|год) в заявку не войдут[.!]?",s)
        if parts and len(parse(axis,parts[1]) or ())==1:return parts[1]
    if axis=="quantity":
        # 'four processors, not four accounts' tells us which unit to count.
        parts=re.fullmatch(r"(.+?),?\s+а не (?:\d+|[а-я]+) (?:учетн\w+ запис\w*|процессор\w*|пользовател\w*|компьютер\w*)[.!]?",s)
        if parts and len(parse(axis,parts[1]) or ())==1:return parts[1]
    return None

def explicit_role(reply):
    s=normalize(reply)
    if UNSUPPORTED_CONDITION.search(s) or UNCERTAIN.search(s) or "?" in s:return None
    if re.search(r"\d|\b(?:если|только|кроме|но|при условии|плюс|совместим\w*|обновлен\w*|поддержк\w*|переход\w*|редакци\w*)\b",s):return None
    if re.search(r"\b(?:первичн\w*|первоначальн\w*|первая покупка|впервые)\b",s):
        # A negated first purchase is not a request for a full licence.
        if not re.search(r"\bне\b",s) or re.search(r"ничего не покупал\w*\.\s*(?:оформляем|нужно)",s):
            return "full_version_item"
    existing=re.search(r"(?:право|лицензи\w*|договор)\s+(?:уже\s+)?(?:куплен\w*|действ\w*|есть)|уже (?:куп\w*|пользуемся)",s)
    extension=re.search(r"еще один (?:период|срок)|следующ\w* (?:период|срок)|\bпродлить\b",s)
    if existing and extension and not re.search(r"\b(?:не|без)\b",s):return "renew_existing_right"
    return None

def topic_scope(text):
    """Keep a phrase positive only for well-defined idioms in accounts of a lesson."""
    s=normalize(text)
    s=re.sub(r"\bбез ошиб(?:ки|ок)\b","грамотно",s)
    # These are interchangeable illustrations of alloying, not competing purchases.
    s=re.sub(r"\b(хром|никель|марганец|кобальт) или (хром|никель|марганец|кобальт)\b",
             r"легирующие элементы (\1, \2)",s)
    return s
