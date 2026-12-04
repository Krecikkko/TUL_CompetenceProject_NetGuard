"""ANALYSIS-003 evidence tool: checks the flow order that the live analysis service really processed
(recorded by scripts/analysis-003-record-consumption.py) and compares the detections of equivalent runs.

Usage: inside the importer image, which provides netguard_ingest (the _event_order key is taken from it):
  docker run --rm -v "$PWD/scripts:/s:ro" -v "<runs>:/runs:ro" --entrypoint python <project>-pcap-importer \
    /s/analysis-003-live-check.py /runs/<run> ...
A run directory holds consumption.jsonl, detections.tsv (detections.created with CreateTime) and the
importer reports nfr03-importer-*.report.json. Datasets of different runs are matched by their flows.
"""
import collections, glob, hashlib, json, os, statistics, sys
from datetime import datetime
sys.path.insert(0, "/app")
from types import SimpleNamespace as NS
from netguard_ingest.pipeline import _event_order

ms = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000
pct = lambda v: "p50=%.0f p95=%.0f max=%.0f ms" % (
    statistics.median(v), sorted(v)[int(0.95 * (len(v) - 1))], max(v)) if v else "none"
norm = lambda a: json.dumps({k: v for k, v in a.items() if k != "timestamp"}, sort_keys=True)
full = lambda a: json.dumps(a, sort_keys=True)
failed = False


def check(ok, text):
    global failed
    failed |= not ok
    print(("  PASS  " if ok else "  FAIL  ") + text)


def order_key(f):
    return _event_order(NS(**{**f, "start_time": datetime.fromisoformat(f["start_time"]),
                              "protocol": NS(value=f["protocol"])}))


seen = {}
for run in sys.argv[1:]:
    name = os.path.basename(run.rstrip("/"))
    print(f"== {name}")
    rows = [json.loads(line) for line in open(f"{run}/consumption.jsonl")]
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r["dataset"]].append(r)
    reports = {}
    for path in sorted(glob.glob(f"{run}/nfr03-importer-*.report.json")):
        r = json.load(open(path))[0]
        hwm = f"{path.removesuffix('.report.json')}.vmhwm_kb"
        reports[r["source"]["dataset_id"]] = (r, int(open(hwm).read()) // 1024 if os.path.exists(hwm) else None)
    det = collections.defaultdict(collections.deque)
    n_det = 0
    for line in open(f"{run}/detections.tsv"):
        if line.startswith("CreateTime:"):
            t, value = line.rstrip("\n").split("\t", 1)
            det[full(json.loads(value))].append(int(t.split(":")[1]))
            n_det += 1
    per_partition = collections.defaultdict(list)
    for r in rows:
        per_partition[r["partition"]].append(r["offset"])
    check(all(o == list(range(o[0], o[0] + len(o))) for o in per_partition.values()),
          f"{len(rows)} flows processed, each once, without a gap in the offsets of partitions {sorted(per_partition)}")
    for ds, g in sorted(groups.items()):
        parts = sorted({r["partition"] for r in g})
        keys = [order_key(r["flow"]) for r in g]
        pairs = list(zip(keys, keys[1:]))
        check(len(parts) == 1, f"{ds}: {len(g)} flows, partition {parts}")
        check(all(a[0] <= b[0] for a, b in pairs), f"{ds}: end times never decrease in processing order")
        ties = sum(a[0] == b[0] for a, b in pairs)
        check(all(a <= b for a, b in pairs), f"{ds}: {ties} neighbours with equal end time follow the tie-break key")
        alerts = [norm(a) for r in g for a in r["alerts"]]
        inputs = hashlib.sha256("\n".join(sorted(full(r["flow"]) for r in g)).encode()).hexdigest()[:12]
        digest = hashlib.sha256("\n".join(alerts).encode()).hexdigest()[:16]
        first_run, first = seen.setdefault(inputs, (name, digest))
        check(first == digest, f"{ds}: {len(alerts)} detections, content+order sha256={digest}"
              + (f", identical to run {first_run}" if first_run != name and first == digest else ""))
        latency, since_start = [], []
        start = ms(reports[ds][0]["started_at"]) if ds in reports else None
        for r in g:
            for a in r["alerts"]:
                if det[full(a)]:
                    t = det[full(a)].popleft()
                    latency.append(t - r["create_ms"])
                    since_start.append(t - start if start else 0)
        check(len(latency) == len(alerts), f"{ds}: {len(latency)} of {len(alerts)} detections found in detections.created")
        print(f"        detection latency from Kafka publication of the flow: {pct(latency)}")
        if ds in reports:
            r, hwm = reports[ds]
            first_pub = min(x["create_ms"] for x in g)
            total = ms(r["completed_at"]) - start
            print(f"        detection latency from import start: {pct(since_start)}")
            print(f"        importer: first publication after {first_pub - start:.0f} ms, total {total:.0f} ms, "
                  f"{len(g) / total * 1000:.0f} flows/s, peak RSS {hwm} MB")
    check(n_det == sum(len(r["alerts"]) for r in rows), f"detections.created holds {n_det} messages, all accounted for")
    span = rows[-1]["received_ms"] - rows[0]["received_ms"]
    print(f"        analysis: {len(rows)} flows in {span / 1000:.1f} s = {len(rows) / span * 1000:.0f} flows/s")
    if len(reports) == 2:
        (a, _), (b, _) = reports.values()
        overlap = min(ms(a["completed_at"]), ms(b["completed_at"])) - max(ms(a["started_at"]), ms(b["started_at"]))
        pub = [(min(x["create_ms"] for x in g), max(x["create_ms"] for x in g)) for g in groups.values()]
        both = min(p[1] for p in pub) - max(p[0] for p in pub)
        check(overlap > 0 and both > 0, f"importers overlap for {overlap / 1000:.1f} s, publishing overlaps for {both / 1000:.1f} s; "
              f"analysis switched dataset {sum(x['dataset'] != y['dataset'] for x, y in zip(rows, rows[1:]))} times")
sys.exit(failed)
