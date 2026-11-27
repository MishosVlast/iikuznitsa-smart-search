"""Prospective test of a clause-aware, code-only interpreter on protected replies."""
import argparse
import re
from contextlib import closing
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from reply9_context_vocab import clauses,local_composition,MARKERS
from reply9_data import OUT,sealed_json,read_db,cases
from reply9_engine import rule_decision,local,eligible,grounded,Decision
from reply9_provider import provider,decode
from reply9_model import build, packet
from reply9_score import measure,summary
from scale300_data import save

def interpret_local(ctx,base):
    prior=local(ctx,base)
    # Older term matching can read an alloy ("сплав") inside molten material
    # ("расплав"). Do not let a substring exclude the crystallization lesson.
    if ctx.axis in ("topic","course") and re.search(r"\bрасплав",ctx.raw,re.I) and not re.search(r"\bсплав",ctx.raw,re.I):
        if prior.codes==("metal_alloys",) or (prior.status=="narrowed" and
                all("metal_alloys" in ctx.proof.get(s,()) for g in prior.groups for s in g)):
            return Decision("unconfirmed",ctx.groups,[],"local_scope_guard"),None
    if prior.status in ("selected","only_evidenced") or not eligible(ctx):return prior,None
    tags=clauses(ctx.raw,ctx.axis)
    if not tags or not ctx.options:return prior,None
    inferred=[k for k in local_composition(tags) if k in ctx.options]
    prior=grounded(ctx,inferred,prior,"local_composition")
    if prior.status in ("selected","only_evidenced"):return prior,None
    # A pure background clause contains no requirement.
    if "buyer_describes_need" not in tags:return prior,None
    doc={"axis":ctx.axis,"options":ctx.options,"signals":tags}
    return prior,doc

def interpret(ctx,base,live=False):
    prior,doc=interpret_local(ctx,base)
    if doc is None:return prior,prior,None
    pay,origin=provider(doc,live=live)
    codes=decode(pay,ctx.options)
    d=grounded(ctx,codes,prior,"model_"+origin)
    # When the model only suggests a broad subject, several matches do not
    # justify removing other families. Preserve the deterministic result.
    if d is not prior and d.status=="narrowed":d=prior
    if d is prior:d=Decision(prior.status,prior.groups,prior.documented,("abstain_" if codes is not None else "fallback_")+origin,prior.codes)
    return prior,d,doc

def run(suite,live):
    records=cases();rows=sealed_json(suite)
    def one(r):
        with closing(read_db()) as db:
            c=build(db,records[r["case_id"]]["groups"],r["axis"],r["reply"])
            a,b,doc=interpret(c,rule_decision(db,c.groups,c.axis,c.raw),live)
            from reply9_provider import fingerprint
            return dict(id=r["id"],case_id=r["case_id"],axis=c.axis,gold_action=r["gold_action"],n=len(c.groups),
                sent=fingerprint(doc)[0] if doc else None,methods={"rules":measure(r,a),"signals":measure(r,b)})
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(one,rows))
    save(OUT/(suite+"-clause.json"),results)
    print(suite,summary(results))
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("suites",nargs="+",choices=["blind3","blind4"]);a.add_argument("--live",action="store_true")
    args=a.parse_args()
    for suite in args.suites:run(suite,args.live)
