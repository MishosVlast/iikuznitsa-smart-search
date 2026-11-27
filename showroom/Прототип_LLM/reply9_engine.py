"""One reply, one question, one local fact set for both policies."""
import re
from dataclasses import dataclass
from reply9_rules import inspect_reply, parse, UNSUPPORTED_CONDITION, UNCERTAIN, normalize
from reply9_model import build, lexical, apply, maybe_ambiguous, packet, TEXT_AXES
from reply9_provider import provider, decode
from reply9_semantics import interpretation, explicit_role, topic_scope

@dataclass
class Decision:
    status: str
    groups: list
    documented: list
    route: str
    codes: tuple = ()

def rule_decision(db, groups, axis, reply):
    r=inspect_reply(db,groups,axis,reply)
    if r.status=="unconfirmed":
        normalized=interpretation(axis,reply)
        if normalized:
            proved=inspect_reply(db,groups,axis,normalized)
            if proved.status!="unconfirmed":
                return Decision(proved.status,proved.groups,proved.documented,"local_scope")
        if axis=="role":
            demanded=explicit_role(reply)
            if demanded:
                ctx=build(db,groups,axis,reply)
                status,sub,hits=apply(ctx,[demanded])
                if status!="unconfirmed":return Decision(status,sub,hits,"local_role")
    return Decision(r.status,r.groups,r.documented,"local")

def eligible(ctx):
    if ctx.axis not in TEXT_AXES or maybe_ambiguous(topic_scope(ctx.raw),ctx.axis):
        return False
    s=topic_scope(ctx.raw)
    if UNSUPPORTED_CONDITION.search(s) or UNCERTAIN.search(s):return False
    if re.search(r"доступ\w* для|одновременн\w* доступ|право (?:на|использ)|годится только|документально|перенос в|защищенност|лицензирова",s):return False
    if re.search(r"\d|\b(?:рубл\w*|лицензи\w*|совместим\w*|редакци\w*|академическ\w*|учебн\w* час\w*|часов\w*|поддержк\w*|носител\w*)\b",s):return False
    # A specified model, duration, licence right or quoted title has its own
    # strict typed verifier. A subject cannot substitute for such evidence.
    claims=parse(ctx.axis,s)
    if claims is not None:return all(c.kind=="topic" for c in claims)
    # Two entities can form one concept in a descriptive clause. Do not
    # relax the guard for negation or for a second requested deliverable.
    if re.search(r"(?<!\w)(?:не|без|либо|или|также|еще|обязательно|одновременно|плюс)(?!\w)|[?;]",s):return False
    broad=parse(ctx.axis,s,check_clauses=False)
    return bool(broad) and all(c.kind=="topic" for c in broad) and bool(re.search(
        r"(?:связаны между собой|взаимодействуют|из чего состоит|как это работает)\s*[.!]?$",s))

def grounded(ctx,codes,previous,route):
    if not codes:return previous
    status,remaining,hits=apply(ctx,codes)
    if status=="unconfirmed":return previous
    # A later paraphrase may specialize a grounded result, never discard an
    # explicit constraint or reintroduce an offer already ruled out.
    allowed={s for g in previous.groups for s in g}
    if any(s not in allowed for group in remaining for s in group):return previous
    return Decision(status,remaining,hits,route,tuple(codes))

def local(ctx,base):
    if base.status in ("selected","only_evidenced") or not eligible(ctx):return base
    return grounded(ctx,lexical(ctx),base,"local_concepts")

def consult(ctx,base,*,mode="signals",synthetic=None,allow_public=None,live=False):
    prior=local(ctx,base)
    if prior.status in ("selected","only_evidenced") or not eligible(ctx):
        return prior
    doc=packet(ctx,synthetic if mode=="text" else None)
    if doc is None:return prior
    pay,source=provider(doc,live=live,allow_public=allow_public)
    codes=decode(pay,ctx.options)
    if codes is None:
        return Decision(prior.status,prior.groups,prior.documented,"fallback_"+source,prior.codes)
    improved=grounded(ctx,codes,prior,"model_"+source)
    if improved is prior:
        return Decision(prior.status,prior.groups,prior.documented,"abstain_"+source,prior.codes)
    return improved

def answer_reply(db,groups,axis,reply,*,hybrid=True,live=False):
    base=rule_decision(db,groups,axis,reply)
    ctx=build(db,groups,axis,reply)
    return consult(ctx,base,live=live) if hybrid else local(ctx,base)
