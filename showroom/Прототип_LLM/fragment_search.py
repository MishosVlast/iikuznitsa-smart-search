"""Resolve catalogue prefixes and ask for the missing product or manufacturer."""
import re

FILLER={'производитель','бренд','это','от','нужен','нужна','нужно','мне','именно','кажется','программа','программное','обеспечение'}

INFLECTED_ROOTS=("лиценз","постоян","коробочн","сетев","локальн","техническ","поддержк","обновлен","продлен","коммерческ","некоммерческ","учетн","запис","образовательн")
PREPOSITIONS={"по","на","от","за","до","из","не","ни","но","то","со","мы","он","ее","ей","во","об"}

def matches_word(token,clue):
    if clue.isdecimal():return token==clue
    if token.startswith(clue):return True
    if clue.startswith(INFLECTED_ROOTS) and token.startswith(INFLECTED_ROOTS):
        from catalog_terms import russian_stems
        return bool(russian_stems(token)&russian_stems(clue))
    return False

def reply_words(names,reply):
    from shop_search import words
    return {w for w in words(reply) if w not in FILLER and
            (len(w)>=3 or w.isdecimal() or (len(w)==2 and w in names.postings and w not in PREPOSITIONS))}

def candidates(names,query):
    from shop_search import words
    tokens=tuple(w for w in words(query) if w not in FILLER)
    if not 1<=len(tokens)<=12 or any(len(w)<3 and not w.isdecimal() for w in tokens):return None
    if tokens in names.heads and len(tokens)>1:return None
    sets=[];incomplete=False
    for token in tokens:
        exact=set(names.postings.get(token,()))
        extensions=names.prefix.get(token,())
        expanded=set().union(*(names.postings[w] for w in extensions)) if extensions else set()
        incomplete|=bool(extensions) and (len(tokens)==1 or not exact)
        sets.append(exact|expanded)
    if not incomplete or not all(sets):return None
    titles=set.intersection(*sets)
    if not titles:return None
    groups={}
    for title in sorted(titles):
        for group,card in names.heads[title].items():groups.setdefault(group,card)
    return groups

def plan(names,query,db=None):
    from shop_search import words
    initial,sep,reply=query.partition(" :: ")
    match=candidates(names,initial)
    if not match or not sep:return match,False
    code=re.fullmatch(r"(?:sku|артикул)?[ :№]*([0-9]{5,})[.!]?",reply.split(" :: ")[-1].strip(),re.I)
    if code and db is not None:
        previous,separator,_=reply.rpartition(" :: ")
        allowed=match
        if separator:
            previous_match,_=plan(names,initial+" :: "+previous,db)
            if previous_match:allowed=previous_match
        row=db.execute("SELECT id,group_id,name FROM offers WHERE id=? AND available=1",(code[1],)).fetchone()
        if row and row[1] in allowed:return {row[1]:(row[2],row[0])},False
        return allowed,True
    if re.search(r"нет в каталоге|в каталоге нет",reply.casefold()):return match,True
    turns=reply.split(" :: ")
    if len(turns)>1:
        meaningful=[turn for turn in turns if not re.search(r"не (?:помню|знаю)|неизвестн",re.split(r"[,.;!?]",turn.casefold(),1)[0])]
        if meaningful:reply=" ".join(meaningful)
    opening=re.split(r"[,.;!?]",reply.casefold(),1)[0]
    if re.search(r"не (?:помню|знаю)|неизвестн",opening):return match,True
    initial_tokens=[w for w in words(initial) if w not in FILLER]
    possible=[]
    for title,groups in names.heads.items():
        if not all(any(t.startswith(w) for t in title) for w in initial_tokens):continue
        for group,card in groups.items():
            if group in match:possible.append((title,group,card))
    # Preserve a sufficient answer on the concise headings before considering
    # additional words in full offer descriptions.
    head_tokens=reply_words(names,reply)
    head_clues={w for w in head_tokens if any(any(matches_word(t,w) for t in title) for title,_,_ in possible)}
    if head_clues and len(head_tokens)<=2:
        if any(re.search(r"\b(?:не|кроме|без)\s+(?:от\s+)?"+re.escape(w)+r"\b",reply.casefold()) for w in head_clues):return match,True
        concise={}
        for title,group,card in possible:
            if all(any(matches_word(t,w) for t in title) for w in head_clues):
                concise.setdefault(group,card)
        if 1<=len(concise)<=4:return concise,False
    if db is not None:
        groups=list(match)
        for offset in range(0,len(groups),500):
            selected=groups[offset:offset+500]
            placeholders=",".join("?" for _ in selected)
            for sku,group,full in db.execute(f"SELECT id,group_id,name FROM offers WHERE available=1 AND group_id IN ({placeholders})",selected):
                possible.append((words(full),group,(full,sku)))
    reply_tokens=reply_words(names,reply)
    clues={w for w in reply_tokens if any(any(matches_word(t,w) for t in title) for title,_,_ in possible)}
    if any(re.search(r"\b(?:не|кроме|без)\s+(?:от\s+)?"+re.escape(w)+r"\b",reply.casefold()) for w in clues):
        return match,True
    if not clues:return match,True
    narrowed={}
    for title,group,card in possible:
        if all(any(matches_word(t,w) for t in title) for w in clues):narrowed.setdefault(group,card)
    return (narrowed,False) if narrowed else (match,True)

def question_for(match,refined):
    from shop_search import words
    headings={head for head,_ in match.values()}
    common=set.intersection(*(set(words(h)) for h in headings)) if headings else set()
    terms={}
    for group,(head,_) in match.items():
        for token in set(words(head))-common:
            if len(token)>=3 and not token.isdecimal() and token not in FILLER:
                terms.setdefault(token,set()).add(group)
    useful=[w for w,groups in terms.items() if 0<len(groups)<len(match)]
    useful.sort(key=lambda w:(abs(len(terms[w])-len(match)/2),w))
    examples=", ".join(useful[:5])
    if examples:
        return f"Какой продукт или редакция вам нужны? В совпадениях встречаются {examples}."
    return "Какой продукт, редакция или назначение вам нужны? Одного производителя пока недостаточно." if refined else "Уточните производителя и название продукта или редакцию."

def apply(db,query,raw,original,kwargs):
    from shop_search import index
    match,unanswered=plan(index(db),query,db)
    if not match:return raw
    if " :: " in query:
        from search_b import interpret
        raw=dict(raw,interpretation=interpret(query.partition(" :: ")[0]))
    # Exact articles, explicit choices and existing licence questions retain their route.
    if kwargs or raw['interpretation']['mode']=='exact_id' or raw.get('clarification'):return raw
    if raw.get('offer_question'):
        if len(match)<=4:return raw
        # Establish the product before asking about the licence of one incidental match.
        raw=dict(raw)
        raw.pop('offer_question',None)
    if raw['interpretation']['mode']=='vendor_code':
        unanswered=True
    remaining=len(match)
    question=None
    if remaining>4 or unanswered:
        question=question_for(match," :: " in query and not unanswered)
    else:
        cards={}
        for card in raw['results']:
            if card.get('group_id') in match:cards.setdefault(card['group_id'],card)
        for group,(_,sku) in match.items():
            if group not in cards:
                found=original(db,sku,**kwargs)['results']
                if found and found[0].get('group_id')==group:cards[group]=found[0]
        if cards:
            raw=dict(raw,results=list(cards.values()),status='ok',candidate_count=len(cards),
                     recommendation={'status':'base_not_confirmed'})
    raw['fragment_count']=remaining
    raw['fragment_question']=question
    raw.pop('candidate_queries',None)
    raw.pop('candidate_labels',None)
    raw.pop('spelling_prompt',None)
    if question and remaining>4 and " :: " in query:
        rows=[]
        for _,sku in match.values():
            row=db.execute("SELECT id,name,params,price,currency FROM offers WHERE id=? AND available=1",(sku,)).fetchone()
            if row:rows.append(tuple(row))
        if len(rows)==remaining and len({(r[1],r[2],r[4]) for r in rows})==1:
            question=f"Название определено. В каталоге {remaining} поставок с одинаковыми названием и параметрами, но разными артикулами и ценами. Какой артикул указан в ваших документах?"
            raw["fragment_question"]=question
            raw["candidate_queries"]=[r[0] for r in rows]
            raw["candidate_labels"]={r[0]:f"SKU {r[0]} · {r[3]} ₽" for r in rows}
            raw["fragment_same_name"]=True
    if question:
        raw['consultation_note']=question
        # Useful examples express alternatives without claiming one purchase is known.
        examples=sorted({head for head,_ in match.values()})
        if len(examples)<=8 and not raw.get('fragment_same_name'):raw['candidate_queries']=examples
    else:
        raw.pop('consultation_note',None)
    return raw
