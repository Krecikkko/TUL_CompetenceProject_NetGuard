#!/usr/bin/env python3
"""Synthetic paced load (formerly the NFR01 / NFR02 benchmark TC-021, TC-022) against the isolated stack.

Superseded for NFR01 / NFR02 by perf_pcap.py, which uses a real capture through the real importer. Kept because
resilience.py uses generate() as background load while it injects failures.

A paced generator publishes normalized FlowEvents to flows.normalized exactly as the importer
does (same contract, key and dataset header), because the importer reads files as fast as it can and
cannot be paced. Everything behind the broker is the real system.

Latency probes: several times per second a source that is never reused contacts lib.SCAN new ports within
one tick. Flow number PORT_T[0] + 1 exceeds the 1 s port-scan rule (Config.PortConnectedTresh), so the
resulting detection belongs to exactly one known input flow. Clock: generator and containers run on the same kernel.

Usage: performance.py <evidence-dir> <name> [--rate 5100] [--seconds 310] [--warmup 30] [--datasets 6]
"""
import argparse
import json
import multiprocessing as mp
import random
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import lib
from lib import DETECTIONS, FLOWS, GROUPS, end_offsets, lag, read_range, sql

SERVICE = "127.1.1.1"
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def generate(rate, start, stop, datasets, probes_per_s, bootstrap, out):
    from confluent_kafka import Producer
    failed, acks = [0, 0], []

    def delivered(err, msg):
        failed[0 if err else 1] += 1
        if not err and failed[1] % 100 == 0:  # produce call -> acknowledged by Kafka
            acks.append(msg.latency())
    p = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True, "acks": "all", "linger.ms": 5,
                  "queue.buffering.max.messages": 1000000})
    r, sent, probes, next_probe, n_probe = random.Random(7), 0, [], start + 1, 0
    heads = [[("netguard-dataset-id", d.encode())] for d in datasets]
    conn = 0

    def put(i, t, src, sport, dst, dport, packets, size, flags, proto="TCP"):
        p.produce(FLOWS, key=src.encode(), headers=heads[i], on_delivery=delivered, value=(
            '{"start_time":"%s","duration_ms":%s,"src_ip":"%s","src_port":%d,"dst_ip":"%s","dst_port":%d,"protocol":"%s",'
            '"packets":%d,"bytes":%d,"tcp_flags":%s}' % (iso(t), 0, src, sport, dst, dport, proto, packets, size, flags)).encode())
    late, pauses, prev = 0.0, [], time.time()
    while True:
        now = time.time()
        if now - prev > 1:  # the loop sleeps 5 ms: a longer gap means the host or VM was paused
            pauses.append({"at_s": round(prev - start, 1), "seconds": round(now - prev, 1)})
        prev = now
        if now >= stop:
            break
        due = int((now - start) * rate)
        late = max(late, (due - sent) / rate)
        while sent < due:
            if now >= next_probe:
                i, src = n_probe % len(datasets), f"172.{16 + n_probe // 62500}.{n_probe // 250 % 250}.{n_probe % 250 + 1}"
                for port in range(lib.SCAN):
                    t = time.time()
                    put(i, t, src, 5000, SERVICE, 1000 + port, 1, 60, "null", "UDP")
                    if port == lib.PORT_T[0]:
                        probes.append((src, t, i))
                sent += lib.SCAN
                n_probe += 1
                next_probe += 1 / probes_per_s
                continue
            # one connection = request flow + response flow; 5,000 clients keep every client unsuspicious
            i, c = conn % len(datasets), r.randrange(5000)
            client, sport = f"10.{10 + c // 2500}.{c % 2500 // 250}.{c % 250 + 1}", 32768 + conn % 28000
            put(i, now, client, sport, SERVICE, 443, 6, 1800, 27)
            put(i, now, SERVICE, 443, client, sport, 9, 9000, 27)
            conn += 1
            sent += 2
        p.poll(0)
        time.sleep(0.005)
    p.flush(60)
    json.dump({"sent": sent, "delivered": failed[1], "failed": failed[0], "max_generator_delay_s": round(late, 3), "host_pauses": pauses,
               "publication_latency_s": stats_dict(acks), "probes": probes}, open(out, "w"))


def pct(values, q):
    v = sorted(values)
    return round(v[min(len(v) - 1, max(0, -(-len(v) * q // 100) - 1))], 3) if v else None


def _group(probes, first, key):
    out = {}
    for p in probes:
        if p[0] in first:
            out.setdefault(key(p), []).append(first[p[0]][0] - p[1])
    return out


def stats_dict(values):
    return {"samples": len(values), "min": pct(values, 0), "p50": pct(values, 50), "p95": pct(values, 95), "p99": pct(values, 99),
            "max": max(values) and round(max(values), 3)} if values else {"samples": 0}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("evidence"), a.add_argument("name")
    a.add_argument("--rate", type=int, default=5100), a.add_argument("--seconds", type=int, default=310)
    a.add_argument("--warmup", type=int, default=30), a.add_argument("--datasets", type=int, default=6)
    a.add_argument("--drain-timeout", type=int, default=900)
    a = a.parse_args()
    lib.settle()
    run = uuid.uuid4().hex[:6]
    datasets = [f"perf-{run}-{i}" for i in range(a.datasets)]
    services = [s for s in lib.compose("ps", "--services", "--status", "running").stdout.split()]
    ids = {cid[:12]: s for s in services for cid in lib.compose("ps", "-q", s).stdout.split()}
    state = lambda: {c: subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}} {{.RestartCount}} {{.State.Running}} {{.State.OOMKilled}}", c],
                                       capture_output=True, text=True).stdout.strip() for c in ids}
    state0, det0, flow0 = state(), end_offsets(DETECTIONS), end_offsets(FLOWS)
    ins = lambda t: int(sql(f"select n_tup_ins from pg_stat_user_tables where relname='{t}'")[0][0])
    db0, dbd0 = ins("core_networkflow"), ins("core_detection")
    start = time.time() + 3
    m0, m1 = start + a.warmup, start + a.warmup + a.seconds  # formal measurement interval
    tmp = Path(a.evidence) / f"{a.name}-generator.tmp"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    gen = mp.get_context("spawn").Process(target=generate, args=(a.rate, start, m1, datasets, 8, lib.BOOTSTRAP, str(tmp)))
    gen.start()
    samples, usage, done = [], [], threading.Event()

    def sampler():
        while not done.is_set():
            t = time.time()
            ends, dets = sum(end_offsets(FLOWS).values()) - sum(flow0.values()), sum(end_offsets(DETECTIONS).values()) - sum(det0.values())
            lags = {g: lag(g) for g in GROUPS}
            samples.append({"t": round(t - m0, 1), "published": ends, "analysed": ends - lags["netguard-analysis"], "consumed": ends - lags["netguard-flow-consumer"],
                            "db_flows": ins("core_networkflow") - db0, "detections": dets, "db_detections": ins("core_detection") - dbd0,
                            "lag_analysis": lags["netguard-analysis"], "lag_flow_consumer": lags["netguard-flow-consumer"], "lag_detection_consumer": lags["netguard-detection-consumer"]})
            time.sleep(max(0, 5 - (time.time() - t)))

    def resources():
        while not done.is_set():
            out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.ID}} {{.CPUPerc}} {{.MemUsage}}", *ids], capture_output=True, text=True).stdout
            for line in out.splitlines():
                cid, cpu, mem = line.split()[:3]
                num = float("".join(ch for ch in mem if ch.isdigit() or ch == "."))
                usage.append((time.time() - m0, ids.get(cid[:12], cid), float(cpu.rstrip("%")), num * (1024 if "GiB" in mem else 1)))
            time.sleep(2)
    threads = [threading.Thread(target=f) for f in (sampler, resources)]
    for t in threads:
        t.start()
    gen.join()
    end_load = time.time()
    by_partition = {g: lag(g, by_partition=True) for g in GROUPS}
    flows1 = end_offsets(FLOWS)
    drained = {}
    while time.time() - end_load < a.drain_timeout and len(drained) < len(GROUPS):
        for g in GROUPS:
            if g not in drained and lag(g) == 0:
                drained[g] = round(time.time() - end_load, 1)
        time.sleep(1)
    done.set()
    for t in threads:
        t.join()
    g = json.loads(tmp.read_text())
    tmp.unlink()
    time.sleep(3)
    dets = read_range(DETECTIONS, det0, end_offsets(DETECTIONS))

    # latency: acceptance by the platform input (Kafka produce call) -> detection.timestamp / Kafka append time
    first = {}
    for m in dets:
        d = m["value"]
        if d["type"] == "PORT_SCAN" and d["method"] == "RULE" and d["duration_seconds"] == 1:
            first[d["src_ip"]] = min(first.get(d["src_ip"], (1e18, 0)), (lib.parse_time(d["timestamp"]).timestamp(), m["timestamp"] / 1000))
    probes = [p for p in g["probes"] if m0 <= p[1] <= m1]
    lat = [first[s][0] - t for s, t, _ in probes if s in first]
    slices = lambda key: {k: {"p95": pct(v, 95), "max": round(max(v), 3)} for k, v in sorted(_group(probes, first, key).items())}

    at = lambda key, t: min(samples, key=lambda s: abs(s["t"] - t))[key]
    inside = [s for s in samples if 0 <= s["t"] <= a.seconds]
    span = inside[-1]["t"] - inside[0]["t"]
    rate = {k: round((inside[-1][k] - inside[0][k]) / span, 1) for k in ("published", "analysed", "consumed", "db_flows", "detections", "db_detections")}
    res = {}
    for svc in sorted({u[1] for u in usage}):
        u = [x for x in usage if x[1] == svc and 0 <= x[0] <= a.seconds]
        if u:
            res[svc] = {"cpu_pct_mean": round(sum(x[2] for x in u) / len(u), 1), "cpu_pct_max": max(x[2] for x in u), "mem_mib_max": round(max(x[3] for x in u))}
    s1 = state()
    out = {"name": a.name, "commit": lib.run("git", "rev-parse", "HEAD").stdout.strip(), "started": iso(start), "target_rate": a.rate, "measured_seconds": a.seconds,
           "warmup_seconds": a.warmup, "datasets": len(datasets), "replicas": {s: list(ids.values()).count(s) for s in services},
           "generator": {k: v for k, v in g.items() if k != "probes"}, "rates_per_s_in_interval": rate,
           "flows_in_interval": {k: inside[-1][k] - inside[0][k] for k in ("published", "analysed", "db_flows")},
           "backlog_at_end": {k: inside[-1][k] for k in ("lag_analysis", "lag_flow_consumer", "lag_detection_consumer")},
           "backlog_max": {k: max(s[k] for s in inside) for k in ("lag_analysis", "lag_flow_consumer", "lag_detection_consumer")},
           "flows_by_partition": {p: flows1[p] - flow0[p] for p in flows1}, "backlog_by_partition_at_end": by_partition,
           "drain_seconds_after_load": {k: drained.get(k, f"not drained after {a.drain_timeout} s") for k in GROUPS},
           "latency_s_acceptance_to_detection": {**stats_dict(lat), "probes_sent": len(probes), "missing": len(probes) - len(lat)},
           "unanswered_probes": [{"dataset": i, "at_s": round(t - m0, 1)} for src, t, i in probes if src not in first][:20],
           "latency_by_dataset": slices(lambda p: p[2]), "latency_by_30s": slices(lambda p: int((p[1] - m0) // 30 * 30)),
           "restarted_or_stopped": [ids[c] for c in ids if state0[c] != s1[c]],
           "analysis_crashes": lib.analysis_crashes(iso(start)), "resources": res, "timeline": samples}
    # Pass rule, fixed before the formal runs. Load is offered slightly above 5,000/s so that the measured rate can be
    # compared with 5,000 without a tolerance. Analysis commits one offset per flow asynchronously and those commits queue
    # up, so its committed lag overstates the backlog; partitions are FIFO, so the probe latency bounds the real one.
    L = out["latency_s_acceptance_to_detection"]
    answered = bool(lat) and L["missing"] == 0
    everything = sorted(lat) + [None] * L["missing"]  # a probe without a detection counts as slower than any other
    L["p95_counting_missing"] = everything[-(-len(everything) * 95 // 100) - 1] if everything else None
    L["share_within_3_s"] = round(sum(x <= 3 for x in lat) / len(everything), 3) if everything else None
    out["stages_sustained"] = {
        "offered_and_accepted": rate["published"] >= 5000 and g["failed"] == 0 and span >= 300,
        "analysis": (answered and L["max"] <= 3) or rate["analysed"] >= 5000,
        "flow_persistence": rate["db_flows"] >= 5000,
        "detection_persistence": rate["db_detections"] >= 0.95 * rate["detections"]}
    out["measured_span_s"] = round(span, 1)
    out["valid_run"] = not g["host_pauses"]
    out["nfr01_sustained"] = all(out["stages_sustained"].values()) and not out["restarted_or_stopped"]
    out["nfr02_p95_le_3s"] = answered and L["p95"] <= 3 and out["stages_sustained"]["offered_and_accepted"]
    (Path(a.evidence) / f"{a.name}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "timeline"}, indent=1))


if __name__ == "__main__":
    main()
