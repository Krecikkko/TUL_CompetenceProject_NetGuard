"""ANALYSIS-003 (issue #11): replays imported flows through the unmodified analysis module and checks
the order-dependent behaviour. No Kafka or Docker needed.

Usage (repository root; needs numpy and multiset):
  python scripts/analysis-003-verify.py <input> [<another> ...]
An input is an ingestion output directory (flows.jsonl), or an evidence directory of
scripts/nfr03-parallel-importers.sh: there the flows are replayed per dataset in recorded Kafka offset
order, and compared with the detections the live service published. Further inputs must be equivalent
to the first one: their detection contents are compared with it, per dataset.
"""
import collections, contextlib, hashlib, io, json, os, sys
from bisect import bisect_left
from dataclasses import asdict
from datetime import timedelta
sys.path[:0] = ["/app", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../modules/analysis/Scripts")]
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
from AlertCrafter import AlertCrafterLogic
from Config import Config
from TimeUtils import TimeUtils
from WebData import WebRecordData


def replay(events):
    flows = [WebRecordData(**e) for e in events]
    start = [TimeUtils.parse(f.start_time) for f in flows]
    end = [TimeUtils.add(s, 0, f.duration_ms) for s, f in zip(start, flows)]
    late = sum(b < a for a, b in zip(end, end[1:]))
    ordered = late == 0
    processor, crafter = FlowProcessor(), AlertCrafterLogic()
    processor.SetAlertCrafter(crafter)
    wrong, resets, backwards, uncovered = [0] * 3, [0] * 3, [0] * 3, 0
    for w, manager in enumerate(crafter.simplifiedAlertList):
        def cleanup(w=w, original=manager.cleanup):
            resets[w] += 1
            original()
        manager.cleanup = cleanup
    for i, flow in enumerate(flows):
        before, n = list(processor.flowData.patternWindowEnd), len(crafter.alertQueue)
        processor.ClassifyFlow(flow)
        for w, seconds in enumerate(Config.TimeWindows):
            # a window must hold exactly the flows so far that ended at or after (this end - window)
            queue = processor.flowData.flowQueues[w]
            if ordered:
                first = bisect_left(end, end[i] - timedelta(seconds=seconds), 0, i + 1)
                wrong[w] += not (len(queue) == i + 1 - first and queue[0] is flows[first] and queue[-1] is flow)
            else:
                limit = end[i] - timedelta(seconds=seconds)
                wrong[w] += len(queue) != sum(e >= limit for e in end[:i + 1]) if i % 50 == 0 else 0
            now = processor.flowData.patternWindowEnd[w]
            backwards[w] += before[w].year > 1 and now < before[w]
        # detections whose reported window (start - W .. start) ends before the evaluated window does
        uncovered += sum(end[i] - start[i] > timedelta(seconds=a.duration_seconds) for a in crafter.alertQueue[n:])
    alerts = []
    for a in crafter.alertQueue:
        a = asdict(a)
        a.pop("timestamp")  # creation time, differs between runs
        alerts.append(json.dumps(a, sort_keys=True))
    return {"late": late, "wrong": wrong, "resets": resets, "backwards": backwards, "uncovered": uncovered,
            "alerts": alerts}


def load(path):
    """{dataset: events in processing order}"""
    if os.path.exists(f"{path}/flows.jsonl"):
        return {"flows.jsonl": [json.loads(line) for line in open(f"{path}/flows.jsonl")]}
    datasets = collections.defaultdict(list)
    for line in open(f"{path}/kafka_flows.tsv"):  # partition by partition, in offset order
        _, _, headers, value = line.rstrip("\n").split("\t", 3)
        headers = dict(h.split(":", 1) for h in headers.split(","))
        datasets[headers["netguard-dataset-id"]].append(json.loads(value))
    return datasets


def differing(a, b):
    diff = collections.Counter(a)
    diff.subtract(b)
    return sum(map(abs, diff.values()))


reference = {}
failed = False
for path in sys.argv[1:]:
    print(path)
    replayed = []
    for dataset, events in sorted(load(path).items()):
        r = replay(events)
        replayed += r["alerts"]
        sampled = "" if r["late"] == 0 else " (every 50th flow checked, by count)"
        print(f" {dataset}: flows={len(events)} ending earlier than their predecessor={r['late']}")
        for w, seconds in enumerate(Config.TimeWindows):
            print(f"  {seconds:>2} s window: wrong contents after {r['wrong'][w]} flows{sampled}; "
                  f"de-duplication resets={r['resets'][w]}, reset boundary moved backwards={r['backwards'][w]}")
        digest = hashlib.sha256("\n".join(r["alerts"]).encode()).hexdigest()[:16]
        print(f"  detections={len(r['alerts'])} content+order sha256={digest}; "
              f"raised by a flow longer than the reported window={r['uncovered']}")
        failed |= r["late"] > 0 or any(r["wrong"])
        first = reference.setdefault(dataset, r["alerts"])
        if first is not r["alerts"]:
            failed |= first != r["alerts"]
            print(f"  compared with the first input: {'IDENTICAL' if first == r['alerts'] else 'DIFFERENT'} "
                  f"({differing(first, r['alerts'])} differing detections)")
    if os.path.exists(f"{path}/kafka_detections.jsonl"):
        live = [json.loads(line) for line in open(f"{path}/kafka_detections.jsonl")]
        live = [json.dumps({k: v for k, v in d.items() if k != "timestamp"}, sort_keys=True) for d in live]
        n = differing(replayed, live)
        failed |= n > 0
        print(f" live service: {len(live)} detections, replay: {len(replayed)}, differing contents: {n}")
sys.exit(failed)
