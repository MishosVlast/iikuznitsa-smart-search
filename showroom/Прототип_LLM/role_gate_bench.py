"""Score one sealed release. By default all decisions replay offline."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from reply9_data import cases, read_db
from reply9_score import measure
from role_gate import decide
from role_gate_provider import OUT


def sealed(name):
    hashes = dict(line.split() for line in (OUT / "seal.sha256").read_text().splitlines())
    raw = (OUT / name).read_bytes()
    if hashes[name] != hashlib.sha256(raw).hexdigest():
        raise ValueError("modified release")
    return json.loads(raw)


def benchmark(batch, version, live=False, warm=False, review=False):
    from role_gate_review import review as review_decision
    policy=review_decision if review else decide
    inputs = sealed(batch + "-inputs.json")
    groups = cases()
    def run(row):
        args = (groups[row["case_id"]]["groups"], row["axis"], row["reply"])
        with closing(read_db()) as db:
            decisions = policy(db, *args, live=live, warm=warm)
        return row["id"], len(args[0]), decisions
    with ThreadPoolExecutor(max_workers=3) as workers:
        answers = list(workers.map(run, inputs))
    truth = {r["id"]: r for r in sealed(batch + "-gold.json")}
    rows = []
    for key, n, (base, hybrid, trace) in answers:
        gold = truth[key]
        rows.append(dict(id=key, n=n, trace=trace,
                         rules=measure(gold, base), hybrid=measure(gold, hybrid), **{k:gold[k] for k in ("kind","pair","gold_action")}))
        if base.status not in ("unconfirmed","narrowed") and trace.get("reason")!="review_conflict":
            assert base is hybrid and trace.get("origin") == "local"
    result = {}
    for method in ("rules", "hybrid"):
        pairs = defaultdict(list)
        for row in rows:
            m = row[method]
            pairs[row["pair"]].append(m["correct_pick"] or (m["abstain_ok"] and m["n_groups"] == row["n"]))
        result[method] = dict(correct=sum(r[method]["correct_pick"] for r in rows),
                              wrong=sum(r[method]["wrong"] for r in rows),
                              lost=sum(r[method]["target_retained"] is False for r in rows),
                              abstain=sum(r[method]["abstain_ok"] and r[method]["n_groups"]==r["n"] for r in rows),
                              pairs=sum(all(p) for p in pairs.values()))
    print(batch, result, Counter(r["trace"]["origin"] for r in rows), flush=True)
    path = OUT / version
    path.mkdir(exist_ok=True)
    (path / (batch + ".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batches", nargs="+", choices=list("ABCDEFG"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--warm", action="store_true")
    parser.add_argument("--review",action="store_true")
    args = parser.parse_args()
    for batch in args.batches:
        benchmark(batch, args.version, args.live, args.warm,args.review)
