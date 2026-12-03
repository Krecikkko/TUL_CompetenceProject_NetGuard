"""NFR03 / ANALYSIS-001 evidence tool: offline replay of the analysis module over the exact
FlowEvents that two concurrent importers published, comparing detections for isolated,
sequential and interleaved input (see docs/issues/ANALYSIS-001).

The interleaved and sequential scenarios run through the production dataset routing
(DatasetRouter, fed with the recorded `netguard-dataset-id` header bytes), i.e. the same code
path as main.py. "legacy shared state" replays the interleaved input through one single
FlowProcessor, which is what the service did before the ANALYSIS-001 fix.

Usage (repository root, after scripts/nfr03-parallel-importers.sh wrote <evidence-dir>):
  docker run --rm -v "$PWD/scripts:/s:ro" -v "<evidence-dir>:/ev:ro" netguard-analysis \
    python /s/nfr03-analysis-replay.py /ev
Reads <evidence-dir>/kafka_flows.tsv and, if present, kafka_detections.jsonl (the detections the
live service published); /app is the analysis code baked into the image.
"""
import collections, io, json, os, sys, contextlib
from dataclasses import asdict
sys.path.insert(0, "/app")
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
    from AlertCrafter import AlertCrafterLogic
    from DatasetRouter import DatasetRouter, DatasetIdFromHeaders
from WebData import WebRecordData

ev = sys.argv[1]
rows = []  # (create_ms, partition, offset_idx, kafka_headers, event)
idx = collections.Counter()
for line in open(f"{ev}/kafka_flows.tsv"):
    p, ts, headers, value = line.rstrip("\n").split("\t", 3)
    kafka_headers = [(k, v.encode("utf-8")) for k, v in (x.split(":", 1) for x in headers.split(","))]
    rows.append((int(ts.split(":")[1]), int(p), idx[p], kafka_headers, json.loads(value)))
    idx[p] += 1
# consumption-like order: merge partitions by producer CreateTime (ties: partition, offset)
merged = sorted(rows, key=lambda r: (r[0], r[1], r[2]))
dataset = lambda r: DatasetIdFromHeaders(r[3])


def normalise(alert):
    d = asdict(alert)
    d.pop("timestamp")  # creation wall-clock time, differs between runs
    return json.dumps(d, sort_keys=True)


def run_router(seq):
    """Production path: one DatasetRouter, dataset id taken from the recorded headers."""
    router, out, errors = DatasetRouter(), [], collections.Counter()
    with contextlib.redirect_stdout(io.StringIO()):
        for r in seq:
            try:
                alerts = router.ClassifyFlow(dataset(r), WebRecordData(**r[4]))
            except Exception as x:  # count instead of stopping, to report every failure
                errors[type(x).__name__] += 1
                alerts = []
            out += [(dataset(r), a) for a in alerts]
    return out, errors


def run_legacy_shared(seq):
    """Pre-fix behaviour: one FlowProcessor/AlertCrafterLogic for every message."""
    fp, ac = FlowProcessor(), AlertCrafterLogic()
    fp.SetAlertCrafter(ac)
    out, errors = [], collections.Counter()
    for r in seq:
        try:
            fp.ClassifyFlow(WebRecordData(**r[4]))
        except Exception as x:
            errors[type(x).__name__] += 1
        out += [(dataset(r), a) for a in ac.alertQueue]
        ac.alertQueue.clear()
    return out, errors


datasets = sorted({dataset(r) for r in merged}, key=str)
A, B = ([r for r in merged if dataset(r) == d] for d in datasets[:2])
scen = {
    "A_alone": run_router(A),
    "B_alone": run_router(B),
    "A_then_B_sequential": run_router(A + B),
    "interleaved_router": run_router(merged),
    "interleaved_legacy_shared": run_legacy_shared(merged),
}
key = lambda a: (a.rule_id, a.method, a.duration_seconds)
counts = {n: collections.Counter(key(a) for _, a in out) for n, (out, _) in scen.items()}
live = collections.Counter()
if os.path.exists(f"{ev}/kafka_detections.jsonl"):
    for l in open(f"{ev}/kafka_detections.jsonl"):
        d = json.loads(l)
        live[(d["rule_id"], d["method"], d["duration_seconds"])] += 1

cols = [("isolated A+B", lambda k: counts["A_alone"][k] + counts["B_alone"][k], 13),
        ("seq A->B", lambda k: counts["A_then_B_sequential"][k], 10),
        ("interleaved", lambda k: counts["interleaved_router"][k], 12),
        ("legacy shared", lambda k: counts["interleaved_legacy_shared"][k], 14),
        ("LIVE", lambda k: live[k], 8)]
keys = sorted(set().union(*counts.values()) | set(live))
print(f"datasets: {datasets[0]}={len(A)} flows, {datasets[1]}={len(B)} flows; "
      f"live detections file: {'yes' if live else 'no'}")
print(f"{'rule/method/window':<52}" + "".join(f"{c:>{w}}" for c, _, w in cols))
tot = collections.Counter()
for k in keys:
    print(f"{str(k):<52}" + "".join(f"{f(k):>{w}}" for _, f, w in cols))
    for c, f, _ in cols: tot[c] += f(k)
print(f"{'TOTAL':<52}" + "".join(f"{tot[c]:>{w}}" for c, _, w in cols))
for name, (out, errs) in scen.items():
    per = collections.Counter(d for d, _ in out)
    print(f"{name}: alerts by triggering dataset {dict(per)}; exceptions {dict(errs) or 0}")

# content equivalence per dataset: alone vs interleaved (router) vs sequential (router)
print("content equivalence per dataset (all alert fields except creation timestamp):")
for d, alone in ((datasets[0], "A_alone"), (datasets[1], "B_alone")):
    ref = collections.Counter(normalise(a) for _, a in scen[alone][0])
    for other in ("interleaved_router", "A_then_B_sequential", "interleaved_legacy_shared"):
        got = collections.Counter(normalise(a) for dd, a in scen[other][0] if dd == d)
        diff = sum(((ref - got) + (got - ref)).values())
        print(f"  {d}: alone vs {other}: {'IDENTICAL' if diff == 0 else 'DIFFERENT'} "
              f"({sum(ref.values())} vs {sum(got.values())} alerts, {diff} differing)")
    seq_alone = [normalise(a) for _, a in scen[alone][0]]
    seq_inter = [normalise(a) for dd, a in scen["interleaved_router"][0] if dd == d]
    print(f"  {d}: alone vs interleaved_router, same alert order: {seq_alone == seq_inter}")
