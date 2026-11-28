"""Local name recovery for the immutable Softline snapshot, shared by both search modes."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re
import threading
import unicodedata

RU = "йцукенгшщзхъфывапролджэячсмитьбюё"
EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,." + chr(96)
KEYS = str.maketrans(RU + EN, EN + RU)
VISUAL = str.maketrans("асеорхукмнт", "aceopxykmht")
INTRO = re.compile(r"^(?:(?:здравствуйте|добрый день|подскажите|пожалуйста|где купить|ищу|покажите|есть ли у вас)[,!.: ]+)+",re.I)
TAIL = re.compile(r"(?:[.?!, ]+подскажите,? есть в наличии\??|\s+срочн[оа])$",re.I)
LOCK = threading.Lock()
INDEX = {}


def words(text):
    return tuple(re.findall(r"[a-zа-яё0-9]+",unicodedata.normalize("NFKC",text).casefold().replace("ё","е")))


def removed(word):
    return {word[:i]+word[i+1:] for i in range(len(word))}


class Names:
    def __init__(self, db):
        self.heads = defaultdict(dict)
        self.postings = defaultdict(set)
        self.edits = defaultdict(set)
        self.double_deletions = defaultdict(set)
        self.visual = defaultdict(set)
        self.prefix = defaultdict(set)
        for sku,group,title in db.execute("SELECT id,group_id,name FROM offers WHERE available=1 AND group_id IS NOT NULL ORDER BY id"):
            head = re.split(r"[,(:;]",title,1)[0].strip() or title
            key = words(head)
            if key:
                self.heads[key].setdefault(group,(head,sku))
        for key in self.heads:
            for word in set(key):
                self.postings[word].add(key)
        for word in self.postings:
            if word.isalpha() and 3<=len(word)<=48:
                self.visual[word.translate(VISUAL)].add(word)
                for sig in removed(word):
                    self.edits[sig].add(word)
                if len(word)>=6:
                    for i in range(len(word)-1):
                        self.double_deletions[word[:i]+word[i+2:]].add(word)
                for n in range(3,len(word)):
                    self.prefix[word[:n]].add(word)

    def choices(self,w):
        if not w.isalpha() or len(w)<3:
            return {w}
        opts={w,w.translate(KEYS)} | self.visual.get(w.translate(VISUAL),set())
        if w not in self.postings and len(w)>=4:
            opts.update(self.edits.get(w,()))
            opts.update(self.double_deletions.get(w,()))
            for sig in removed(w):
                if sig in self.postings:opts.add(sig)
                opts.update(self.edits.get(sig,()))
        return opts & self.postings.keys()

    def resolve(self,text):
        clean=TAIL.sub("",INTRO.sub("",text)).strip()
        forms=[clean]
        if clean!=text and clean.endswith(" для работы"):
            forms.append(clean[:-len(" для работы")])
        for form in forms:
            variants=[form,form.translate(KEYS)]
            for token in re.finditer(r"[^\s]+",form):
                if not any(c.isdigit() for c in token[0]):
                    variants.append(form[:token.start()]+token[0].translate(KEYS)+form[token.end():])
            for variant in variants:
                key=words(variant)
                if key in self.heads:
                    return self.heads[key]
            key=words(form)
            if not 1<=len(key)<=24:continue
            sets=[self.choices(w) for w in key]
            if not all(sets):continue
            smallest=min(sets,key=lambda s:sum(len(self.postings[w]) for w in s))
            candidates=set().union(*(self.postings[w] for w in smallest))
            matches={}
            matching_titles=0
            for title in candidates:
                if len(title)==len(key) and all(w in s for w,s in zip(title,sets)):
                    matching_titles+=1
                    if matching_titles>1:break
                    matches=self.heads[title]
            if matching_titles==1:return matches
        prefix=words(clean)
        if len(prefix)==1 and len(prefix[0])>=4:
            hits={}
            expansions=set(self.prefix.get(prefix[0],()))
            if prefix[0] in self.postings:expansions.add(prefix[0])
            for w in expansions:
                for key in self.postings[w]:
                    hits.update(self.heads[key])
                    if len(hits)>1:return {}
            return hits
        return {}


def index(db):
    path=db.execute("PRAGMA database_list").fetchone()[2]
    if not path:return Names(db)
    stat=Path(path).stat()
    key=(path,stat.st_ino,stat.st_size,stat.st_mtime_ns)
    with LOCK:
        if key not in INDEX:
            INDEX.clear()
            INDEX[key]=Names(db)
        return INDEX[key]


def known_heading(db,query):
    tokens=words(query)
    if not 1<=len(tokens)<=24:return False
    heads=index(db).heads
    if tokens in heads:return True
    for i,word in enumerate(tokens):
        if not word.isalpha() or len(word)>48:continue
        for j in range(len(word)-1):
            if word[j]==word[j+1]:continue
            swap=word[:j]+word[j+1]+word[j]+word[j+2:]
            if tokens[:i]+(swap,)+tokens[i+1:] in heads:return True
    return False


def is_catalog_title(query, cards):
    # A literal catalogue heading may itself contain another product and a role.
    # Preserve stock ranking when all words match, allowing one adjacent swap.
    asked=words(query)
    for card in cards:
        title=words(re.split(r"[,(:;]",card["name"],1)[0])
        if asked==title:return True
        if len(asked)!=len(title):continue
        diff=[(a,b) for a,b in zip(asked,title) if a!=b]
        if len(diff)!=1:continue
        a,b=diff[0]
        if not (a.isalpha() and b.isalpha() and len(a)==len(b)):continue
        positions=[i for i in range(len(a)) if a[i]!=b[i]]
        if len(positions)==2:
            i,j=positions
            if j==i+1 and a[i]==b[j] and a[j]==b[i]:return True
    return False


def fragment_guidance(names,tokens,result):
    if len(tokens)!=1:return
    prefix=tokens[0]
    if not prefix.isalpha() or len(prefix)<3 or tokens in names.heads:return
    completions=set(names.prefix.get(prefix,()))
    if not completions:return
    if prefix in names.postings:completions.add(prefix)
    titles=set().union(*(names.postings[w] for w in completions))
    if not titles:return
    prompt="По этому фрагменту подходят разные названия. Добавьте производителя или ещё одно слово из названия."
    options=[]
    if len(titles)<=8:
        options=sorted({next(iter(names.heads[title].values()))[0] for title in titles})
    elif len(completions)<=6:
        options=sorted(completions)
    result["candidate_queries"]=[option for option in options if words(option)!=(prefix,)]
    result["spelling_prompt"]=prompt
    result["consultation_note"]=prompt
    if not result["results"]:result["status"]="needs_more_letters"


def improve(db,query,original,**kwargs):
    from fragment_search import apply,plan
    match,_=plan(index(db),query,db) if not kwargs and 3<=len(query)<=240 else (None,False)
    if match and len(match)<=4:
        from search_b import interpret
        _,sku=next(iter(match.values()))
        result=original(db,sku)
        result=dict(result,interpretation=interpret(query),recommendation={"status":"base_not_confirmed"})
    else:
        result=original(db,query,**kwargs)
    result=apply(db,query,result,original,kwargs)
    if result.get("fragment_count"):return result
    if result.get("clarification") or result.get("offer_question") or query.strip().isdecimal():
        return result
    if result["results"]:
        tokens=words(query)
        if (len(tokens)==1 and len(tokens[0])>=3 and tokens[0].isalpha() and
            result["interpretation"]["mode"] not in ("exact_id","vendor_code") and not kwargs):
            fragment_guidance(index(db),tokens,result)
        return result
    names=index(db)
    match=names.resolve(query)
    if match:
        head,sku=next(iter(match.values()))
        new=original(db,head,**kwargs) if head!=query else result
        if len(match)>1:
            if len(match)>4:
                # The heading alone cannot specify one family. Keep representative
                # offers as labelled choices instead of making a purchase decision.
                choices={}
                for _,representative in match.values():
                    row=db.execute("SELECT name FROM offers WHERE id=? AND available=1",(representative,)).fetchone()
                    if row:choices[representative]=f"{row[0]} · SKU {representative}"
                result["candidate_queries"]=list(choices)
                result["candidate_labels"]=choices
                result["consultation_note"]=f"Под названием «{head}» найдено семейств: {len(match)}. Какую поставку вы ищете? Можно уточнить редакцию в строке поиска."
                return result
            representatives={}
            for card in new["results"]:
                if card.get("group_id") in match:
                    representatives.setdefault(card["group_id"],card)
            for group,(_,representative) in match.items():
                if group not in representatives:
                    cards=original(db,representative,**kwargs)["results"]
                    if cards and cards[0].get("group_id")==group:
                        representatives[group]=cards[0]
            if not representatives:return result
            # An existing recommendation refers to the original list of base offers.
            new=dict(new,results=list(representatives.values()),choose_offer=True,
                     status="ok",candidate_count=len(representatives),
                     recommendation={"status":"base_not_confirmed"})
        elif not new["results"] or new["results"][0].get("group_id") not in match:
            new=original(db,sku,**kwargs)
            new["choose_offer"]=True
        new["spelling_query"]=head
        if query.casefold().rstrip().endswith(" для работы"):
            new["consultation_note"]="Название найдено. Проверьте условия коммерческого использования выбранной лицензии."
        return new
    for token in re.finditer(r"[^\W\d_]{4,}",query.casefold()):
        w=token[0]
        if w in names.postings:continue
        variants=sorted(names.edits.get(w,()))
        if 2<=len(variants)<=3:
            result["candidate_queries"]=[query[:token.start()]+v+query[token.end():] for v in variants]
            break
    if not result.get("candidate_queries"):
        fragment_guidance(names,words(query),result)
    return result


def search(db,query,**kwargs):
    from search_c import search as original
    return improve(db,query,original,**kwargs)

# Pronunciations used for the ten pilot families. A repair changes a name span only.
SPOKEN = (
 ("астр люнх","astra linux"),("астр лнюх","astra linux"),
 ("астра линукс","astra linux"),("астр линух","astra linux"),
 ("майкрософт офис","microsoft office"),("майкрософт","microsoft"),
 ("касперский смол офис секьюрити","kaspersky small office security"),
 ("касперский смол офис секюрити","kaspersky small office security"),
 ("крипто про ссп","крипто про csp"),("крипто про csp","крипто про csp"),
 ("макс патрол","max patrol"),
 ("анидеск","anydesk"),("энидеск","anydesk"),("андеск","anydesk"),
 ("кибер бэкап","кибер бэкап"),("сканер вс","сканер-вс"),
 ("kaspersky small office security","kaspersky small office security"),
 ("майкрософт офис для дома и бизнеса","microsoft office для дома и бизнеса"),
 ("криптопро цсп","криптопро csp"),
)
from difflib import SequenceMatcher

@lru_cache(maxsize=8192)
def similarity(w, ref):
    if w==ref:return 1.
    return SequenceMatcher(None,w,ref,autojunk=False).ratio()

@lru_cache(maxsize=1024)
def spoken_name(query, *, installed=False):
    from catalog_terms import within_edits
    repairs = {"майкрасофт":"майкрософт","маикрасофт":"майкрософт","офес":"офис",
               "дамо":"дома","бизнаса":"бизнеса","палдление":"продление",
               "лецензия":"лицензия","облачныи":"облачный","еnterprise":"enterprise",
               "пэрсанальный":"персональный","новя":"новая"}
    query=re.sub(r"\w+",lambda m:repairs.get(m[0].casefold(),m[0]),query)
    spans=list(re.finditer(r"[^\s]+",query))
    options=[]
    for pronunciation,replacement in SPOKEN:
        refs=pronunciation.split()
        for i in range(len(spans)-len(refs)+1):
            scores=[]
            for m,ref in zip(spans[i:],refs):
                raw=m.group().casefold().strip('.!?')
                values=(raw,raw.translate(KEYS),raw.replace('c','с').replace('e','е'))
                scores.append(max(similarity(v,ref) for v in values))
            score=sum(scores)/len(scores)
            # In an installed-product answer, an exact first word can anchor
            # two transcription errors in the adjacent, longer name word.
            anchored = (installed and len(refs)==2 and scores[0]==1 and len(refs[1])>=6
                        and within_edits(spans[i+1][0].casefold().strip(".,!?"),refs[1],2))
            if (anchored or min(scores)>=.68 or (len(refs)>=4 and scores[0]==1 and sum(x>=.72 for x in scores)>=3)) and score>=(.76 if len(refs)>=4 and scores[0]==1 else .83 if len(refs)>1 else .84):
                options.append((score,len(refs),replacement,spans[i].start(),spans[i+len(refs)-1].end()))
    if not options:return query
    score,n,word,a,b=max(options)
    if any(other!=word and width==n and abs(s-score)<.04 for s,width,other,_,_ in options):return query
    return query[:a]+word+query[b:]
