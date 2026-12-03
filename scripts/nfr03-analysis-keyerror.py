"""NFR03 / ANALYSIS-002 evidence tool: check the analysis code in the image for the profile
lifecycle KeyError (see docs/issues/ANALYSIS-002). Code from before the fix (commit 25ae575)
raises it for recorded NFR03 data; the fixed code must report KeyErrors=0 for every run.

For each dataset the exact FlowEvents published to Kafka are replayed through a
fresh FlowProcessor (a) in consumption-like order (partitions merged by producer
CreateTime, i.e. what one analysis consumer sees) and (b) strictly sorted by
start_time. The first KeyError's traceback is printed.

Usage (repository root, after scripts/nfr03-parallel-importers.sh wrote <evidence-dir>):
  docker run --rm -v "$PWD/scripts:/s:ro" -v "<evidence-dir>:/ev:ro" netguard-analysis \\
    python /s/nfr03-analysis-keyerror.py /ev/kafka_flows.tsv
"""
import collections, contextlib, io, json, sys, traceback
sys.path.insert(0, "/app")
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
    from AlertCrafter import AlertCrafterLogic
from WebData import WebRecordData

rows, idx = [], collections.Counter()
for line in open(sys.argv[1]):
    p, ts, headers, value = line.rstrip("\n").split("\t", 3)
    ds = headers.split("netguard-dataset-id:")[1].split(",")[0]
    rows.append((int(ts.split(":")[1]), int(p), idx[p], ds, json.loads(value)))
    idx[p] += 1
consumption = sorted(rows, key=lambda r: r[:3])
shown = False


def run(name, seq):
    global shown
    fp, ac = FlowProcessor(), AlertCrafterLogic()
    fp.SetAlertCrafter(ac)
    errors, max_seen = [], ""
    for i, e in enumerate(seq):
        try:
            fp.ClassifyFlow(WebRecordData(**e))
        except KeyError:
            errors.append((i, e, e["start_time"] < max_seen, max_seen))
            if not shown:
                print(f"--- first KeyError ({name}, flow #{i}): {json.dumps(e)}")
                traceback.print_exc(file=sys.stdout)
                shown = True
        max_seen = max(max_seen, e["start_time"])
        ac.alertQueue.clear()
    print(f"{name}: {len(seq)} flows, KeyErrors={len(errors)}")
    for i, e, ooo, m in errors[:5]:
        print(f"   flow #{i} start={e['start_time']} src={e['src_ip']} tcp_flags={e['tcp_flags']} "
              f"itself_out_of_order={ooo} (latest start seen before: {m})")


by_time = lambda seq: sorted(seq, key=lambda e: e["start_time"])
for ds in sorted({r[3] for r in rows}):
    flows = [r[4] for r in consumption if r[3] == ds]
    run(f"{ds} consumption order", flows)
    run(f"{ds} sorted by start_time", by_time(flows))
run("all datasets sorted by start_time", by_time(r[4] for r in consumption))
