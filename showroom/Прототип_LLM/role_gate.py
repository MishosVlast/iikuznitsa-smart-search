"""An optional model may add one locally evidenced selection after abstention."""
from private6_engine import local, routed, safe_choice
from private6_service import evaluate
from private6_transport import decode
from role_gate_provider import protected_request


def eligible(p, prior):
    return prior.status == "unconfirmed" and p.doc is not None and routed(p, prior)


def finish(p, prior, plausible, live=False):
    if not eligible(p, prior):
        return prior, {"origin": "local"}
    pay, origin, sha = protected_request(p.doc, live=live)
    parsed = decode(pay, p.doc)
    trace = {"origin": origin, "sha": sha, "parsed": parsed, "finish": pay.get("finish")}
    if not parsed or len(parsed["use"]) != 1:
        return prior, trace
    code = parsed["use"][0]
    needs = {x for c in p.doc["clauses"] if c["role"] == "need" for x in c["atoms"]}
    distractors = {x for c in p.doc["clauses"] if c["role"] != "need" for x in c["atoms"]}
    if code not in plausible or code in distractors - needs:
        return prior, trace
    candidate = safe_choice(p, [code], prior, "deepseek_rescue")
    if candidate.status != "selected" or len(candidate.groups) != 1:
        return prior, trace
    return candidate, trace


def decide(db, groups, axis, text, *, live=False, warm=False, use_model=True):
    from role_gate_frame import frame, resolve, LIMIT, UNRESOLVED
    from role_gate_graph import graph, ask
    from role_gate_evidence import grounded_focus
    from role_gate_focus import restatement
    p, initial, _, _, _ = evaluate(db, groups, axis, text, hybrid=False, local_encoder=warm)
    def keep(baseline, reason):
        return baseline, baseline, dict(origin="local", reason=reason, initial_status=initial.status,
                                        initial_groups=initial.groups)
    if initial.status not in ("unconfirmed", "narrowed"):
        return keep(initial, "locked_initial")
    if axis not in ("course","purpose","topic") or LIMIT.search(text.lower()) or UNRESOLVED.search(text.lower()):
        return keep(initial, "protected_constraint")
    f = frame(text)
    if not f:
        explicit = restatement(text)
        if explicit:
            part, focused, _, _, _ = evaluate(db,groups,axis,explicit,hybrid=False,local_encoder=warm)
            allowed = {sku for group in initial.groups for sku in group}
            if focused.status in ("selected","only_evidenced") and all(s in allowed for g in focused.groups for s in g):
                return keep(focused,"restated_activity")
        elif len(text.rstrip(".! ").split(". "))>1:
            return keep(initial,"missing_binding")
        else:
            part = p
        supported, plausible = grounded_focus(part,None,initial)
        if supported is not initial:
            return keep(supported,"local_two_sources")
        if not use_model or not plausible:
            return keep(initial,"missing_action_evidence")
        outcome, trace = finish(part,initial,plausible,live)
        trace.update(reason="restated_model" if explicit else "simple", initial_status=initial.status,
                     initial_groups=initial.groups)
        return initial, outcome, trace
    ix = resolve(f)
    if ix is None:
        return keep(initial, "unresolved_binding")
    parts, doc = graph(db, groups, axis, f, warm=warm)
    source = parts[ix]
    focused = local(source)
    allowed = {sku for group in initial.groups for sku in group}
    if focused.status in ("selected","only_evidenced") and all(s in allowed for group in focused.groups for s in group):
        return keep(focused, "local_binding")
    two_sources, plausible = grounded_focus(source, parts[1-ix], initial)
    if two_sources is not initial:
        return keep(two_sources, "local_two_sources")
    if not plausible:
        return keep(initial, "missing_action_evidence")
    if not use_model or not doc or focused.status not in ("unconfirmed","narrowed"):
        return keep(initial, "insufficient_evidence")
    trace = ask(doc, live)
    trace.update(reason="conditional", expected_slot=("first","second")[ix], initial_status=initial.status,
                 initial_groups=initial.groups)
    answer = trace["parsed"]
    if not answer or answer["event"] != trace["expected_slot"] or len(answer["use"]) != 1 or answer["use"][0] not in plausible:
        return initial, initial, trace
    picked = safe_choice(source, answer["use"], initial, "deepseek_bound_rescue")
    if picked.status!="selected" or len(picked.groups)!=1:
        return initial, initial, trace
    return initial, picked, trace
