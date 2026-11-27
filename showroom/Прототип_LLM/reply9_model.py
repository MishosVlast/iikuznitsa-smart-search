"""Interpret a reply; choose offers only from locally witnessed claims on the same row."""
import re
from dataclasses import dataclass
from ask52_facts import read_cards,values
from ask52_match import typed
from ask52_concepts import TOPIC,norm
from reply9_vocabulary import SUBJECTS,PURPOSE,ROLES,EDITIONS,FORMATS,MEASURES,signal_codes,BUYER_TOPICS
from reply9_rules import subject_labels
from reply9_semantics import topic_scope

TEXT_AXES={"topic","course","purpose"}
def matches(text,patterns):
    return {k for k,pattern in patterns.items() if re.search(pattern,norm(text),re.I)}
def evidence(card,axis,reply):
    text=card["name"];facet=" ".join(values(card,axis))
    if axis in TEXT_AXES:
        tags=set().union(*(matches(label,SUBJECTS) for label in subject_labels(card,axis)))|matches(text,PURPOSE)
        # A broad family head (e.g. materials science) describes all variants.
        # It cannot on its own certify one of them; intersect the observed set below.
        return tags
    if axis=="role":
        specific=matches(text,ROLES)-{"full_version_item"}
        return specific or matches(facet+" "+text,ROLES)
    if axis=="edition":return matches(facet+" "+text,EDITIONS)
    if axis=="format":return matches(facet,FORMATS)
    if axis in ("level","quantity","term"):
        needed=typed(reply,axis)
        actual=set().union(*(typed(v,axis) for v in values(card,axis)))
        return {MEASURES[k] for k,n in needed&actual if k in MEASURES}
    return set()

def maybe_ambiguous(text,axis):
    s=norm(text)
    if not s.strip() or re.search(r"не (?:знаю|помню|уверен|решил|выбрал|подскажу)|затрудняюсь|неизвестно|без разницы|все равно|\bлибо\b|\bили\b|предполож|возможно|наверно|не могу (?:назвать|уточнить|сказать)",s):
        return True
    if re.search(r"₽|\bруб(?:лей|ля|ль|ли)?\b|\b(?:windows|linux|macos|android)\b|не (?:более|менее)|\bкроме\b",s):return True
    if any(typed(s,a) for a in ("level","quantity","term") if a!=axis):return True
    # An unlabelled limit or an important detail lost in the selected interface
    # cannot be implemented by choosing a single topic.
    if axis=="term" and re.search(r"\bчас(?:а|ов)?\b",s):return True
    return False

@dataclass
class Context:
    axis:str
    groups:list
    cards:dict
    proof:dict
    options:list
    raw:str

def build(db,groups,axis,reply):
    cards=read_cards(db,groups)
    proof={sku:evidence(c,axis,reply) for sku,c in cards.items()}
    all_codes=set().union(*proof.values()) if proof else set()
    # Retain common axes too: a buyer can genuinely require a common fact,
    # in which case the decision should keep more than one family.
    return Context(axis,groups,cards,proof,sorted(all_codes),reply)
def packet(ctx,public=None):
    if not ctx.options:return None
    doc={"axis":ctx.axis,"options":ctx.options}
    if public is None:
        sig=signal_codes(topic_scope(ctx.raw) if ctx.axis in TEXT_AXES else ctx.raw,ctx.axis)
        if not set(sig)-{"class_activity","lesson_goal","working_machine","working_place","piece_of_metal","negation","contrast","must_also","grain_of_ore","forces_and_motion","missing_detail"}:return None
        doc["signals"]=sig
    else:doc["synthetic"]=public
    return doc

def apply(ctx,codes):
    g=ctx.groups
    if not codes:return "unconfirmed",g,[]
    if any(c not in ctx.options for c in codes):return "unconfirmed",g,[]
    kept=[];unknown=False
    commercial=ctx.axis not in {"topic","course"}
    for group in g:
        keep=[s for s in group if set(codes)<=ctx.proof.get(s,set())]
        if keep:kept.append(keep)
        elif not commercial:
            if any(s in ctx.cards and not subject_labels(ctx.cards[s],ctx.axis) for s in group):unknown=True
        elif commercial:
            for sku in group:
                if sku not in ctx.cards:continue
                if ctx.axis in ("level","term","quantity"):
                    known=set().union(*(typed(v,ctx.axis) for v in values(ctx.cards[sku],ctx.axis)))
                    unit={MEASURES[k] for k,n in known if k in MEASURES}
                    if not set(codes)<=unit:unknown=True
                elif not ctx.proof[sku]:unknown=True
    if not kept:return "unconfirmed",g,[]
    if unknown:return "only_evidenced",g,kept
    if len(kept)==1:return "selected",kept,kept
    return ("narrowed" if len(kept)<len(g) else "unconfirmed"),kept,kept

def lexical(ctx):
    axis,text=ctx.axis,(topic_scope(ctx.raw) if ctx.axis in TEXT_AXES else ctx.raw)
    if maybe_ambiguous(text,axis):return []
    if axis in TEXT_AXES:
        codes=matches(text,SUBJECTS)|matches(text,PURPOSE)|matches(text,BUYER_TOPICS)
    elif axis=="role":codes=matches(text,ROLES)
    elif axis=="edition":codes=matches(text,EDITIONS)
    elif axis=="format":codes=matches(text,FORMATS)
    elif axis in ("level","term","quantity"):
        codes={MEASURES[k] for k,n in typed(text,axis) if k in MEASURES}
    else:codes=set()
    if axis in TEXT_AXES:
        observations=set(signal_codes(text,axis))
        # Straightforward combinations are available to the deterministic
        # comparator as well as to the model.
        conditions={
            "flow_metering":({"fluid_quantity","rate_over_time"},),
            "screening_ore_by_size":({"sorting_by_size","screen_or_sieve"},),
            "testing_metal_materials":({"metal_specimen","mechanical_test"},),
            "ecosystem_construction":({"biological_community","build_simulation"},),
            "electrical_line_supports":({"transmission_wire","load_bearing_support"},),
            "astronomy":({"celestial_orbit","star_system"},),
            "office_first_aid":({"medical_emergency","office_environment"},),
            "weed_management":({"crop_field","unwanted_plant"},),
            "freight_forwarding":({"goods_in_transit","third_party_shipment"},),
        }
        codes.update(k for k,alternatives in conditions.items() if any(facts<=observations for facts in alternatives))
    relevant=sorted(codes&set(ctx.options))
    # An unrelated explicit alternative or unimplemented condition cannot be dropped.
    if re.search(r"\b(?:не|без)\b",norm(text)) or not relevant:return []
    return relevant
