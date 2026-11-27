"""Interpret a protected buyer need; decide only on locally witnessed available offers."""
from dataclasses import dataclass
import re
from private6_facets import extend
from private6_scope import analyze,explicit
from private6_shadow import conflicting
from private6_rank import neighbors,band,scene_guesses
from private6_transport import request,decode
from reply9_engine import Decision,grounded,rule_decision
from reply9_model import build
from reply9_private import interpret_local

@dataclass
class Prepared:
    ctx:object
    prior:Decision
    clauses:list
    doc:dict|None
    reason:str
    ranks:list

def prepare(db,groups,axis,text,*,use_vectors=True):
    original=build(db,groups,axis,text)
    base=rule_decision(db,groups,axis,text)
    prior,_=interpret_local(original,base)
    ctx=extend(original)
    if axis not in ("topic","course","purpose"):return Prepared(ctx,prior,[],None,"local_field",[])
    # Subject and assessment format are joint constraints on one catalog row.
    # A topic-only model cannot select an ordinary multi-subject lesson.
    if re.search(r"сборник проверочн|только тесты|именно тесты",text,re.I):
        from reply9_model import matches
        from reply9_vocabulary import SUBJECTS
        wanted=matches(text,SUBJECTS)
        kept=[]
        for group in groups:
            matched=[s for s in group if s in ctx.cards and wanted and wanted<=ctx.proof[s] and
                     re.search(r"\bтесты\b|сборник проверочн",ctx.cards[s]["name"],re.I)]
            if matched:kept.append(matched)
        decision=Decision("only_evidenced",groups,kept,"local_format_and_subject") if kept else Decision("unconfirmed",groups,[],"unverified_learning_format")
        return Prepared(ctx,decision,[],None,"joint_format_and_subject",[])
    clauses,why=analyze(text,axis)
    # A locally verified product marking is stronger than a broad subject.
    # Keep it local, and only honor a positive, fully checked requirement.
    from reply9_rules import parse
    claims=parse(axis,text)
    if (base.status=="selected" and claims and any(c.kind in ("code","model") for c in claims)
            and not re.search(r"раньше|ранее|прошл|вместо|не нужен|не требуется|потом|позже",text,re.I)
            and all(c.role=="need" for c in clauses)):
        return Prepared(ctx,base,[],None,"verified_product_marking",[])
    if why:
        return Prepared(ctx,Decision("unconfirmed",groups,[],"protected_abstain"),[],None,why,[])
    needs=[c for c in clauses if c.role=="need"]
    if len(needs)<len(clauses):
        # Recalculate old lexical evidence using the current requested task.
        # Past courses and explicitly rejected components cannot nominate a family.
        focus=". ".join(c.text for c in needs)
        focused=build(db,groups,axis,focus)
        prior,_=interpret_local(focused,rule_decision(db,groups,axis,focus))
        if prior.status=="narrowed":
            prior=Decision("unconfirmed",groups,[],"ambiguous_paraphrase")
    facts={a for c in needs for a in c.atoms}
    if ("client_outbound" in facts or ("client_application" in facts and "self_host" not in facts)) and "file_transfer_server" in ctx.options:
        return Prepared(ctx,Decision("unconfirmed",groups,[],"unverified_client_role"),clauses,None,"unverified_client_role",[])
    if conflicting(ctx,prior,clauses):
        prior=Decision("unconfirmed",groups,[],"alternative_subject_closer")
    ranks=[];data=[]
    for c in clauses:
        choices,out=neighbors(c,ctx.options) if use_vectors else ([],None)
        ranks.append((choices,out))
        relation="unknown"
        if choices and out:
            delta=out.score-choices[0].score
            relation="higher" if delta>.055 else "close" if delta>-.035 else "lower"
        if len(c.atoms)>32:return Prepared(ctx,prior,clauses,None,"too_many_signals",ranks)
        data.append(dict(role=c.role,atoms=list(c.atoms),nearest=[[v.code,band(v.score)] for v in choices if v.score>=.43],outside=relation,
                         scenes=scene_guesses(c) if use_vectors else []))
    # Keep recognized candidate topics that have a signal or a semantic
    # neighbor in any role. For open-ended inputs preserve the whole small menu.
    generic={"class_activity","lesson_goal","school_subject","working_machine","operating_device","current_goal"}
    for row in data:
        row["atoms"]=[t for t in row["atoms"] if t not in generic]
        row["scenes"]=row["scenes"][:1]
    visible={v for row in data for v,_ in row["nearest"]}|{t for row in data for t in row["atoms"]}|set(explicit(clauses))
    options=ctx.options if len(ctx.options)<=9 else [k for k in ctx.options if k in visible]
    doc=dict(axis=axis,options=options,clauses=data,focus="current_task") if options else None
    return Prepared(ctx,prior,clauses,doc,"represented" if doc else "no_catalog_option",ranks)

def safe_choice(p,codes,before,route):
    if not codes or p.doc is None:return before
    d=grounded(p.ctx,codes,before,route)
    if d.status not in ("selected","only_evidenced"):return before
    if route!="local_composition" and conflicting(p.ctx,d,p.clauses):return before
    return d

SCENE_SUPPORT={
    "pump_diagnosis":{"find_failure"},"pipe_repair":{"do_maintenance","repair_connection"},
    "soil_management":{"crop_husbandry"},"livestock_yield":{"animal_productivity"},
    "animal_conformation":{"animal_appearance"},"metal_crystallization":{"observe_transformation"},
    "air_compression":{"generate_pressure"},"lubricants":{"reduce_wear"},
    "file_transfer_sdk":{"developer_embeds"},"file_transfer_server":{"server_receives_in"},
    "merge_drawing_files":{"combine_documents"},"drawing_format_converter":{"translate_file_format"},
    "cad_drawing_viewer":{"read_without_editing"},"astronomy":{"study_space"},
    "geography":{"places_on_earth"},"mathematics":{"solve_number_problems"},
    "reading":{"read_literature"},"circuit_breakers":{"control_electric_circuit"},
    "email_gateway":{"filter_incoming"},"satellite_vehicle_tracking":{"locate_live"},
    "video_deflicker":{"edit_motion_picture"},"general_metalworking":{"survey_whole_field"},
}
def vector_choice(p):
    decisive=[]
    for clause,(near,out),packet in zip(p.clauses,p.ranks,p.doc["clauses"]):
        if clause.role!="need" or not near:continue
        a=near[0]
        covered=any(k in SCENE_SUPPORT.get(a.code,()) and b!="weak" for k,b in packet.get("scenes",[]))
        floor,margin=(.53,.035) if covered else (.57,.065)
        if a.score<floor or (len(near)>1 and a.score-near[1].score<margin):continue
        if out and out.score>a.score+.005:continue
        decisive.append(a.code)
    return list(dict.fromkeys(decisive))

def local(p):
    if p.doc is None or p.prior.status in ("selected","only_evidenced"):return p.prior
    codes=explicit(p.clauses)
    if codes:
        return safe_choice(p,codes,p.prior,"local_composition")
    return safe_choice(p,vector_choice(p),p.prior,"local_vectors")

def routed(p,prior):
    if p.doc is None:return False
    if prior.status in ("selected","only_evidenced"):
        # A vector-only decision is an estimate of intent. Permit an independent
        # check when the candidate has close semantic competition.
        return prior.route=="local_vectors" and any(c["role"]=="need" and
            (c["outside"]=="higher" or (len(c["nearest"])>=2 and c["nearest"][0][1]==c["nearest"][1][1])) for c in p.doc["clauses"])
    informative={"class_activity","lesson_goal","school_subject","working_machine","operating_device","must_also","contrast","negation","classroom"}
    return any(c["role"]=="need" and (set(c["atoms"])-informative or
        any(q[1]!="weak" for q in c["nearest"])) for c in p.doc["clauses"])

def result(p,*,live=False,force=False):
    prior=local(p)
    if p.doc is None or (not force and not routed(p,prior)):return prior,prior,{}
    pay,origin,sha=request(p.doc,live=live)
    parsed=decode(pay,p.doc)
    codes=parsed["use"] if parsed else []
    selected=safe_choice(p,codes,prior,"deepseek_"+origin) if prior.status not in ("selected","only_evidenced") else prior
    if selected is not prior and selected.status=="selected":
        # A topic exposed only by a rejected or illustrative clause must not
        # become the answer because it appeared in the anonymous option list.
        need={k for c in p.doc["clauses"] if c["role"]=="need" for k in c["atoms"]}
        other={k for c in p.doc["clauses"] if c["role"]!="need" for k in c["atoms"]}
        if any(k in other and k not in need for k in codes):
            selected=prior
    if prior.route=="local_vectors" and prior.status=="selected" and parsed is not None:
        if not codes or not any(set(codes)<=p.ctx.proof[s] for g in prior.groups for s in g):
            selected=Decision("unconfirmed",p.ctx.groups,[],"review_disagreement")
    trace=dict(sha=sha,origin=origin,parsed=parsed,finish=pay.get("finish"),ms=pay.get("ms"),
               raw_status=safe_choice(p,codes,Decision("unconfirmed",p.ctx.groups,[],"none"),"raw").status)
    return prior,selected,trace
