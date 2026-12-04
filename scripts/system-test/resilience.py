#!/usr/bin/env python3
"""Resilience tests (TC-024, TC-025) against the isolated stack. Crashes containers of that stack only.

Usage: resilience.py <fixture-dir> <evidence-dir> [TC-024 ...]
"""
import collections
import json
import multiprocessing as mp
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import lib
from functional import probe
from lib import DETECTIONS, FLOWS, Delta, case, compose, container, count, end_offsets, http, import_file, parse_time, publish, run, settle, sql, trigger_time
from performance import generate

FX = lib.Path(sys.argv[1]).resolve()
RUN = uuid.uuid4().hex[:6]


def crash(service):
    """SIGKILL the main process from outside, like an OOM kill. `docker kill` would count as a manual
    stop, after which Docker ignores the restart policy. Only for containers of the isolated project."""
    cid = container(service)
    name, pid, image = run("docker", "inspect", "-f", "{{.Name}} {{.State.Pid}} {{.Image}}", cid).stdout.split()
    assert name.startswith("/netguard-systest") and int(pid) > 1
    run("docker", "run", "--rm", "--pid=host", "--user=0", "--entrypoint", "python", image, "-c", f"import os; os.kill({int(pid)}, 9)")


def state(service):
    r = run("docker", "inspect", "-f", "{{.State.Running}} {{.RestartCount}} {{.State.ExitCode}}", container(service)).stdout.split()
    return {"running": r[0] == "true", "restarts": int(r[1]), "exit_code": int(r[2])}


def under_load(c, name, action, at=20, seconds=70, rate=1000):
    """Run 1,000 flows/s with 8 latency probes/s, inject a failure, reconcile every stage afterwards."""
    settle()
    lib.fresh_analysis()
    d, ds = Delta(), [f"load-{uuid.uuid4().hex[:6]}-{i}" for i in range(6)]
    tmp = c.evidence / f"{name}.tmp"
    c.evidence.mkdir(parents=True, exist_ok=True)
    start = time.time() + 2
    g = mp.get_context("spawn").Process(target=generate, args=(rate, start, start + seconds, ds, 8, lib.BOOTSTRAP, str(tmp)))
    g.start()
    time.sleep(max(0, start + at - time.time()))
    action()
    api_ok = [http("/health/")[0] == 200]
    g.join()
    api_ok.append(http("/health/")[0] == 200)
    info = json.loads(tmp.read_text())
    tmp.unlink()
    t_settled = None
    try:
        settle(180)
        t_settled = time.time()
    except RuntimeError:
        pass  # a stage that stays down never settles: that is a result, not a harness error
    dets = [m["value"] for m in lib.read_range(DETECTIONS, d.det0, end_offsets(DETECTIONS))]
    per = collections.defaultdict(list)
    for x in dets:
        if x["type"] == "PORT_SCAN" and x["method"] == "RULE" and x["duration_seconds"] == 1 and x["severity"] == "LOW":
            per[x["src_ip"]].append(parse_time(x["timestamp"]).timestamp())
    delay = {s: min(per[s]) - t for s, t, _ in info["probes"] if s in per}
    after = any(p[0] in per for p in info["probes"][-16:])  # the last two seconds of load, long after the failure
    r = {"experiment": name, "failure_at_s": at, "flows_sent": info["sent"], "flows_accepted_by_kafka": info["delivered"],
         "flows_in_database": count("core_networkflow") - d.db_flow0, "detections_kafka": len(dets), "detections_database": count("core_detection") - d.db_det0,
         "probes": len(info["probes"]), "probes_without_detection": sum(p[0] not in per for p in info["probes"]),
         "probes_detected_twice": sum(len(v) > 1 for v in per.values()), "longest_detection_delay_s": round(max(delay.values()), 1) if delay else None,
         "detection_works_at_end_of_load": after, "api_available_during_and_after": all(api_ok),
         "all_consumers_caught_up": t_settled is not None}
    c.save(f"{name}.json", r)
    return r


@case("TC-024", ["NFR04"], "Single-instance failure", "Restart/kill one processing instance; the full platform continues processing")
def tc024(c):
    # 1+2: importer killed right after its start / in the middle of its publication while a second importer works
    for phase, after_flows in (("start", 1), ("publication", 20000)):
        settle()
        d, big = Delta(), FX / "quality-calibration.jsonl"
        names = {x: f"netguard-systest-imp-{x}-{RUN}-{phase[:4]}" for x in ("a", "b")}
        procs = {x: subprocess.Popen(["docker", "compose", "--profile", "importer", "run", "--rm", "--no-deps", "-T", "--name", names[x], "-v", f"{FX}:/data/systest:ro",
                                      "pcap-importer", "flows", f"/data/systest/{big.name}", "--dataset-id", f"{phase[:4]}-{x}-{RUN}", "--json"],
                                     cwd=lib.ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for x in names}
        while sum(end_offsets(FLOWS).values()) - sum(d.flow0.values()) < after_flows and procs["a"].poll() is None:
            time.sleep(0.1)
        published = sum(end_offsets(FLOWS).values()) - sum(d.flow0.values())
        run("docker", "kill", names["a"])
        procs["a"].communicate()
        report = json.loads(procs["b"].communicate()[0])[0]
        c.note(f"flow storage caught up after the {phase} test: {lib.drain('netguard-flow-consumer')}, analysis: {lib.drain('netguard-analysis')}")
        per = collections.Counter(m["headers"]["netguard-dataset-id"][5:6] for m in lib.read_range(FLOWS, d.flow0, end_offsets(FLOWS)))
        db = count("core_networkflow") - d.db_flow0
        total = report["records"]["read"]
        c.save(f"tc024-importer-{phase}.json", {"killed_after_flows_published_by_both": published, "exit_code_killed": procs["a"].returncode, "flows_from_killed": per["a"],
                                               "flows_from_survivor": per["b"], "records_per_import": total, "database_rows_added": db})
        c.check(procs["a"].returncode != 0 and procs["b"].returncode == 0 and per["b"] == total and report["kafka"]["complete"],
                f"importer A killed during {phase} (exit {procs['a'].returncode}, {per['a']} of {total} flows published): importer B completed {per['b']} of {total}")
        c.check(db == per["a"] + per["b"], f"every published flow was stored exactly once: {db} = {per['a']} + {per['b']}")
        if phase == "publication":
            rc, rep, _ = import_file(big, f"{phase[:4]}-a-{RUN}")
            lib.drain("netguard-flow-consumer")
            db = count("core_networkflow") - d.db_flow0
            c.note(f"re-running the killed import publishes everything again: {rep['kafka']['delivered']} flows, of which {per['a']} are now stored twice (no resume, no de-duplication)")
    reset()
    # 3: crash of the single analysis instance and of the flow consumer under steady load
    for service in ("analysis", "backend-flow-consumer"):
        r = under_load(c, f"tc024-crash-{service}", lambda: crash(service))
        s = state(service)
        c.check(s["running"] and r['detection_works_at_end_of_load'] and r["all_consumers_caught_up"],
                f"{service} crashed under load: running again {s['running']} (restarts {s['restarts']}), detection working at the end of the load {r['detection_works_at_end_of_load']}, "
                f"all consumers caught up {r['all_consumers_caught_up']}, longest detection delay {r['longest_detection_delay_s']} s")
        c.check(r["api_available_during_and_after"], f"{service} crash: API stayed available")
        c.note(f"{service} crash reconciliation: {r['flows_accepted_by_kafka']} flows accepted, {r['flows_in_database']} stored; "
               f"{r['probes_without_detection']} of {r['probes']} probes lost their detection, {r['probes_detected_twice']} detected twice")
        compose("up", "-d", "--wait", "--no-recreate")
        settle()


def reset():
    """Detection persistence is slow on a large flow table; empty the isolated tables between experiments."""
    lib.drain("netguard-analysis", "netguard-flow-consumer")
    compose("stop", "backend-detection-consumer")
    end = end_offsets(DETECTIONS)
    consumer = lib._client("netguard-detection-consumer")
    consumer.commit(offsets=[lib.TopicPartition(DETECTIONS, p, o) for p, o in end.items()], asynchronous=False)
    consumer.close()
    sql("truncate core_detection, core_windowflow, core_timewindow, core_networkflow restart identity")
    compose("start", "backend-detection-consumer")
    settle()


@case("TC-025", ["NFR04"], "Delayed / duplicate events", "Lateness, duplicate and replay behaviour evaluated; replay must not silently corrupt final alerts")
def tc025(c):
    settle()
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    iso = lambda t: t.isoformat(timespec="microseconds").replace("+00:00", "Z")
    # four failed logins within 1 s: below the brute-force rule (> 5), so no alert is correct
    logins = [{"start_time": iso(at + timedelta(milliseconds=100 * i)), "duration_ms": 0, "src_ip": "127.1.1.1", "src_port": 22, "dst_ip": "10.77.25.1",
               "dst_port": 40000 + i, "protocol": "TCP", "packets": 2, "bytes": 100, "tcp_flags": 20} for i in range(4)]
    d = Delta()
    publish(logins, f"tc025-once-{RUN}")
    once = [x for x in d.collect().detections if x["method"] == "RULE"]
    lib.fresh_analysis()
    d = Delta()
    publish([f for f in logins for _ in (0, 1)], f"tc025-twice-{RUN}")
    d.collect()
    twice = [x for x in d.detections if x["method"] == "RULE"]
    c.check(len(once) == len(twice) == 0, f"duplicated messages do not change the alerts: 4 events -> {len(once)} alerts, the same 4 events delivered twice -> {len(twice)} alerts "
            f"{[x['features'][0] for x in twice][:1]}")
    c.check(d.db_flows == 4, f"duplicated messages are stored once: {d.db_flows} rows for 4 distinct events")
    # one scan of 15 ports in 0.9 s, delivered in order and with the second half 30 s late
    flows = probe(at, 15, 0.9, "10.77.25.2")
    other = probe(at + timedelta(seconds=30), 5, 0.1, "10.77.25.3")
    res = {}
    for name, parts in (("in order", (flows, other)), ("second half delayed", (flows[:7], other, flows[7:]))):
        lib.fresh_analysis()
        d = Delta()
        for part in parts:  # the sources are on different partitions: wait, so that the parts really arrive in this order
            publish(part, f"tc025-{name.split()[0]}-{RUN}")
            lib.drain("netguard-analysis")
        res[name] = sorted((x["duration_seconds"], x["severity"]) for x in d.collect().detections if x["src_ip"] == "10.77.25.2" and x["method"] == "RULE")
    c.check(res["in order"] == res["second half delayed"], f"delayed events give the same alerts: {res}")
    # replay of one dataset id, and the same data under a new id, without a restart in between (issues #12 and #9);
    # the last import is the control: the same data after a restart of the analysis
    keys = []
    for ds in (f"tc025-replay-{RUN}", f"tc025-replay-{RUN}", f"tc025-new-{RUN}", f"tc025-control-{RUN}"):
        if len(keys) in (0, 3):
            lib.fresh_analysis()
        d = Delta()
        import_file(FX / "port-scan.jsonl", ds)
        d.collect()
        keys.append(collections.Counter((x["rule_id"], x["method"], x["severity"], x["duration_seconds"], x["src_ip"], x["window_start"]) for x in d.detections))
    n = [sum(k.values()) for k in keys]
    c.check(keys[0] == keys[2], f"same data under a new dataset id: identical alerts ({n[0]} and {n[2]}, issue #9)")
    c.note(f"control, same data after a restart of the analysis: {'identical' if keys[0] == keys[3] else 'different'} alerts ({n[0]} and {n[3]}; differences without a "
           "restart in between are possible because the order across partitions is not fixed, issue #11)")
    c.check(keys[0] == keys[1], f"re-import with the same dataset id gives identical alerts: {n[0]} first, {n[1]} second, {sum(((keys[0] - keys[1]) + (keys[1] - keys[0])).values())} differ (issue #12)")
    c.note("semantics for late, duplicate and replayed messages were never agreed (Test Plan appendix B); the criterion used is section 8.4: replay must not silently corrupt alerts")


@case("EXP-01", ["NFR04"], "Poison message: extreme duration (ANALYSIS-006)", "One contract-valid extreme flow does not end detection")
def exp01(c):
    settle()
    ds = f"exp01-{RUN}"
    bad = probe(datetime.now(timezone.utc), 2, 0.1, "10.77.41.1")[:1]
    bad[0]["duration_ms"] = 260000000000000
    before = state("analysis")
    publish(bad, ds)
    time.sleep(20)
    after = state("analysis")
    c.check(after["restarts"] == before["restarts"], f"the analysis process survives the flow (restarts {before['restarts']} -> {after['restarts']})")
    c.check("OverflowError" not in compose("logs", "--no-color", "--tail", "200", "analysis").stdout, "no OverflowError in the analysis log")
    d0 = end_offsets(DETECTIONS)
    publish(probe(datetime.now(timezone.utc), 12, 0.5, "10.77.41.1"), ds)
    time.sleep(20)
    found = [m for m in lib.read_range(DETECTIONS, d0, end_offsets(DETECTIONS)) if m["value"]["src_ip"] == "10.77.41.1"]
    c.check(found, f"a port scan published afterwards on the same partition is detected ({len(found)} detections); analysis running: {state('analysis')['running']}")


@case("EXP-02", ["NFR04"], "Poison message: not JSON", "One undecodable message does not stop the consumers")
def exp02(c):
    ds = f"exp02-{RUN}"
    services = ("analysis", "backend-flow-consumer")
    before = {s: state(s) for s in services}
    p = lib.Producer({"bootstrap.servers": lib.BOOTSTRAP})
    p.produce(FLOWS, key=b"10.77.42.1", value=b"not json", headers=[("netguard-dataset-id", ds.encode())])
    p.flush(30)
    publish(probe(datetime.now(timezone.utc), 12, 0.5, "10.77.42.1"), ds)
    time.sleep(60)
    for s, g in zip(services, ("netguard-analysis", "netguard-flow-consumer")):
        a, n = state(s), lib.lag(g)
        c.check(a["running"] and a["restarts"] == before[s]["restarts"] and n == 0, f"{s}: running {a['running']}, restarts {before[s]['restarts']} -> {a['restarts']}, lag after 60 s {n}")


if __name__ == "__main__":
    lib.CASES[:] = [x for x in lib.CASES if x[4].__module__ == "__main__"]
    lib.main("resilience", sys.argv[2], sys.argv[3:])
