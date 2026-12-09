#!/usr/bin/env python3
"""Detection quality (TC-011, TC-012, TC-034): both methods on the same held-out labelled data.

Evaluation unit: one 120 s block of event time (fixtures.evaluation_dataset). For a scenario type T and a
method M, a block is predicted positive if M raised at least one detection of type T whose triggering flow
starts in the block; repeated alerts therefore count once. If the block's label names an attacker, the
detection must also involve that address, otherwise the block stays a miss. A block labelled with another
type (or NORMAL) is a negative for T. Detector configuration: repository defaults, nothing is tuned.

Usage: quality.py <fixture-dir> <evidence-dir>
"""
import collections
import json
import sys
import time
import uuid

import lib
from lib import DETECTIONS, FLOWS, case, end_offsets, import_file, read_range, trigger_time
from fixtures import BLOCK_S, SCENARIOS, T0

FX = lib.Path(sys.argv[1]).resolve()
MANIFEST = {e["file"]: e for e in json.loads((FX / "manifest.json").read_text())["datasets"]}
METHODS = {"rule-based": ("RULE",), "statistical": ("STATISTICAL",), "both": ("RULE", "STATISTICAL")}


def detections(name):
    """Import through the real importer and analysis; detections are read from Kafka."""
    lib.fresh_analysis()
    start = end_offsets(DETECTIONS)
    rc, rep, _ = import_file(FX / f"{name}.jsonl", f"{name}-{uuid.uuid4().hex[:6]}")
    assert rc == 0 and rep["records"]["rejected"] == 0
    last, since, deadline = None, time.time(), time.time() + 900
    while time.time() - since < 5:
        assert time.time() < deadline, f"analysis did not finish {name}: lag {lib.lag('netguard-analysis')}"
        now = (lib.lag("netguard-analysis"), sum(end_offsets(DETECTIONS).values()))
        if now != last or now[0]:
            last, since = now, time.time()
        time.sleep(0.5)
    return lib.detection_values(read_range(DETECTIONS, start, end_offsets(DETECTIONS)))


def metrics(tp, fp, tn, fn):
    div = lambda a, b: round(a / b, 3) if b else "N/A"
    p, r = div(tp, tp + fp), div(tp, tp + fn)
    f1 = "N/A" if "N/A" in (p, r) or p + r == 0 else round(2 * tp / (2 * tp + fp + fn), 3)
    return {"TP": tp, "FP": fp, "TN": tn, "FN": fn, "precision": p, "recall": r, "F1": f1, "FPR": div(fp, fp + tn), "FNR": div(fn, fn + tp)}


def evaluate(name):
    blocks = MANIFEST[f"{name}.jsonl"]["blocks"]
    by_block = collections.defaultdict(list)
    for d in detections(name):
        by_block[int((trigger_time(d) - T0).total_seconds() // BLOCK_S)].append(d)
    out = {"dataset": name, "monitored_service": MANIFEST[f"{name}.jsonl"]["monitored_service"], "sha256": MANIFEST[f"{name}.jsonl"]["sha256"],
           "blocks": collections.Counter(b["label"] for b in blocks), "detections": sum(map(len, by_block.values())), "methods": {}, "episodes": []}
    for method, names in METHODS.items():
        table, total = {}, collections.Counter()
        for kind in SCENARIOS:
            c = collections.Counter()
            for b in blocks:
                hits = [d for d in by_block[b["block"]] if d["type"] == kind and d["method"] in names]
                if b["label"] == kind:
                    c["TP" if [d for d in hits if b["attacker"] in (None, d["src_ip"], d["dst_ip"])] else "FN"] += 1
                else:
                    c["FP" if hits else "TN"] += 1
            table[kind] = metrics(c["TP"], c["FP"], c["TN"], c["FN"])
            total.update(c)
        table["all types"] = metrics(total["TP"], total["FP"], total["TN"], total["FN"])
        c = collections.Counter()
        for b in blocks:  # any alert at all, regardless of its type
            hit = any(d["method"] in names for d in by_block[b["block"]])
            c[("TP" if hit else "FN") if b["label"] != "NORMAL" else ("FP" if hit else "TN")] += 1
        table["anomaly vs normal"] = metrics(c["TP"], c["FP"], c["TN"], c["FN"])
        out["methods"][method] = table
    for b in blocks:
        if b["label"] != "NORMAL":
            hit = collections.Counter(d["method"] for d in by_block[b["block"]] if d["type"] == b["label"] and b["attacker"] in (None, d["src_ip"], d["dst_ip"]))
            out["episodes"].append({**b, "alerts_of_expected_type": dict(hit)})
    return out


def show(c, r):
    c.note(f"{r['dataset']}: {r['detections']} detections")
    for m, t in r["methods"].items():
        for k, v in t.items():
            c.note(f"{m:11} {k:28} " + " ".join(f"{a}={b}" for a, b in v.items()))


@case("TC-034", ["F06", "F07"], "Quality evaluation", "Precision, recall, F1, FPR and FNR measured against labelled normal/anomalous data")
def tc034(c):
    results = []
    for name in ("quality-evaluation", "quality-evaluation-other-service"):
        r = evaluate(name)
        show(c, r)
        c.check(r["detections"] and all("precision" in x for t in r["methods"].values() for x in t.values()), f"{name}: all metrics computed for both methods")
        results.append(r)
    c.save("quality-results.json", results)
    c.note("numerical acceptance thresholds were never set by the team (Test Plan section 8.3): acceptance of these values is a pending team decision")


@case("TC-011", ["F07"], "Second method", "Statistical/ML method runs independently and emits scored decisions on labelled data")
def tc011(c):
    r = json.loads((c.evidence / "quality-results.json").read_text())[0]
    s = r["methods"]["statistical"]["all types"]
    c.check(s["TP"] > 0, f"z-score method raises its own detections (method STATISTICAL) for labelled anomalies: {s['TP']} of {s['TP'] + s['FN']} episodes")
    alone = [e for e in r["episodes"] if e["alerts_of_expected_type"].get("STATISTICAL") and not e["alerts_of_expected_type"].get("RULE")]
    c.check(alone, f"it decides independently of the rules: {len(alone)} episodes found only by it ({', '.join(str(e['shape']) for e in alone)})")
    c.note("decisions carry severity and confidence derived from the z-score; the z-score itself is not published")


@case("TC-012", ["F07"], "Method comparison", "Both methods evaluated with identical held-out labels; confusion matrices published")
def tc012(c):
    r = json.loads((c.evidence / "quality-results.json").read_text())[0]
    a, b = (r["methods"][m] for m in ("rule-based", "statistical"))
    n = [sum(t["all types"][k] for k in ("TP", "FP", "TN", "FN")) for t in (a, b)]
    c.check(n[0] == n[1] == 4 * 40, f"both methods judged on the same 40 blocks x 4 types ({n})")
    for k in SCENARIOS:
        c.note(f"{k}: rules F1={a[k]['F1']} (TP {a[k]['TP']} FP {a[k]['FP']} FN {a[k]['FN']}), statistical F1={b[k]['F1']} (TP {b[k]['TP']} FP {b[k]['FP']} FN {b[k]['FN']})")


if __name__ == "__main__":
    lib.main("quality", sys.argv[2], sys.argv[3:])
