"""Dereference a stated buyer choice locally; keep the chosen action and its object together."""
import re
from ask52_concepts import norm

ENUM=re.compile(r"(?:два примера|две работы|две операции|две задачи|два варианта|две темы|обсудили и)\s*:?\s*(.+?)[.!?](.*)",re.S)
ORDINAL=re.compile(r"\b(перв\w*|втор\w*)\b")
ENDORSE=re.compile(r"\b(?:нуж\w*|выбра\w*|утверди\w*|заказа\w*|берем|беру|покупаем|согласовали|остановились)\b")
NEG=re.compile(r"\bне\b|отлож|обсужден|потом|в запас|вычерк|отмен|на будущее")
def selected_reference(text):
    s=norm(text)
    # Return only the current non-commercial educational/software task.
    if re.search(r"\d|договор|рубл|бюджет|совместим|лиценз|срок|только если|при условии|одновремен|заодно|плюс",s):
        return None
    responsibility=re.search(r"за ([^,.!?]+?) отвеча(?:ет|ю) (наставник|я|коллега),? за ([^,.!?]+?) отвеча(?:ет|ю) (наставник|я|коллега)",s)
    if responsibility and responsibility[2]!=responsibility[4] and re.search(r"(?:для себя|для своего доклада)",s):
        slots={responsibility[2]:responsibility[1],responsibility[4]:responsibility[3]}
        if "я" in slots:return slots["я"],[v for k,v in slots.items() if k!="я"],"assigned_actor"
    numbered=re.search(r"(?:спросили|обсудили),? (.+?) и (.+?)[.!?] (перв\w*|втор\w*) вопрос взял я",s)
    if numbered and re.search(r"для своего|для себя",s):
        items=[numbered[1],numbered[2]];chosen=0 if numbered[3].startswith("перв") else 1
        return items[chosen],[items[1-chosen]],"assigned_ordinal"
    # Link temporary labels locally. Neither the labels nor a customer name
    # are included among the outbound observations.
    labels=re.search(r"в (белом|синем|зеленом|красном) ([^,.!?]+), в (белом|синем|зеленом|красном) ([^,.!?]+)[.!?] мне поручили (белый|синий|зеленый|красный)",s)
    if labels and labels[1]!=labels[3]:
        roots={"белом":"бел","синем":"син","зеленом":"зелен","красном":"красн"}
        if labels[5].startswith(roots[labels[1]]):return labels[2],[labels[4]],"assigned_label"
        if labels[5].startswith(roots[labels[3]]):return labels[4],[labels[2]],"assigned_label"
    time=re.search(r"пока (.+?), потом (?:будут )?(.+?)[.!?]",s)
    if time and re.search(r"про то, что уже есть|для текущего оборудования",s):
        return time[1],[time[2]],"current_state"
    enum=ENUM.search(s)
    if enum:
        items=re.split(r";\s*|,\s*и\s+|\s+и\s+",enum[1],maxsplit=1)
        if len(items)==2 and all(x.strip() for x in items):
            yes=set();no=set()
            for part in re.split(r"[.;!?]|,\s*(?:а|но)\s+",enum[2]):
                ordinals=ORDINAL.findall(part)
                if len(ordinals)!=1:continue
                index=0 if ordinals[0].startswith("перв") else 1
                if NEG.search(part):no.add(index)
                elif ENDORSE.search(part):yes.add(index)
            if len(yes)==1 and not (yes&no):
                n=next(iter(yes));return items[n].strip(),[items[1-n].strip()],"ordinal"
    # Two owner roles and an explicit purchase beneficiary are all required.
    ownership=re.search(r"у (нас|партнера) (.+?),\s*у (нас|партнера) (.+?)[.!?]",s)
    if ownership and ownership[1]!=ownership[3]:
        who=re.search(r"(?:закупаем|покупаем|заказываем) для (нас|партнера)\b",s[ownership.end():])
        if who:
            entries={ownership[1]:ownership[2],ownership[3]:ownership[4]}
            key=who[1];return entries[key],[v for k,v in entries.items() if k!=key],"beneficiary"
    return None
