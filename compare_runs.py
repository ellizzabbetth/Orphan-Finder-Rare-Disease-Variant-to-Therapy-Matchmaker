# compare_runs.py  (usage: python compare_runs.py runs/<run_A> runs/<run_B>)
import json
import sys


def _norm(x):
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if k not in ("summary", "llm_failed")}
    if isinstance(x, list):
        return sorted((_norm(i) for i in x), key=lambda i: json.dumps(i, sort_keys=True))
    return x


def load(run_dir):
    rows = []
    for line in open(f"{run_dir}/run.jsonl"):
        r = json.loads(line)
        for k in ("ts", "latency_ms"):
            r.pop(k, None)
        if r["agent"] == "Orchestrator":
            r["target"] = "<run_id>"
        r["outputs_digest"] = _norm(r.get("outputs_digest", {}))
        rows.append(r)
    return rows


a, b = load(sys.argv[1]), load(sys.argv[2])
diffs = [(i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]

print(f"lines: {len(a)} vs {len(b)}")
if len(a) == len(b) and not diffs:
    print("IDENTICAL (ignoring timestamps and latencies)")
else:
    for i, x, y in diffs:
        print(f"\nline {i}: {x['agent']} / {x['tool']} / {x['target']}")
        for k in x:
            if x[k] != y.get(k):
                print(f"  {k}:\n    A: {str(x[k])[:200]}\n    B: {str(y.get(k))[:200]}")