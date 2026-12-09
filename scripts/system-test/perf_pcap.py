#!/usr/bin/env python3
"""Throughput and processing delay with a real capture (NFR01, NFR02): bigFlows.pcap through the real importer.

  perf_pcap.py <evidence-dir> [--name diag] [--importers 1] [--duration 0] [--drain-timeout 900]

--duration 0 imports the capture once per importer (diagnostic). --duration S keeps every importer re-importing the
capture until S seconds have passed (formal run: S >= 300). Each import has its own dataset id; the stored flow rows
have no unique key, so repeated imports are not deduplicated, and the Kafka flow ids repeat (they are a function of
the file), which no consumer uses.

Measured every second, separately per stage (consumer group offsets; nothing is inferred from publication alone):
  published   flows accepted by Kafka (topic end offsets)
  analysed    flows committed by the analysis (it commits after processing each batch)
  stored      flows committed by the backend flow consumer (it commits after the database transaction)
  delay       age of the oldest flow the analysis has not processed yet (publication time -> now): an upper
              estimate of the processing delay, sampled every second.
  latency     NFR02, measured per detection: Kafka acceptance time of the flow whose processing created the detection
              (header netguard-input-accepted-ms, set by the analysis from the flow message's timestamp) -> Kafka
              timestamp of the detection message (creation). Wall-clock times of one host; event times of the capture
              are never used.
  resources   CPU and memory of every container (docker stats), sampled about every 5 s.
Writes <evidence>/<name>.json.
"""
import subprocess
import argparse
import json
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import lib
from lib import DETECTIONS, FLOWS, TopicPartition, count, end_offsets, import_file
from scenario import CATALOGUE, capture_path

REQUIRED_RATE, REQUIRED_S, REQUIRED_P95 = 5000, 300, 3.0


def committed(group):
    c = lib._client(group)
    tps = [TopicPartition(FLOWS, p) for p in c.list_topics(FLOWS, timeout=20).topics[FLOWS].partitions]
    out = {tp.partition: tp.offset for tp in c.committed(tps, timeout=20)}
    c.close()
    return out


def oldest_unprocessed_age(group, ends):
    """Seconds since the publication of the oldest message the group has not committed yet (0 if none)."""
    com, ages = committed(group), []
    c = lib._client("systest-age-reader")
    for p, end in ends.items():
        pos = com.get(p, -1)
        if 0 <= pos < end:
            c.assign([TopicPartition(FLOWS, p, pos)])
            m = c.consume(1, 5.0)
            if m and not m[0].error():
                ages.append(time.time() - m[0].timestamp()[1] / 1000)
    c.close()
    return max(ages, default=0.0)


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else None


def best_window(samples, key, seconds):
    """Highest average rate of a stage over any window of at least the given length (None if the run is shorter)."""
    best, j = None, -1
    for i in range(len(samples)):
        while j + 1 < i and samples[i]["t"] - samples[j + 1]["t"] >= seconds:
            j += 1
        if j >= 0 and samples[i]["t"] - samples[j]["t"] >= seconds:
            rate = (samples[i][key] - samples[j][key]) / (samples[i]["t"] - samples[j]["t"])
            best = rate if best is None else max(best, rate)
    return best


def main():
    a = argparse.ArgumentParser()
    a.add_argument("evidence")
    a.add_argument("--name", default="performance-diagnostic")
    a.add_argument("--capture", default="bigflows")
    a.add_argument("--importers", type=int, default=1)
    a.add_argument("--duration", type=int, default=0)
    a.add_argument("--drain-timeout", type=int, default=900)
    args = a.parse_args()
    path = capture_path(args.capture)
    lib.configure_analysis(CATALOGUE["scenarios"]["normal-real"]["service_ip"], force=True)  # restart: empty state
    lib.settle(300)
    run = uuid.uuid4().hex[:6]
    d_off0 = end_offsets(DETECTIONS)
    f0, d0, db0 = sum(end_offsets(FLOWS).values()), sum(d_off0.values()), count("core_networkflow")
    lag_a0, lag_s0 = lib.lag("netguard-analysis"), lib.lag("netguard-flow-consumer")
    samples, imports, done = [], [], threading.Event()
    t0 = time.time()

    def worker(k):
        i = 0
        while True:
            s = time.time()
            rc, rep, out = import_file(path, f"perf-{run}-{k}-{i}")
            imports.append({"importer": k, "run": i, "exit_code": rc, "start_s": round(s - t0, 1), "end_s": round(time.time() - t0, 1),
                            "flows": rep and rep["flows"]["normalized"], "kafka_delivered": rep and rep.get("kafka", {}).get("delivered"),
                            "importer_processing_s": rep and round(rep["processing_duration_ms"] / 1000, 1)})
            i += 1
            if rc or time.time() - t0 >= args.duration:
                return

    def sampler():
        while not done.is_set():
            ends = end_offsets(FLOWS)
            pub = sum(ends.values()) - f0
            samples.append({"t": round(time.time() - t0, 2), "published": pub,
                            "analysed": pub - (lib.lag("netguard-analysis") - lag_a0),
                            "stored": pub - (lib.lag("netguard-flow-consumer") - lag_s0),
                            "detections": sum(end_offsets(DETECTIONS).values()) - d0,
                            "delay_s": round(oldest_unprocessed_age("netguard-analysis", ends), 2)})
            time.sleep(1)

    resources = []

    def resource_sampler():
        while not done.is_set():
            p = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}};{{.CPUPerc}};{{.MemUsage}}"],
                               capture_output=True, text=True, timeout=60)
            t = round(time.time() - t0, 1)
            for line in p.stdout.splitlines():
                name, cpu, mem = line.split(";")
                if not name.startswith(lib.os.environ["COMPOSE_PROJECT_NAME"] + "-"):
                    continue
                used = mem.split("/")[0].strip()
                unit = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "B": 1 / 1048576}
                num = next((float(used[:-len(u)]) * f for u, f in unit.items() if used.endswith(u)), None)
                resources.append({"t": t, "container": name[len(lib.os.environ["COMPOSE_PROJECT_NAME"]) + 1:],
                                  "cpu_percent": float(cpu.rstrip("%") or 0), "memory_mib": num})
            time.sleep(4)

    st = threading.Thread(target=sampler, daemon=True)
    st.start()
    rt = threading.Thread(target=resource_sampler, daemon=True)
    rt.start()
    ws = [threading.Thread(target=worker, args=(k,)) for k in range(args.importers)]
    for w in ws:
        w.start()
    for w in ws:
        w.join()
    load_end = time.time() - t0
    print(f"imports finished after {load_end:.0f} s; draining", flush=True)
    deadline = time.time() + args.drain_timeout
    while time.time() < deadline and (lib.lag("netguard-analysis") > lag_a0 or lib.lag("netguard-flow-consumer") > lag_s0):
        time.sleep(2)
    time.sleep(2)
    done.set()
    st.join()
    rt.join()
    published = samples[-1]["published"]
    first = next((s["t"] for s in samples if s["published"] > 0), 0)

    def stage(key):
        last = next((s["t"] for s in reversed(samples) if s[key] < samples[-1][key]), samples[-1]["t"])
        n = samples[-1][key]
        return {"flows": n, "seconds": round(last - first, 1), "average_rate": round(n / max(last - first, 1e-9)),
                "best_10s_rate": round(best_window(samples, key, 10) or 0), f"best_{REQUIRED_S}s_rate": best_window(samples, key, REQUIRED_S)}
    load = [s["delay_s"] for s in samples if first <= s["t"] <= load_end]
    r = {"name": args.name, "started": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"),
         "commit": lib.run("git", "rev-parse", "HEAD").stdout.strip(), "capture": CATALOGUE["captures"][args.capture]["path"],
         "importers": args.importers, "requested_duration_s": args.duration, "load_seconds": round(load_end - first, 1),
         "imports": imports, "published": stage("published"), "analysed": stage("analysed"), "stored": stage("stored"),
         "flows_in_database": count("core_networkflow") - db0, "detections": samples[-1]["detections"],
         "delay_s": {"p50": pct(load, 0.5), "p95": pct(load, 0.95), "max": max(load, default=None), "samples": len(load)},
         "drained": samples[-1]["analysed"] == published and samples[-1]["stored"] == published}
    # NFR02: latency of every detection created during the run
    dets = lib.read_range(DETECTIONS, d_off0, end_offsets(DETECTIONS))
    lat = [(m["timestamp"] - int(m["headers"]["netguard-input-accepted-ms"])) / 1000 for m in dets
           if m["headers"].get("netguard-input-accepted-ms") and m["headers"].get("netguard-dataset-id", "").startswith(f"perf-{run}")]
    in_load = [(m["timestamp"] / 1000 - t0) <= load_end for m in dets
               if m["headers"].get("netguard-input-accepted-ms") and m["headers"].get("netguard-dataset-id", "").startswith(f"perf-{run}")]
    r["latency_s"] = {"p50": pct(lat, 0.5), "p95": pct(lat, 0.95), "max": max(lat, default=None), "samples": len(lat),
                      "samples_during_load": sum(in_load),
                      "definition": "Kafka acceptance of the input flow -> Kafka timestamp of the created detection"}
    by = {}
    for x in resources:
        by.setdefault(x["container"], []).append(x)
    r["resources"] = {k: {"cpu_percent_avg": round(sum(v["cpu_percent"] for v in xs) / len(xs), 1),
                          "cpu_percent_max": max(v["cpu_percent"] for v in xs),
                          "memory_mib_max": round(max(v["memory_mib"] or 0 for v in xs), 1), "samples": len(xs)}
                      for k, xs in sorted(by.items())}
    r["unique_workload"] = {"flows_published": published, "flows_stored": r["flows_in_database"],
                            "note": "every import has its own ingestion id, so no published flow is deduplicated away"}
    sustained = {k: r[k][f"best_{REQUIRED_S}s_rate"] for k in ("published", "analysed", "stored")}
    r["nfr01"] = ("NOT VERIFIED: the run is shorter than 300 s" if any(v is None for v in sustained.values()) else
                  "PASS" if all(v >= REQUIRED_RATE for v in sustained.values()) else "FAIL")
    r["nfr02"] = ("NOT VERIFIED: the required load was not offered" if (sustained["published"] or 0) < REQUIRED_RATE else
                  "NOT VERIFIED: no detection was created during the run" if not lat else
                  "PASS" if r["latency_s"]["p95"] <= REQUIRED_P95 else "FAIL")
    Path(args.evidence).mkdir(parents=True, exist_ok=True)
    (Path(args.evidence) / f"{args.name}.json").write_text(json.dumps(r | {"samples": samples}, indent=1) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "imports"}, indent=1))
    return 0 if r["nfr01"] == "PASS" and r["nfr02"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
