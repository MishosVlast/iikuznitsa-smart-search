"""Question selection uses the buyer's first turn and public facet statistics only."""
import json
import re
from collections import Counter
from ask52_facts import QUESTIONS,question_stats

# Different concepts use different buyer language even when their catalog values overlap.
CUES={
 "topic":r"операци|урок|ремонт|осво|навык|науч|практик|раздел|упражнен|тем[ауы]|при[её]м|работ[уы] руками|отработ",
 "course":r"программ[уаы] обуч|учебн.{0,8}(?:план|программ)|назван.{0,10}курс|методич|дисциплин",
 "purpose":r"задач|рабоч.{0,7}процесс|автоматиз|использовать|для чего|что.{0,6}делать|функци|сценари",
 "edition":r"редакци|конфигураци|линейк|тариф|комплектац|верси",
 "audience":r"организаци|учрежден|кто будет|для кого|студент|возраст|тип покупателя",
 "format":r"поставк|носител|диск|упаковк|электронн|формат|коробк|скачив",
 "role":r"продл|впервые|переход|обновл|прошл.{0,12}лиценз|право|договор|уже куп",
 "term":r"срок|период|длитель|месяц|лет\b|год[ау]?\b|когда законч",
 "level":r"класс|параллел|ступень|уровень|подготовк",
 "quantity":r"сколько|числ|количеств|рабоч.{0,6}мест|пользовател|процессор|серверов",
 "vendor":r"производител|разработчик|вендор|марка",
 "language":r"язык|перевод|локализац",
}

def context(cards,groups):
    names=[c["name"] for c in cards.values()]
    training=sum(bool(re.search(r"курс|учеб|школ|класс|тесты|ос3|умный пол",n,re.I)) for n in names)>len(names)/2
    return {"domain":"training" if training else "software","axes":question_stats(cards,groups)}

def score_axis(ctx,axis):
    s=ctx["axes"][axis];n=s["total"]
    separation=.55*s["unique"]/n+.45*(1-s["mean_remaining"]/n)
    coverage=s["known"]/n
    # Name of a requested edition/course is often unknown early in the conversation.
    burden={"course":.19,"edition":.06,"vendor":.09}.get(axis,0)
    bias=.16 if axis==("topic" if ctx["domain"]=="training" else "purpose") else 0
    return separation*coverage-burden+bias

def rule_axis(opening,ctx):
    axes=ctx["axes"]
    if not axes:return None
    words=opening.casefold()
    def value(axis):
        # A stated inability to provide a particular fact should lower its rank.
        hits=list(re.finditer(CUES[axis],words))
        def denied(hit):
            return bool(re.search(r"(?:не знаю|не помню|не назову|не подскажу|не разбираюсь в)\s+(?:[а-я]+\s+){0,2}$",words[max(hit.start()-45,0):hit.start()]) or
                re.match(r".{0,12}?\sне (?:знаю|помню|назову|подскажу)",words[hit.end():]))
        cue=sum(-.85 if denied(h) else .55 for h in hits)
        return score_axis(ctx,axis)+max(-.85,min(.75,cue))
    return max(axes,key=value)

def first_axis(ctx):
    return next((axis for axis in ("edition","purpose","role","vendor","format","term","topic","course","audience","level","quantity","language") if axis in ctx["axes"]),None)

def choose(raw,finish,opening,ctx):
    default=rule_axis(opening,ctx)
    if finish!="stop":return default,"fallback"
    try:
        obj=json.loads(raw)
        if isinstance(obj,dict) and set(obj)=={"axis"} and isinstance(obj["axis"],str) and obj["axis"] in ctx["axes"]:
            return obj["axis"],"model"
    except (ValueError,TypeError):pass
    return default,"fallback"

def options_preview(cards,groups,axis,limit=3):
    from ask52_facts import values
    freq=Counter()
    for g in groups:freq.update({v for sku in g if sku in cards for v in values(cards[sku],axis)})
    # Short non-overlapping examples help the buyer answer without a long product listing.
    return [v for v,n in sorted(freq.items(),key=lambda pair:(len(pair[0]),pair[0].casefold()))
            if n<len(groups) and len(v)<=55][:limit]

def ask(opening,ctx,raw=None,finish=None):
    axis,route=choose(raw,finish,opening,ctx)
    return dict(axis=axis,question=QUESTIONS[axis] if axis else None,route=route)

def final_axis(opening,ctx,axis):
    """Offer the learnable skill rather than asking a trainee for a curriculum code."""
    if not axis:return None
    s=opening.casefold()
    training=ctx["domain"]=="training" or bool(re.search(r"урок|учител|ученик|учебн|преподавател|учени[яе]|заняти",s))
    if training and "topic" in ctx["axes"]:
        mentions_title=re.search(r"(?:знаю|помню|запомнил\w*)\s+(?:короткое\s+|точное\s+)?название",s)
        if axis in ("purpose","course") and not mentions_title:return "topic"
        if axis in ("format","audience") and not re.search(CUES[axis],s) and re.search(r"урок|навык|содержани|раздел|практик|тем[ау]|дисциплин",s):
            return "topic"
    return axis
