#!/usr/bin/env python3
"""NFR01/NFR02 through the real importer: one prepared dataset holding 5 minutes of event time at 5,000 flows/s.

The paced benchmark (performance.py) starts at Kafka. This one includes the importer, which publishes while it
reads the file as fast as it can, so it measures what an operator sees when importing a dataset.
Usage: importer_capacity.py <work-dir> <evidence-dir> [flows]
"""
import json
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import lib
from lib import DETECTIONS, FLOWS, GROUPS, Delta, count, end_offsets, import_file, parse_time, read_range


def published_at(start):
    """Publication time (Kafka CreateTime) of the flow that completes each probe scan: the 11th port of its source."""
    end, out = end_offsets(FLOWS), {}
    c = lib._client()
    c.assign([lib.TopicPartition(FLOWS, p, start[p]) for p in end])
    left = sum(end.values()) - sum(start.values())
    while left > 0:
        batch = c.consume(10000, 10.0)
        if not batch:
            break
        left -= len(batch)
        for m in batch:
            if m.key().startswith(b"172.16.") and b'"dst_port":1010' in m.value():
                out[m.key().decode()] = m.timestamp()[1] / 1000
    c.close()
    return out
from performance import SERVICE, pct, stats_dict

work, evidence = Path(sys.argv[1]), Path(sys.argv[2])
total = int(sys.argv[3]) if len(sys.argv) > 3 else 1_500_000
path, r, base = work / "ds07-import.jsonl", random.Random(7), datetime(2026, 4, 1, tzinfo=timezone.utc)
with open(path, "w") as f:
    n = 0
    while n < total:
        t = (base + timedelta(seconds=n / 5000)).isoformat(timespec="microseconds").replace("+00:00", "Z")
        def put(src, sport, dst, dport, proto, packets, size, flags):
            f.write('{"start_time":"%s","duration_ms":0,"src_ip":"%s","src_port":%d,"dst_ip":"%s","dst_port":%d,"protocol":"%s","packets":%d,"bytes":%d,"tcp_flags":%s}\n'
                    % (t, src, sport, dst, dport, proto, packets, size, flags))
        if n % 5000 < 12 and n % 5000 % 2 == 0:  # once per second of event time: 12 ports from a new source
            for port in range(12):
                put(f"172.16.{n // 5000 // 250}.{n // 5000 % 250 + 1}", 5000, SERVICE, 1000 + port, "UDP", 1, 60, "null")
            n += 12
            continue
        c = r.randrange(5000)
        client = f"10.{10 + c // 2500}.{c % 2500 // 250}.{c % 250 + 1}"
        put(client, 32768 + n % 28000, SERVICE, 443, "TCP", 6, 1800, 27)
        put(SERVICE, 443, client, 32768 + n % 28000, "TCP", 9, 9000, 27)
        n += 2
size = path.stat().st_size
since = datetime.now(timezone.utc).isoformat()
d = Delta()
clock = lambda: time.time() - time.monotonic()  # grows only while the host or VM is paused, which makes the timing invalid
t0, clock0 = time.time(), clock()
first = []
proc = subprocess.Popen([sys.executable, "-B", "-c", "import sys,json; sys.path.insert(0,%r); import lib; print(json.dumps(lib.import_file(%r, %r)[:2]))"
                         % (str(Path(__file__).parent), str(path), f"capacity-{uuid.uuid4().hex[:6]}")], stdout=subprocess.PIPE, text=True)
peak = 0.0
while proc.poll() is None:
    if not first and sum(end_offsets(FLOWS).values()) > sum(d.flow0.values()):
        first.append(time.time() - t0)
    out = subprocess.run("docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | grep pcap-importer-run", shell=True, capture_output=True, text=True).stdout
    if out:
        v = out.split()[1]
        peak = max(peak, float("".join(ch for ch in v if ch.isdigit() or ch == ".")) * (1024 if "GiB" in v else 1))
rc, rep = json.loads(proc.stdout.read())
t_import = time.time() - t0
stage = {}
imported = {g: lib.lag(g) for g in GROUPS}
deadline = time.time() + 600  # enough to measure the rate of a stage that does not keep up
while len(stage) < 2 and time.time() < deadline:
    for g in ("netguard-analysis", "netguard-flow-consumer"):
        if g not in stage and lib.lag(g) == 0:
            stage[g] = time.time() - t0
    time.sleep(1)
time.sleep(5)
dets = [m["value"] for m in read_range(DETECTIONS, d.det0, end_offsets(DETECTIONS))]
started = parse_time(rep["started_at"]).timestamp()
pause = clock() - clock0
done = {}
for x in dets:
    if x["type"] == "PORT_SCAN" and x["method"] == "RULE" and x["duration_seconds"] == 1:
        done[x["src_ip"]] = min(done.get(x["src_ip"], 1e18), parse_time(x["timestamp"]).timestamp())
sent = published_at(d.flow0)
n = rep["flows"]["normalized"]
res = {"flows": n, "file_mb": round(size / 1e6), "exit_code": rc, "status": rep["status"], "importer_seconds": round(rep["processing_duration_ms"] / 1000, 1),
       "importer_flows_per_s": round(n / rep["processing_duration_ms"] * 1000), "importer_peak_memory_mib": round(peak),
       "seconds_until_first_flow_published": round(first[0], 1) if first else None,
       "analysis_finished_after_s": round(stage.get("netguard-analysis", -1), 1), "flow_persistence_finished_after_s": round(stage.get("netguard-flow-consumer", -1), 1),
       "end_to_end_flows_per_s": round(n / max(stage.values())) if len(stage) == 2 else None, "flows_in_database": count("core_networkflow") - d.db_flow0,
       "latency_s_import_start_to_publication": stats_dict([t - started for t in sent.values()]),
       "latency_s_publication_to_detection": stats_dict([t - sent[s] for s, t in done.items() if s in sent]),
       "latency_s_import_start_to_detection": stats_dict([t - started for t in done.values()]), "probe_scans": len(sent), "detections": len(dets),
       "host_pause_s": round(pause, 1), "valid_run": pause < 1, "lag_when_import_ended": imported, "observed_s": round(time.time() - t0, 1), "lag_at_end": {g: lib.lag(g) for g in lib.GROUPS}, "analysis_crashes": lib.analysis_crashes(since)}
path.unlink()
evidence.mkdir(parents=True, exist_ok=True)
(evidence / "importer-capacity.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
sys.exit(3 if not res["valid_run"] else 0 if rc == 0 and res["flows_in_database"] == total else 1)
