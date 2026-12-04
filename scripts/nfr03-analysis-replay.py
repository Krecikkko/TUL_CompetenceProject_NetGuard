"""NFR03 evidence tool: offline replay of the UNMODIFIED analysis module over the
exact FlowEvents two concurrent importers published, comparing detections for
isolated / sequential / interleaved input (see docs/issues/ANALYSIS-001).

Usage (repository root, after scripts/nfr03-parallel-importers.sh wrote <evidence-dir>):
  docker run --rm -v "$PWD/scripts:/s:ro" -v "<evidence-dir>:/ev:ro" netguard-analysis \
    python /s/nfr03-analysis-replay.py /ev
Reads <evidence-dir>/kafka_flows.tsv and kafka_detections.jsonl; /app is the
analysis code baked into the image. Nothing in the module is changed.
"""
import collections, io, json, sys, contextlib
sys.path.insert(0, "/app")
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
    from AlertCrafter import AlertCrafterLogic
from WebData import WebRecordData

ev = sys.argv[1]
rows = []  # (create_ms, partition, offset_idx, dataset, event)
idx = collections.Counter()
for line in open(f"{ev}/kafka_flows.tsv"):
    p, ts, headers, value = line.rstrip("\n").split("\t", 3)
    h = dict(x.split(":", 1) for x in headers.split(","))
    rows.append((int(ts.split(":")[1]), int(p), idx[p], h["netguard-dataset-id"], json.loads(value)))
    idx[p] += 1
# consumption-like order: merge partitions by producer CreateTime (ties: partition, offset)
merged = sorted(rows, key=lambda r: (r[0], r[1], r[2]))


def run(seq):
    fp, ac = FlowProcessor(), AlertCrafterLogic()
    fp.SetAlertCrafter(ac)
    out, errors = [], collections.Counter()
    for _, _, _, ds, e in seq:
        try:
            fp.ClassifyFlow(WebRecordData(**e))
        except Exception as x:  # the live main() has no handler; count instead of stopping
            errors[type(x).__name__] += 1
        for a in ac.alertQueue:
            out.append((ds, a.rule_id, a.method, a.duration_seconds))
        ac.alertQueue.clear()
    return collections.Counter(out), errors


A = [r for r in merged if r[3] == "nfr03-a"]
B = [r for r in merged if r[3] == "nfr03-b"]
scen = {
    "A_alone": run(A),
    "B_alone": run(B),
    "A_then_B_sequential": run(A + B),
    "interleaved_concurrent": run(merged),
}
live = collections.Counter()
for l in open(f"{ev}/kafka_detections.jsonl"):
    d = json.loads(l)
    live[(d["rule_id"], d["method"], d["duration_seconds"])] += 1

keys = sorted({k[1:] for c, _ in scen.values() for k in c} | set(live))
iso = lambda k: scen["A_alone"][0][("nfr03-a",) + k] + scen["B_alone"][0][("nfr03-b",) + k]
collapse = lambda c, k: sum(v for kk, v in c.items() if kk[1:] == k)
print(f"{'rule/method/window':<52}{'isolated A+B':>13}{'seq A->B':>10}{'interleaved':>12}{'LIVE':>8}")
tot = collections.Counter()
for k in keys:
    vals = (iso(k), collapse(scen["A_then_B_sequential"][0], k), collapse(scen["interleaved_concurrent"][0], k), live[k])
    for i, v in enumerate(vals): tot[i] += v
    print(f"{str(k):<52}" + "".join(f"{v:>{w}}" for v, w in zip(vals, (13, 10, 12, 8))))
print(f"{'TOTAL':<52}" + "".join(f"{tot[i]:>{w}}" for i, w in zip(range(4), (13, 10, 12, 8))))
for name, (c, errs) in scen.items():
    per = collections.Counter()
    for k, v in c.items(): per[k[0]] += v
    print(f"{name}: alerts by triggering dataset {dict(per)}; exceptions {dict(errs) or 0}")
