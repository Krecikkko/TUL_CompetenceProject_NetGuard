#!/usr/bin/env python3
"""PCAP scenarios of scenarios.json through the real pipeline: pcap-importer -> Kafka -> analysis -> backend -> API.

  scenario.py --list
  scenario.py [--evidence DIR] [--timeout S] all | <name> ...

Per scenario: check the stack, restart the analysis with the scenario's serviceIp (and verify it), import the
capture with the real importer (split over several importers if the scenario says so), wait with a bounded timeout
until every consumer has caught up, and evaluate only what this import added to Kafka and PostgreSQL.

Status: PASS, FAIL (a check did not hold; 'known_failure' in the catalogue gives the documented cause) or BLOCKED
(the run could not be completed: missing capture, stack not ready, wrong serviceIp, timeout). Writes
<evidence>/scenarios.json and <evidence>/scenario-<name>.json. Exit code 1 unless every scenario passed.
Needs the environment of env.sh (isolated stack) or scripts/run_demo.py.
"""
import argparse
import collections
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import lib
from lib import DETECTIONS, FLOWS, Delta, compose, end_offsets, import_file, parse_time

HERE = Path(__file__).resolve().parent
CATALOGUE = json.loads((HERE / "scenarios.json").read_text())
SEVERITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
SERVICES = ("kafka", "postgres", "backend", "backend-flow-consumer", "backend-detection-consumer", "analysis", "frontend")


def say(text):
    print(text, flush=True)


def capture_path(name, verify=False):
    """Absolute path of a catalogue capture; generates synthetic ones. Raises FileNotFoundError with instructions."""
    cap = CATALOGUE["captures"][name]
    path = lib.ROOT / cap["path"]
    if not path.is_file() and cap.get("generator"):
        lib.run(sys.executable, *cap["generator"].split(), path)
    if not path.is_file():
        raise FileNotFoundError(f"capture '{name}' missing: put it at {cap['path']} (size {cap['size']} bytes, "
                                f"SHA-256 {cap['sha256']}); see docs/testing/TEST_DATA_MANIFEST.md")
    if path.stat().st_size != cap["size"]:
        raise FileNotFoundError(f"{cap['path']} has {path.stat().st_size} bytes, the catalogue expects {cap['size']}: a different file")
    if verify:
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != cap["sha256"]:
            raise FileNotFoundError(f"{cap['path']}: SHA-256 {h.hexdigest()} differs from the catalogue")
    return path


def preflight():
    running = set(compose("ps", "--status", "running", "--format", "{{.Service}}").stdout.split())
    missing = [s for s in SERVICES if s not in running]
    if missing:
        raise RuntimeError(f"services not running: {missing} (start the stack first)")
    status = lib.http("/health/")[0]
    if status != 200:
        raise RuntimeError(f"API health check returned {status}")


def relevant(d, expect):
    hosts = set(expect["hosts"])
    pair = {d["src_ip"], d["dst_ip"]}
    if not (pair & hosts if expect.get("match") == "any" else pair <= hosts):
        return False
    if expect.get("event_interval"):
        # the detection's window [start, start + W] must overlap the labelled anomaly interval
        a, b = (parse_time(x) for x in expect["event_interval"])
        w = timedelta(seconds=d["duration_seconds"])
        s = parse_time(d["window_start"])
        return s <= b and s + w >= a
    return True


def field_checks(d):
    """Representative mandatory fields of one detection (F08, F09); exact values are not compared."""
    def ok_time(v):
        try:
            return parse_time(v).tzinfo is not None
        except (TypeError, ValueError):
            return False
    feats = d.get("features") or []
    return {
        "type and rule": bool(d.get("type")) and bool(d.get("rule_id")),
        "source and destination": bool(d.get("src_ip")) and bool(d.get("dst_ip")),
        "severity in LOW/MEDIUM/HIGH/CRITICAL": d.get("severity") in SEVERITIES,
        "confidence in [0, 1]": isinstance(d.get("confidence"), (int, float)) and 0 <= d["confidence"] <= 1,
        "timestamp with time zone": ok_time(d.get("timestamp")),
        "window start and duration": ok_time(d.get("window_start")) and d.get("duration_seconds") in (1, 10, 60),
        "explanation": isinstance(d.get("explanation"), str) and len(d["explanation"]) > 10,
        "feature evidence": bool(feats) and all("name" in f and isinstance(f.get("value"), (int, float)) for f in feats),
    }


def trace(d, dataset):
    """Traceability (F15): the detection of this import is found through the API (filtered by its dataset), with its
    window, the flow that raised it and the window's flows of the same dataset."""
    rows = lib.get(f"/detections/?dataset_id={dataset}&source_ip={d['src_ip']}&type={d['type']}&method={d['method']}&limit=5000")["results"]
    match = [r for r in rows if r.get("rule_id") == d["rule_id"] and r.get("destination_ip") == d["dst_ip"]
             and parse_time(r["detected_at_us"]) == parse_time(d["timestamp"])]
    if not match:
        return {"found_in_api": False}
    r = max(match, key=lambda r: r["id"])
    out = {"found_in_api": True, "detection_id": r["id"], "window_id": r.get("window"), "dataset_id": r.get("dataset_id")}
    t = lib.get(f"/detections/{r['id']}/flows/?limit=5")
    trig = t.get("trigger_flow") or {}
    out.update(trigger_flow_id=t.get("trigger_flow_id"), trigger_flow_found=bool(trig), window_flows=t["count"])
    if trig:
        # The trigger must have been active in the window: it starts in it, or it is a long flow that started earlier
        # and is still running in it. The importer emits a flow when it ends, so a long flow reaches the analysis
        # after flows that started later, and the analysis counts it in the window open at that time.
        w0 = parse_time(t["window"]["start_timestamp_us"])
        w1 = w0 + duration(t["window"]["duration_us"])
        f0 = parse_time(trig["start_timestamp_us"])
        f1 = f0 + duration(trig["duration_us"])
        # A late flow (it had ended before the window began, e.g. from a second importer that is behind in event
        # time) is counted in the window open when it arrives. That is accepted only if the analysis flagged it as
        # late (header netguard-trigger-late) and it really lies before the window.
        late = d.get("_trigger_late") == "1"
        hosts = {trig["source_ip"], trig["destination_ip"]} == {d["src_ip"], d["dst_ip"]}
        out.update(trigger_flow_start_in_window=w0 <= f0 <= w1, trigger_flow_late=late,
                   trigger_flow_in_window=hosts and ((f0 <= w1 and f1 >= w0) or (late and f1 < w0)))
    return out


def duration(text):
    """A DRF duration ("[D ]HH:MM:SS[.ffffff]") as a timedelta."""
    days, _, hms = text.rpartition(" ")
    h, m, sec = hms.split(":")
    return timedelta(days=int(days or 0), hours=int(h), minutes=int(m), seconds=float(sec))


def summary(dets):
    n = collections.Counter((d["type"], d["rule_id"], d["method"], d["src_ip"], d["dst_ip"]) for d in dets)
    return [dict(zip(("type", "rule_id", "method", "src_ip", "dst_ip"), k), count=v) for k, v in n.most_common()]


def run_imports(path, sc, dataset, workdir, progress):
    """Import the capture with 1 or N concurrent importers; returns per-importer results."""
    n = sc.get("importers", 1)
    if n == 1:
        files = [path]
    else:
        split = json.loads(lib.run(sys.executable, HERE / "split_pcap.py", path, workdir, "--parts", n).stdout)
        files = [Path(p["file"]) for p in split]
    results = [None] * n

    def one(k):
        t0 = time.time()
        rc, rep, out = import_file(files[k], dataset)
        results[k] = {"file": files[k].name, "exit_code": rc, "report": rep, "started": t0, "finished": time.time(),
                      "output_tail": "\n".join(x for x in out.splitlines() if not x.startswith("  "))[-3000:] if rc else ""}
    threads = [threading.Thread(target=one, args=(k,)) for k in range(n)]
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        progress()
        time.sleep(2)
    for t in threads:
        t.join()
    return files, results


def reference_flows(path):
    """Flows of a single import of the whole capture, computed locally without Kafka (same importer code)."""
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([sys.executable, "-m", "netguard_ingest", "--log-level", "ERROR", "pcap", str(path), "--no-kafka",
                        "--output-dir", out], cwd=lib.ROOT / "modules/pcap-importer", check=True, capture_output=True, timeout=1800,
                       stdin=subprocess.DEVNULL)
        f = next(Path(out).glob("ing-*/flows.jsonl"))
        return collections.Counter(json.dumps(json.loads(line), sort_keys=True) for line in f.open())


def run_scenario(name, timeout=900, verify=False, show=say):
    sc = CATALOGUE["scenarios"][name]
    expect = sc.get("expect")
    r = {"scenario": name, "title": sc["title"], "capture": CATALOGUE["captures"][sc["capture"]]["path"],
         "service_ip": sc["service_ip"], "expected": expect, "synthetic": sc.get("synthetic", False),
         "known_failure": sc.get("known_failure"), "checks": [], "observations": [], "status": None, "error": None,
         "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    def check(ok, text):
        r["checks"].append({"ok": bool(ok), "text": text})
        show(f"  {'ok  ' if ok else 'FAIL'} {text}")

    def note(text):
        r["observations"].append(text)
        show(f"  note {text}")

    t0 = time.time()
    try:
        show(f"== {name}: {sc['title']}")
        show(f"   capture {r['capture']}" + ("  [SYNTHETIC TEST DATA]" if r["synthetic"] else ""))
        show(f"   expected {expect['type'] + ' by ' + '/'.join(expect['methods']) if expect else 'no anomaly (observation only)'}; serviceIp {sc['service_ip']}")
        if sc.get("known_failure"):
            show(f"   KNOWN FAILING: {sc['known_failure']['cause']}: {sc['known_failure']['detail']}")
        path = capture_path(sc["capture"], verify)
        preflight()
        r["service_ip_active"], restarted, r["configuration_id"] = lib.configure_analysis(sc["service_ip"])
        show(f"   analysis {'restarted with' if restarted else 'already runs with'} serviceIp {r['service_ip_active']} "
             f"(stored configuration #{r['configuration_id']} verified through the API)")
        d = Delta()
        dataset = f"scn-{name}-{uuid.uuid4().hex[:6]}"
        r["dataset"] = dataset
        f0, k0 = sum(d.flow0.values()), sum(d.det0.values())

        fault = sc.get("fault")
        if fault:
            r["fault"] = dict(fault, restarts_before=lib.state(fault["service"])["restarts"])

        def progress():
            published = sum(end_offsets(FLOWS).values()) - f0
            show(f"   ... flows published {published}, analysis lag {lib.lag('netguard-analysis')}, "
                 f"detections {sum(end_offsets(DETECTIONS).values()) - k0}")
            if fault and "injected_at" not in r["fault"] and published >= fault["after_flows"]:
                lib.crash(fault["service"])
                r["fault"]["injected_at"] = time.time()
                r["fault"]["flows_published_at_injection"] = published
                show(f"   !!! {fault['service']} killed (SIGKILL) after {published} published flows")
        with tempfile.TemporaryDirectory() as work:
            os.chmod(work, 0o755)  # the importer container runs as another user and must read the parts
            files, imports = run_imports(path, sc, dataset, Path(work), progress)
        r["imports"] = [{k: v for k, v in i.items() if k != "report"} | {
            "flows": i["report"] and i["report"]["flows"], "packets": i["report"] and i["report"]["packets"],
            "rejected_frames": i["report"] and i["report"]["rejections"]["by_code"]} for i in imports]
        if any(i["exit_code"] or not i["report"] for i in imports):
            raise RuntimeError(f"import failed: {[(i['file'], i['exit_code'], i['output_tail']) for i in imports]}")
        published = sum(i["report"]["flows"]["normalized"] for i in imports)
        show(f"   import finished: {published} flows; waiting for analysis and storage (at most {timeout} s)")
        if fault:
            f = r["fault"]
            check("injected_at" in f, f"fault injected: {fault['service']} killed after {f.get('flows_published_at_injection')} published flows")
            deadline = time.time() + 120
            while time.time() < deadline:
                st = lib.state(fault["service"])
                if st["running"] and st["restarts"] > f["restarts_before"]:
                    break
                time.sleep(0.5)
            f["state_after"], f["seconds_until_running_again"] = st, round(time.time() - f.get("injected_at", time.time()), 1)
            check(st["running"] and st["restarts"] > f["restarts_before"],
                  f"{fault['service']} restarted by its restart policy: {st}, about {f['seconds_until_running_again']} s after the kill")
            if fault["service"] == "analysis":
                note("analysis processing was interrupted while it restarted; the in-memory windows and statistics of the "
                     "running dataset were lost, the uncommitted batch (at most 2,000 flows) is processed again")
            else:
                note(f"{fault['service']} was interrupted while it restarted; its uncommitted batch is delivered again")
        lib.settle(timeout)
        d.collect()
        progress()
        dets = d.detections
        r["detections_total"] = len(dets)
        r["detections"] = summary(dets)
        rejected = collections.Counter()
        for i in imports:
            rejected.update(i["report"]["rejections"]["by_code"])
        if rejected:
            note(f"frames rejected by the importer: {dict(rejected)}")
        check(len(d.flows) == published, f"flows in Kafka {len(d.flows)} = flows reported by the importer {published}")
        check(d.db_flows == len(d.flows), f"flows stored {d.db_flows} = flows in Kafka {len(d.flows)}")
        check(d.db_dets == len(dets), f"detections stored {d.db_dets} = detections in Kafka {len(dets)}")

        if len(imports) > 1:
            check(all(i["report"]["flows"]["normalized"] > 0 for i in imports),
                  f"every importer delivered flows: {[i['report']['flows']['normalized'] for i in imports]}")
            overlap = min(i["finished"] for i in imports) - max(i["started"] for i in imports)
            check(overlap > 0, f"importers ran at the same time (overlap {overlap:.1f} s)")
            ref = reference_flows(path)
            got = collections.Counter(json.dumps(f["value"], sort_keys=True) for f in d.flows)
            check(got == ref, f"flows of all parts = flows of one importer on the whole capture ({sum(got.values())} vs {sum(ref.values())}, identical: {got == ref})")

        forbid = sc.get("forbid")
        if forbid:
            bad = [x for x in dets if x["method"] in forbid["methods"]]
            check(not bad, f"no {'/'.join(forbid['methods'])} detection on the benign control: {len(bad)} {summary(bad)[:5]}")
            other = [x for x in dets if x["method"] not in forbid["methods"]]
            if other:
                note(f"{len(other)} detections by other methods on benign data (false positives of that method): "
                     f"{dict(collections.Counter((x['type'], x['method']) for x in other))}")
        elif expect is None:
            note(f"{len(dets)} detections on a capture without labels (not counted as false positives): "
                 f"{dict(collections.Counter((x['type'], x['method']) for x in dets))}")
        else:
            same = [x for x in dets if x["type"] == expect["type"]]
            hit = [x for x in same if x["method"] in expect["methods"] and relevant(x, expect)]
            by_method = {m: sum(1 for x in same if x["method"] == m and relevant(x, expect)) for m in ("RULE", "STATISTICAL")}
            r["method_comparison"] = by_method
            check(hit, f"{expect['type']} by {'/'.join(expect['methods'])} involving {expect['hosts']}"
                       f"{' in ' + ' .. '.join(expect['event_interval']) if expect.get('event_interval') else ''}: {len(hit)} detections")
            if hit:
                first = hit[0]
                r["example_detection"] = first
                for text, ok in field_checks(first).items():
                    check(ok, f"detection field: {text}")
                t = trace(first, dataset)
                r["traceability"] = t
                check(t["found_in_api"] and t.get("window_id") and t.get("dataset_id") == dataset,
                      f"detection retrievable through the API with its time window and dataset: {t.get('detection_id')}, window {t.get('window_id')}")
                check(t.get("trigger_flow_found") and t.get("trigger_flow_in_window") and t.get("window_flows", 0) > 0,
                      f"traceable to its input: triggering flow {t.get('trigger_flow_id')} stored and active in or flagged late for the window "
                      f"({'starts in it' if t.get('trigger_flow_start_in_window') else 'late flow flagged by the analysis, counted in the open window' if t.get('trigger_flow_late') else 'long flow that started before it'}), "
                      f"{t.get('window_flows')} flows of the dataset in the window")
            unrelated = [x for x in same if not relevant(x, expect)]
            if unrelated:
                note(f"{len(unrelated)} {expect['type']} detections outside the scenario hosts/interval (not accepted): {summary(unrelated)[:5]}")
            note(f"{expect['type']} involving the scenario: RULE {by_method['RULE']}, STATISTICAL {by_method['STATISTICAL']}")
            other = collections.Counter((x["type"], x["method"]) for x in dets if x["type"] != expect["type"])
            if other:
                note(f"additional detections of other types: {dict(other)}")
        r["status"] = "PASS" if r["checks"] and all(c["ok"] for c in r["checks"]) else "FAIL"
    except Exception as e:  # the run could not be completed: no verdict about the system
        r["status"], r["error"] = "BLOCKED", f"{type(e).__name__}: {e}"
        show(f"  BLOCKED {r['error']}")
        if not isinstance(e, (FileNotFoundError, RuntimeError)):
            show(traceback.format_exc()[-1500:])
    r["duration_s"] = round(time.time() - t0, 1)
    tag = " (known failure: " + sc["known_failure"]["cause"] + ")" if r["status"] == "FAIL" and sc.get("known_failure") else ""
    show(f"-> {name} {r['status']}{tag}")
    return r


def main():
    a = argparse.ArgumentParser(description="Run PCAP scenarios of scenarios.json")
    a.add_argument("names", nargs="*")
    a.add_argument("--list", action="store_true")
    a.add_argument("--evidence", default="test-results/scenarios")
    a.add_argument("--timeout", type=int, default=900, help="bounded wait for processing, seconds")
    a.add_argument("--verify-checksums", action="store_true")
    args = a.parse_args()
    if args.list or not args.names:
        for k, v in CATALOGUE["scenarios"].items():
            print(f"{k:16} {v['title']:52} {CATALOGUE['captures'][v['capture']]['path']}" + ("  (known failure)" if v.get("known_failure") else ""))
        return 0
    names = list(CATALOGUE["scenarios"]) if args.names == ["all"] else args.names
    unknown = [n for n in names if n not in CATALOGUE["scenarios"]]
    if unknown:
        sys.exit(f"unknown scenario(s): {unknown}; see --list")
    ev = Path(args.evidence)
    ev.mkdir(parents=True, exist_ok=True)
    commit = lib.run("git", "rev-parse", "HEAD").stdout.strip()
    target = ev / "scenarios.json"
    results = {r["scenario"]: r for r in json.loads(target.read_text())} if target.exists() else {}
    for n in names:  # sequentially: one analysis state at a time
        r = run_scenario(n, args.timeout, args.verify_checksums)
        r["commit"] = commit
        (ev / f"scenario-{n}.json").write_text(json.dumps(r, indent=1, default=str) + "\n")
        results[n] = {k: v for k, v in r.items() if k not in ("detections", "example_detection")}
        target.write_text(json.dumps(list(results.values()), indent=1, default=str) + "\n")
    print()
    for n in names:
        r = results[n]
        kf = CATALOGUE["scenarios"][n].get("known_failure")
        print(f"{n:16} {r['status']:8}{' known failure: ' + kf['cause'] if kf and r['status'] == 'FAIL' else ''}")
    return 0 if all(results[n]["status"] == "PASS" for n in names) else 1


if __name__ == "__main__":
    sys.exit(main())
