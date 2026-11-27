"""Local consult session. Candidate identity and budget are checked again on the second turn."""
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from ask52_run import OUT
from ask52_facts import QUESTIONS,values,read_cards
from ask52_policy import context,choose,rule_axis,final_axis
from ask52_match import ground,typed
from ask52_concepts import LABELS,option_groups
from ask52_provider import code_for,request,opening_signals
from scale300_index import open_index,options
from scale300_search import rank,verified

def menu(cards,groups,axis,limit=6):
    seen=defaultdict(lambda:defaultdict(list))
    labels={}; full={c["name"].strip().casefold() for c in cards.values()}
    for j,g in enumerate(groups):
        for sku in g:
            if sku not in cards:continue
            for label in values(cards[sku],axis):
                key=label.strip().casefold()
                if axis=="term":
                    terms=typed(label,"term")
                    if len(terms)==1:
                        _,n=next(iter(terms))
                        key=label=(f"{n} мес." if n else "бессрочно")
                if len(key)<2 or len(key)>54 or key in full or key==sku or key.isnumeric():continue
                labels.setdefault(key,label)
                if sku not in seen[key][j]:seen[key][j].append(sku)
    useful={k:m for k,m in seen.items() if 0<len(m)<len(groups)}
    ranked=sorted(useful,key=lambda k:(len(useful[k]),len(k),k))
    # Cover different groups before spending another slot on the same family.
    order=[];covered=set()
    for k in ranked:
        if set(useful[k])-covered:
            order.append(k);covered.update(useful[k])
    order.extend(k for k in ranked if k not in order)
    return {labels[k]:list(useful[k].values()) for k in order[:limit]}

def apply_button(cards,groups,axis,shown,label):
    if label not in shown:return "unknown",groups
    result=shown[label]
    if axis not in ("topic","course"):
        covered={sku for g in result for sku in g}
        if any(not (set(g)&covered) and any(not values(cards[s],axis) for s in g if s in cards) for g in groups):
            return "unsupported",groups
    return ("selected" if len(result)==1 else "narrowed"),result

def expanded_menu(cards,groups,axis):
    result=menu(cards,groups,axis,limit=1000)
    if axis not in ("topic","course","purpose"):return result
    # Every label is corroborated on the named subset; equal labels union all
    # evidenced offers, including alternate literal spellings.
    existing={v.casefold():v for v in result}
    for code,sub in option_groups(cards,groups,axis).items():
        label=existing.get(LABELS[code].casefold(),LABELS[code])
        allowed={sku for g in sub for sku in g}|{sku for g in result.get(label,[]) for sku in g}
        sub=[[sku for sku in g if sku in allowed] for g in groups]
        filtered=[g for g in sub if g]
        if len(filtered)<len(groups):result[label]=filtered
        else:result.pop(label,None)
    return result

def start(db,product,opening,method="rules",record=None,live=False,expanded=False,question_policy="classic"):
    if question_policy in ("trio","relay"):
        from trio_catalog import search_menu
        groups=search_menu(db,product)
    else:
        with closing(open_index()) as index:groups=options(index,product)
    cards=read_cards(db,groups)
    groups=[[s for s in g if s in cards] for g in groups];groups=[g for g in groups if g]
    base=dict(groups=groups,cards=cards,question=None,axis=None,buttons={},route="local")
    if question_policy=="relay":
        from relay_policy import requires_external_fact
        if requires_external_fact(opening):base["pending_commercial_fact"]=True
    if len(groups)<2:return base
    if (question_policy in ("trio","relay") and "курс" in opening.casefold() and
            all("курс" in c["name"].casefold() for c in cards.values())):
        base.update(axis="topic",question="Кто будет учиться и какую задачу этому человеку предстоит выполнять?",
                    buttons=expanded_menu(cards,groups,"topic") if expanded else menu(cards,groups,"topic"))
        return base
    ctx=context(cards,groups)
    if not ctx["axes"]:
        if question_policy in ("evidence","protected6","role_gate","role_gate_review","recipient","trio","relay"):
            from reply9_question import apply_question
            return apply_question(base,opening,expanded)
        return base
    pay=record or {}
    if method=="signals":pay,base["route"]=request("free_question",opening_signals(opening,ctx),live)
    if method=="rules":axis=rule_axis(opening,ctx)
    else:
        axis,origin=choose(pay.get("raw"),pay.get("finish"),opening,ctx)
        if method!="signals":base["route"]=origin
    axis=final_axis(opening,ctx,axis)
    if axis:base.update(axis=axis,question=QUESTIONS[axis],buttons=expanded_menu(cards,groups,axis) if expanded else menu(cards,groups,axis))
    if question_policy in ("evidence","protected6","role_gate","role_gate_review","recipient","trio","relay"):
        from reply9_question import apply_question
        return apply_question(base,opening,expanded)
    return base

def finish(db,session,text="",button=None,live=False,hybrid=True,price_plan=None,answer_policy="classic"):
    groups=session["groups"];axis=session["axis"];cards=session["cards"]
    details={}
    if answer_policy=="relay":
        from relay_policy import requires_external_fact
    if answer_policy=="relay" and (session.get("pending_commercial_fact") or requires_external_fact(text)):
        status,selected="unconfirmed",groups
        details["answer_route"]="commercial"
    elif len(groups)==1:status,selected="selected",groups
    elif axis is None:status,selected="unknown",groups
    elif button is not None:status,selected=apply_button(cards,groups,axis,session["buttons"],button)
    elif answer_policy in ("role_gate","role_gate_review","recipient","trio","relay"):
        if answer_policy=="relay":
            from relay_policy import decide as relay
            _,_,decision,trace=relay(db,groups,axis,text,live=live,warm=True,use_model=hybrid)
        elif answer_policy=="trio":
            from trio_policy import decide as trio
            _,_,decision,trace=trio(db,groups,axis,text,live=live,warm=True,use_model=hybrid)
        elif answer_policy=="recipient":
            from recipient_policy import decide as recipient
            _,_,decision,trace=recipient(db,groups,axis,text,live=live,warm=True,use_model=hybrid)
        else:
            if answer_policy=="role_gate_review":
                from role_gate_review import review as decide
            else:
                from role_gate import decide
            _,decision,trace=decide(db,groups,axis,text,live=live,warm=True,use_model=hybrid)
        status,selected=decision.status,decision.groups
        details=dict(documented=decision.documented,answer_route=decision.route,model_record=trace.get("origin"))
        if answer_policy=="relay":
            details["relay_reason"]=trace["reason"]
            details["learner_label"]=trace.get("learner") or trace.get("parsed",{}).get("learner")
    elif answer_policy=="protected6":
        from private6_service import evaluate
        _,_,decision,trace,encoder=evaluate(db,groups,axis,text,hybrid=hybrid,live=live)
        status,selected=decision.status,decision.groups
        details=dict(documented=decision.documented,answer_route=decision.route,encoder=encoder,
                     model_record=trace.get("origin"))
    elif answer_policy=="evidence":
        from reply9_private import interpret,interpret_local
        from reply9_model import build
        from reply9_engine import rule_decision
        ctx=build(db,groups,axis,text)
        base=rule_decision(db,groups,axis,text)
        decision=interpret(ctx,base,live)[1] if hybrid else interpret_local(ctx,base)[0]
        status,selected=decision.status,decision.groups
        details=dict(documented=decision.documented,answer_route=decision.route)
    else:
        hook=(lambda doc:code_for(doc,False)) if hybrid else None
        status,selected=ground(db,groups,axis,text,hook)
    priced=None
    if status=="selected" and price_plan:
        rows=verified(db,selected[0]);priced=rank(rows,price_plan)
    return dict(status=status,remaining=selected,priced=priced,**details)

def recorded(ix):
    with closing(sqlite3.connect((OUT/"live.sqlite").as_uri()+"?mode=ro",uri=True)) as d:
        r=d.execute("select payload from calls where variant='base' and id=?",(ix,)).fetchone()
    return json.loads(r[0]) if r and r[0] else {}

def explain_remaining(session,result):
    """Name an observed distinction without posing another question or asserting a match."""
    gs=result["remaining"];cards=session["cards"];axis=session["axis"]
    if len(gs)<2:return ""
    captions=dict(topic="тема занятия",course="учебная программа",purpose="назначение",edition="редакция",
        audience="тип покупателя",format="поставка",role="тип лицензии",term="срок лицензии",
        level="уровень обучения",quantity="число мест или единиц",vendor="производитель",language="язык")
    candidates=[]
    for a in QUESTIONS:
        opts=menu(cards,gs,a,limit=4)
        if len(opts)>=2:
            # Prefer a genuinely different comparison when the previous answer
            # narrowed the set. Keep examples from distinct groups when possible.
            labels=[];first=None
            for label,sub in opts.items():
                key=frozenset(s for g in sub for s in g)
                if first is None:first=key;labels.append(label)
                elif key!=first:labels.append(label);break
            if len(labels)==2:candidates.append((a,labels))
    if not candidates:
        return "В доступных признаках карточек нет достаточного различия. Для точного выбора пригодится артикул из исходной заявки."
    a,labels=next(((k,v) for k,v in candidates if k!=axis),candidates[0])
    return f"У оставшихся карточек различается {captions[a]}. В каталоге встречаются варианты «{labels[0]}» и «{labels[1]}»."
