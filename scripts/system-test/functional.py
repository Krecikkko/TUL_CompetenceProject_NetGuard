#!/usr/bin/env python3
"""Functional system tests (TC-001 ... TC-020, TC-035, TC-036) against the isolated stack.

Usage: functional.py <fixture-dir> <evidence-dir> [TC-00x ...]
"""
import collections
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import lib
from lib import (API, DETECTIONS, FLOWS, FRONTEND, PORT_T, SCAN, Delta, case, compose, container, count, end_offsets, get, http,
                 import_file, parse_time, publish, read_range, run, settle, sql, trigger_time)

FX = lib.Path(sys.argv[1]).resolve()
RUN = uuid.uuid4().hex[:6]
MANIFEST = {e["file"]: e for e in lib.json.loads((FX / "manifest.json").read_text())["datasets"]}
RULES = ("PORT_SCAN", "DOS_LIKE", "BRUTE_FORCE_LIKE", "ABNORMAL_CONNECTION_PATTERN")
_imported = {}


def scenario(c, name):
    """Import a labelled dataset once through the full pipeline; returns its Delta."""
    if name not in _imported:
        lib.fresh_analysis()
        d = Delta()
        rc, rep, out = import_file(FX / f"{name}.jsonl", f"{name}-{RUN}")
        if rc or rep["records"]["rejected"]:
            raise RuntimeError(f"fixture {name} not imported cleanly: {rc} {rep and rep['records']}")
        d.report = rep
        _imported[name] = d.collect()
        c.save(f"detections-{name}.json", summary(d.detections))
    return _imported[name]


def summary(dets):
    n = collections.Counter((d["type"], d["rule_id"], d["method"], d["severity"], d["duration_seconds"]) for d in dets)
    return [dict(zip(("type", "rule_id", "method", "severity", "window_s", "count"), (*k, v))) for k, v in sorted(n.items())]


def flows_first(send):
    """Run an experiment with the detection consumer held back until all flows are in the database,
    so window-to-flow links cannot be lost to the race between the two backend consumers."""
    d = Delta()
    compose("stop", "backend-detection-consumer")
    try:
        send()
        lib.time.sleep(2)
        lib.drain("netguard-analysis", "netguard-flow-consumer", timeout=300)
        lib.time.sleep(2)
    finally:
        compose("start", "backend-detection-consumer")
    return d.collect()


def linked_triggers(c, dets):
    """(detections, with the triggering flow linked, without any linked flow) as seen through the API."""
    api = {(r["rule_id"], r["source_ip"], r["method"], r["severity"], parse_time(r["detected_at_us"])): r for r in lib.get_all("/detections/")}
    linked = empty = 0
    for x in dets:
        r = api[(x["rule_id"], x["src_ip"], x["method"], x["severity"], parse_time(x["timestamp"]))]
        flows, t = get(f"/windows/{r['window']}/flows/")["results"], trigger_time(x)
        empty += not flows
        linked += any(abs((parse_time(f["start_timestamp_us"]) - t).total_seconds()) < 0.001 and f["source_ip"] == x["src_ip"] for f in flows)
    return len(dets), linked, empty


def attributed(dets, name):
    """Detections of the expected type that match the labelled interval and, if labelled, the affected source."""
    e = MANIFEST[f"{name}.jsonl"]
    lo, hi = map(parse_time, e["anomaly_interval"])
    hit = [d for d in dets if d["type"] == e["expected_type"] and lo <= trigger_time(d) <= hi]
    if e.get("affected_source"):
        hit = [d for d in hit if e["affected_source"] in (d["src_ip"], d["dst_ip"])]
    return hit


# ------------------------------------------------------------------------ ingestion
@case("TC-001", ["F01"], "Valid PCAP/flow input", "Import valid labelled data; accepted counts preserved and reported")
def tc001(c):
    for file, accepted in (("known-packets.pcap", 4), ("ds06-valid.csv", 20), ("normal.jsonl", MANIFEST["normal.jsonl"]["records"])):
        d = Delta()
        rc, rep, _ = import_file(FX / file, f"tc001-{file.split('.')[-1]}-{RUN}")
        d.collect()
        c.check(rc == 0 and rep["status"] == "COMPLETED" and rep["flows"]["normalized"] == accepted,
                f"{file}: exit {rc}, {rep['status']}, {rep['flows']['normalized']} flows (expected {accepted})")
        c.check(len(d.flows) == accepted and d.db_flows == accepted, f"{file}: Kafka +{len(d.flows)}, database +{d.db_flows}")
        c.check(rep["source"]["sha256"] == MANIFEST[file]["sha256"], f"{file}: report carries the input SHA-256")
    rc, rep, _ = import_file(lib.ROOT / "modules/pcap-importer/tests/data/pcap/synscan.pcapng", f"tc001-synscan-{RUN}")
    settle()
    c.check(rc == 0 and rep["flows"]["normalized"] > 0, f"synscan.pcapng (public sample): {rep['flows']['normalized']} flows")


@case("TC-002", ["F01"], "Invalid import", "Corrupt/unsupported input rejected with an actionable error, no partial silent corruption")
def tc002(c):
    for file, kind, code in (("ds06-corrupt.pcap", "pcap", None), ("ds06-empty.jsonl", "flows", "FILE_EMPTY"),
                             ("ds06-unsupported.xlsx", "flows", None), ("ds06-unsupported.xlsx", "pcap", None),
                             ("ds06-bad-header.csv", "flows", "INVALID_DATASET_HEADER"), ("does-not-exist.pcap", "pcap", "FILE_NOT_FOUND")):
        before = end_offsets(FLOWS)
        rc, rep, _ = import_file(FX / file, f"tc002-{RUN}", kind)
        err = (rep or {}).get("error") or {}
        c.check(rc == 1 and err.get("code") and (code is None or err["code"] == code) and end_offsets(FLOWS) == before,
                f"{file} as {kind}: exit {rc}, {err.get('code')}: {err.get('message', '')[:90]}; nothing published")
    d = Delta()
    rc, rep, _ = import_file(FX / "ds06-mixed-valid-invalid.jsonl", f"tc002-mixed-{RUN}")
    d.collect()
    c.check(rep["records"] == {"read": 18, "accepted": 10, "rejected": 8} and len(d.flows) == d.db_flows == 10,
            f"10 valid + 8 invalid records: {rep['records']}, codes {rep['rejections']['by_code']}, Kafka +{len(d.flows)}, database +{d.db_flows}")
    rc, rep, _ = import_file(FX / "ds06-truncated.pcap", f"tc002-trunc-{RUN}")
    c.check(rep["rejections"]["total"] and any("incomplete" in w for w in rep["warnings"]),
            f"truncated capture: {rep['status']}, warning '{(rep['warnings'] or [''])[0][:80]}'")
    c.note(f"a partly rejected import exits 0 (COMPLETED_WITH_REJECTIONS) unless --fail-on-rejections is given")
    settle()


@case("TC-003", ["F02"], "Flow model coverage", "Mandatory flow fields populated correctly from known packets")
def tc003(c):
    d = Delta()
    rc, rep, _ = import_file(FX / "known-packets.pcap", f"tc003-{RUN}")
    d.collect()
    base = "2026-01-10T12:00:00"
    # (start, duration_ms, src, sport, dst, dport, proto, packets, bytes, flags), derived by hand from write_pcap();
    # bytes count the IP layer (documented convention, pcap-importer/docs/DESIGN.md section 7)
    expect = {(f"{base}Z", 250.0, "10.10.0.10", 40000, "10.20.0.5", 443, "TCP", 4, 4 * 40 + 100, 0x1B),
              (f"{base}.001Z", 0.0, "10.20.0.5", 443, "10.10.0.10", 40000, "TCP", 1, 40, 0x12),
              (f"{base}.300Z", 0.0, "10.10.0.10", 40001, "10.10.0.2", 53, "UDP", 1, 20 + 8 + 30, None),
              (f"{base}.400Z", 0.0, "10.10.0.10", None, "10.20.0.5", None, "ICMP", 1, 20 + 8 + 24, None)}
    norm = lambda v: (parse_time(v["start_time"]), float(v["duration_ms"]), v["src_ip"], v["src_port"], v["dst_ip"], v["dst_port"],
                      v["protocol"], v["packets"], v["bytes"], v["tcp_flags"])
    got = {norm(m["value"]) for m in d.flows}
    want = {(parse_time(e[0]), *e[1:]) for e in expect}
    for e in sorted(want, key=str):
        near = [g for g in got if g[2:7] == e[2:7]]
        c.check(e in got, f"{e[6]} {e[2]}:{e[3]} -> {e[4]}:{e[5]}: expected {e[1], e[7], e[8], e[9]} (ms, packets, bytes, flags), got {[(g[1], *g[7:]) for g in near]}")
    rows = sql("select extract(epoch from duration_us)*1000, host(source_ip), source_port, host(destination_ip), destination_port, protocol, "
               f"packet_count, byte_count, tcp_flags from core_networkflow order by id desc limit {len(d.flows)}")
    db = {(float(r[0]), *r[1:]) for r in rows}
    s = lambda x: "" if x is None else str(x)
    c.check(db == {(g[1], *(s(x) for x in g[2:])) for g in got}, "all fields identical in PostgreSQL")
    rc, rep, _ = import_file(FX / "ds06-missing-tcp-flags.jsonl", f"tc003-flags-{RUN}")
    settle()
    nulls = sql("select count(*) from (select tcp_flags from core_networkflow order by id desc limit 3) t where tcp_flags is null")
    c.check(rep["records"]["accepted"] == 3 and nulls == [["3"]], "missing optional TCP flags are accepted and stored as NULL, not 0")


# --------------------------------------------------------------- features and windows
def probe(at, n, span_s, src, dst="10.20.0.9"):
    """n UDP flows from one source to n different ports, evenly spread over exactly span_s seconds."""
    return [{"start_time": (at + timedelta(microseconds=round(i * span_s * 1e6 / (n - 1)))).isoformat(timespec="microseconds").replace("+00:00", "Z"),
             "duration_ms": 0, "src_ip": src, "src_port": 5000, "dst_ip": dst, "dst_port": 1000 + i, "protocol": "UDP",
             "packets": 2, "bytes": 200, "tcp_flags": None} for i in range(n)]


@case("TC-004", ["F03"], "Feature formulas", "Packets/s, bytes/s, connections/window, unique ports/hosts and new-connection rate match references")
def tc004(c):
    at = datetime.now(timezone.utc).replace(microsecond=0)
    n = PORT_T[0] + 1
    d = flows_first(lambda: publish(probe(at, n, 1.0, "10.77.4.1"), f"tc004-{RUN}"))
    c.note("statistics are read with the detection consumer held back until all flows were stored (formula test without the race, see TC-020)")
    det = [x for x in d.detections if x["src_ip"] == "10.77.4.1" and x["method"] == "RULE"]
    # the probe: n UDP flows (2 packets, 200 bytes each) from one host to n ports of ONE address within 1 s
    feats = {f["name"]: f["value"] for f in (det[0]["features"] if det else [])}
    c.check(det and det[0]["features"][0] == {"name": "Ports Scanned", "value": n}, f"primary feature: reported {det and det[0]['features'][0]}, reference Ports Scanned = {n}")
    ref_det = {"Unique destination ports": n, "Unique destination addresses": 1, "Connections in window": n,
               "New connections per second": float(n), "Packets per second": 2.0 * n, "Bytes per second": 200.0 * n}
    for k, v in ref_det.items():
        c.check(feats.get(k) == v, f"detection evidence {k}: reported {feats.get(k)}, reference {v}")
    row = max((r for r in get("/detections/?source_ip=10.77.4.1")["results"] if r["method"] == "RULE"), key=lambda r: r["id"])
    st = get(f"/windows/{row['window']}/statistics/")
    ref = {"total_network_flows": n, "packets_per_second": 2.0 * n, "bytes_per_second": 200.0 * n, "active_connections": n,
           "connections_per_window": n, "unique_destination_ports": n, "unique_destination_addresses": 1,
           "new_connections": n, "new_connection_rate": float(n)}
    c.save("tc004-window-statistics.json", {"reported": st, "reference": ref, "detection_features": feats, "detection_reference": ref_det})
    for k, v in ref.items():
        c.check(st.get(k) == v, f"window statistics {k}: API {st.get(k)}, reference {v}")


@case("TC-005", ["F04"], "Streaming integration", "Events reach processing through the broker and are consumed continuously")
def tc005(c):
    d, seen = Delta(), []
    for i in range(20):  # paced stream: detections must appear while the stream is still running
        publish(probe(datetime.now(timezone.utc), SCAN, 0.5, f"10.77.5.{i + 1}"), f"tc005-{RUN}")
        lib.time.sleep(1)
        seen.append((sum(end_offsets(DETECTIONS).values()) - sum(d.det0.values()), lib.lag("netguard-analysis")))
    c.save("tc005-progress.json", [{"second": i + 1, "detections_so_far": a, "analysis_lag": b} for i, (a, b) in enumerate(seen)])
    d.collect()
    c.check(seen[2][0] > 0, f"detections published during the stream ({[a for a, _ in seen][::4]} at seconds 1,5,9,...)")
    c.check(max(b for _, b in seen) <= 60, f"consumer lag stays bounded while streaming (max {max(b for _, b in seen)})")
    c.check(d.db_flows == len(d.flows) == 20 * SCAN and d.db_dets == len(d.detections), f"flows Kafka {len(d.flows)} = database {d.db_flows} = {20 * SCAN} sent; detections Kafka {len(d.detections)} = database {d.db_dets}")


@case("TC-006", ["F05"], "Window boundaries", "Independent 1 s, 10 s and 60 s aggregation including boundary timestamps")
def tc006(c):
    d, at = Delta(), datetime(2026, 2, 1, tzinfo=timezone.utc)
    # port-scan rule: more than PORT_T distinct ports in 1 / 10 / 60 s (Config.PortConnectedTresh)
    a, b, e = (t + 1 for t in PORT_T)
    plan = [(a, 1.0, [1], f"{a} ports in exactly 1 s"), (a, 1.001, [], f"{a} ports in 1.001 s"), (b, 10.0, [10], f"{b} ports in exactly 10 s"),
            (b, 10.01, [], f"{b} ports in 10.01 s"), (e, 60.0, [60], f"{e} ports in exactly 60 s"), (e, 60.06, [], f"{e} ports in 60.06 s"),
            (a - 1, 0.5, [], f"{a - 1} ports in 0.5 s (threshold not exceeded)"), (e, 0.9, [1, 10, 60], f"{e} ports in 0.9 s")]
    for i, (n, span, _, _) in enumerate(plan):
        lib.fresh_analysis()  # every case uses the same event time
        publish(probe(at, n, span, f"10.77.6.{i + 1}"), f"tc006-{i}-{RUN}")
    d.collect()
    for i, (n, span, want, text) in enumerate(plan):
        got = sorted({x["duration_seconds"] for x in d.detections if x["src_ip"] == f"10.77.6.{i + 1}" and x["method"] == "RULE"})
        c.check(got == want, f"{text}: windows {got}, expected {want}")
    long = probe(at, a, 1.0, "10.77.6.99")
    for f in long:
        f["duration_ms"] = 30000
    lib.fresh_analysis()
    d = Delta()
    publish(long, f"tc006-long-{RUN}")
    d.collect()
    hit = [x for x in d.detections if x["src_ip"] == "10.77.6.99" and x["duration_seconds"] == 1]
    ends = parse_time(hit[0]["window_start"]) + timedelta(seconds=1) if hit else None
    c.note(f"ANALYSIS-005 reproduced: 30 s long flows end (and are windowed) at 00:00:30-00:00:31, the detection reports a window ending {ends and ends.time()}"
           if ends and ends < at + timedelta(seconds=10) else f"ANALYSIS-005 not reproduced: window end {ends}")


# ------------------------------------------------------------------ detection scenarios
def control(c, dets, text, strict):
    """The Test Plan demands a control without alerts for TC-007 and TC-008. For the others it is an observation."""
    n = f"{text}: {len(dets)} detections {dict(collections.Counter((x['rule_id'], x['method']) for x in dets))}"
    c.check(not dets, n) if strict else c.note(f"{'FALSE POSITIVES' if dets else 'clean'}, {n}")


def detect(c, names, primary, strict=True):
    e = MANIFEST[f"{primary[0]}.jsonl"]["expected_type"]
    for name in names:
        for suffix in ("", "-other-service"):
            d = scenario(c, name + suffix)
            hit = attributed(d.detections, name + suffix)
            m = collections.Counter(x["method"] for x in hit)
            text = f"{name} (monitored service {MANIFEST[f'{name + suffix}.jsonl']['monitored_service']}): {len(hit)} matching {e} detections {dict(m)}"
            rule_hit = m["RULE"] > 0
            if name in primary and not suffix:
                c.check(rule_hit, text)
            else:
                c.note(("detected by rule: " if rule_hit else "NOT detected by rule: ") + text)
    ctrl = [x for x in scenario(c, "normal").detections if x["type"] == e]
    control(c, ctrl, f"normal control, {e}", strict)
    other = [x for x in scenario(c, "normal-other-service").detections if x["type"] == e]
    c.note(f"normal control with the service at another address: {len(other)} {e} detections")


@case("TC-007", ["F06", "F14"], "Port Scan", "Labelled scan yields a PORT_SCAN detection; benign control does not")
def tc007(c):
    detect(c, ["port-scan"], ["port-scan"])


@case("TC-008", ["F06", "F14"], "DoS-like/flood", "High-volume directed traffic yields a DOS_LIKE detection; benign control does not")
def tc008(c):
    detect(c, ["dos-http-flood", "dos-held-open", "dos-syn-flood", "dos-distributed"], ["dos-http-flood", "dos-held-open"])


@case("TC-009", ["F06", "F14"], "Brute Force-like", "Repeated same-service attempts yield an appropriate classified alert; benign retries evaluated")
def tc009(c):
    detect(c, ["brute-force"], ["brute-force"], strict=False)


@case("TC-010", ["F06", "F14"], "Abnormal pattern", "Baseline shift yields an appropriate abnormal connection detection")
def tc010(c):
    # rule or second method: the requirement is a deviation from the baseline profile
    for name in ("abnormal-surge", "abnormal-transfer", "abnormal-fan-out"):
        hit = attributed(scenario(c, name).detections, name)
        text = f"{name}: {len(hit)} matching detections {dict(collections.Counter((x['rule_id'], x['method']) for x in hit))}"
        (c.check(hit, text) if name != "abnormal-fan-out" else c.note(text))
    rule = [x for n in ("abnormal-surge", "abnormal-transfer") for x in attributed(scenario(c, n).detections, n) if x["method"] == "RULE"]
    c.note(f"of these, {len(rule)} come from the rule-based detector (default rules: > 2,500 flows/s or > 1 GB per 10 s)")
    ctrl = [x for x in scenario(c, "normal").detections if x["type"] == "ABNORMAL_CONNECTION_PATTERN"]
    control(c, ctrl, "normal control, ABNORMAL_CONNECTION_PATTERN", strict=False)


@case("TC-013", ["F08"], "Detection schema", "ID, timestamp, type, severity, confidence in [0,1], source, destination and window stored")
def tc013(c):
    scenario(c, "port-scan")
    rows = get("/detections/")["results"]
    need = ("id", "detected_at_us", "type", "severity", "confidence", "source_ip", "destination_ip", "window", "method", "rule_id")
    bad = [r["id"] for r in rows if any(r.get(k) in (None, "") for k in need)]
    c.check(rows and not bad, f"{len(rows)} stored detections, all of {', '.join(need)} present ({len(bad)} incomplete)")
    c.check(len({r["id"] for r in rows}) == len(rows), "detection IDs unique")
    c.check({r["type"] for r in rows} <= set(RULES), f"types {sorted({r['type'] for r in rows})}")
    c.check(all(0 <= r["confidence"] <= 1 for r in rows), "confidence within [0,1]")
    c.note("the ID is assigned by the database; the Kafka DetectionEvent has none")


@case("TC-014", ["F09"], "Explainable alert", "Textual rationale and key measured feature values")
def tc014(c):
    rows = get("/detections/")["results"]
    c.check(all(r["explanation"].strip() and r["key_feature_values"] for r in rows), f"{len(rows)} detections carry an explanation and feature values")
    f = scenario(c, "port-scan")
    x = next(d for d in f.detections if d["type"] == "PORT_SCAN" and d["method"] == "RULE" and d["duration_seconds"] == 1)
    c.check(x["features"][0]["value"] > PORT_T[0], f"value is the measured feature behind the rule (> {PORT_T[0]} ports/1 s): {x['features'][0]}")
    c.note(f"example: {x['explanation']!r}; threshold and z-score are not part of the evidence, one feature per detection")
    c.save("tc014-example.json", x)


# ------------------------------------------------------------- persistence, API, dashboard
@case("TC-015", ["F10"], "Persistence and restart", "Flows, detections, configuration and history survive a restart")
def tc015(c):
    before = (count("core_networkflow"), count("core_detection"), count("core_timewindow"))
    digest = "select md5(string_agg(t::text, ',' order by id)) from core_detection t"
    h0 = sql(digest)
    compose("restart", "postgres", "backend", "backend-flow-consumer", "backend-detection-consumer")
    compose("up", "-d", "--wait", "--no-recreate")
    after = (count("core_networkflow"), count("core_detection"), count("core_timewindow"))
    c.check(before == after and h0 == sql(digest), f"flows/detections/windows identical after restarting database and backend: {after}")
    d = Delta()
    publish(probe(datetime.now(timezone.utc), SCAN, 0.5, "10.77.15.1"), f"tc015-{RUN}")
    d.collect()
    c.check(d.db_flows == SCAN and d.db_dets == len(d.detections) > 0,
            f"new data is persisted after the restart: {d.db_flows} of {SCAN} flows, {d.db_dets} of {len(d.detections)} detections")
    tables = [t for (t,) in sql("select tablename from pg_tables where schemaname='public' order by 1")]
    c.check(any("config" in t or "setting" in t for t in tables), f"detection configuration persisted; tables: {', '.join(t for t in tables if t.startswith('core'))}")


@case("TC-016", ["F11"], "API endpoints", "Current, historical, statistical and alert data with valid schemas")
def tc016(c):
    for path, keys in (("/health/", {"status"}), ("/flows/", {"count", "results"}), ("/windows/", {"count", "results"}), ("/detections/", {"count", "results"})):
        status, body, _ = http(path, headers=lib.auth_headers())  # the API requires a session since NFR06
        data = lib.json.loads(body) if status == 200 else {}
        # list endpoints return one page (default limit 500, newest first) and the total count
        ok = status == 200 and keys <= set(data) and (path == "/health/" or len(data["results"]) == min(data["count"], 500))
        c.check(ok, f"GET {path}: {status}, {data.get('count', '')} records, {len(data.get('results', ()))} on the first page, {len(body) / 1e6:.1f} MB")
    det = get("/detections/")["results"][-1]
    for path in (f"/detections/{det['id']}/", f"/detections/{det['id']}/window/", f"/windows/{det['window']}/", f"/windows/{det['window']}/statistics/",
                 f"/windows/{det['window']}/flows/", f"/windows/{det['window']}/detection/", "/flows/%s/" % sql("select max(id) from core_networkflow")[0][0]):
        status = http(path, headers=lib.auth_headers())[0]
        c.check(status == 200, f"GET {path}: {status}")
    status = http("/detections/999999999/", headers=lib.auth_headers())[0]
    c.check(status == 404, f"unknown id: {status}")
    st = get("/statistics/")
    c.check(isinstance(st, dict) and st, f"GET /statistics/ (overall traffic statistics): keys {sorted(st)[:8]}")
    page = get("/flows/?limit=5&offset=0")
    c.check(len(page["results"]) <= 5 and page["count"] >= len(page["results"]), f"/flows/ is paginated: limit 5 -> {len(page['results'])} of {page['count']}")


def browser(fn):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        # the dashboard requires a login (NFR06): reuse the API session of the test account
        cookies = dict(x.split("=", 1) for x in lib.auth_headers()["Cookie"].split("; "))
        ctx.add_cookies([{"name": k, "value": v, "url": FRONTEND} for k, v in cookies.items()])
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        fn(page)
        b.close()
        return errors


def open_page(page, path):
    page.goto(FRONTEND + path)
    page.wait_for_load_state("networkidle", timeout=90000)
    page.wait_for_timeout(500)
    return page.inner_text("main") if page.locator("main").count() else page.inner_text("body")


@case("TC-017", ["F12"], "Dashboard", "Live traffic, alerts, statistics and drill-down to detection evidence")
def tc017(c):
    det = next(r for r in get("/detections/?type=PORT_SCAN")["results"] if r["method"] == "RULE")
    flows, dets = count("core_networkflow"), count("core_detection")

    def go(page):
        text = open_page(page, "/")
        c.check(str(dets) in text and str(flows) in text, f"overview shows {dets} detections and {flows} flows (= database)")
        sev = dict(sql("select severity, count(*) from core_detection group by 1"))
        c.check(all(v in text for v in sev.values()), f"overview shows the severity distribution {sev}")
        c.check(page.locator("svg.recharts-surface").count() >= 2, "overview renders two charts")
        page.screenshot(path=c.evidence / "tc017-overview.png")
        text = open_page(page, "/detections")
        c.check(f"Server count: {dets}" in text, "detection list shows the database count")
        text = open_page(page, f"/detections/{det['id']}")
        value = str(list(det["key_feature_values"].values())[0])
        c.check(all(x in text for x in (det["type"], det["severity"], det["source_ip"], det["explanation"][:40], value)),
                f"detail of #{det['id']} shows type, severity, source, explanation and feature value {value}")
        page.screenshot(path=c.evidence / "tc017-detection.png")
        c.check(f"Flow count: {flows}" in open_page(page, "/flows"), "traffic explorer shows the database flow count")
        c.check("Window" in open_page(page, f"/windows/{det['window']}"), "time window page renders")
        # live update: new traffic must appear without reloading the page
        open_page(page, "/detections")
        d = Delta()
        publish(probe(datetime.now(timezone.utc), SCAN, 0.5, "10.77.17.1"), f"tc017-{RUN}")
        d.collect()
        new = count("core_detection")
        try:
            page.get_by_text(f"Server count: {new}").wait_for(timeout=45000)
            ok = True
        except Exception:
            ok = False
        c.check(ok and new > dets, f"new detections appear on the open page without reload ({dets} -> {new}, 30 s polling)")
    errors = browser(go)
    c.check(not errors, f"no JavaScript errors {errors[:2]}")


@case("TC-018", ["F13"], "History filters", "Time/type/severity/source filters produce correctly constrained results")
def tc018(c):
    rows = lib.get_all("/detections/")
    times = sorted(r["detected_at_us"] for r in rows)
    lo, hi = times[len(times) // 4], times[len(times) // 2]
    q = lib.urllib.request.quote
    r0 = rows[0]
    P = parse_time
    tests = [("type=PORT_SCAN", lambda r: r["type"] == "PORT_SCAN"), ("severity=LOW", lambda r: r["severity"] == "LOW"),
             (f"source_ip={r0['source_ip']}", lambda r: r["source_ip"] == r0["source_ip"]),
             (f"start_timestamp_us={q(lo)}&end_timestamp_us={q(hi)}", lambda r: P(lo) <= P(r["detected_at_us"]) <= P(hi)),
             (f"type=BRUTE_FORCE_LIKE&severity=LOW&start_timestamp_us={q(lo)}", lambda r: r["type"] == "BRUTE_FORCE_LIKE" and r["severity"] == "LOW" and P(r["detected_at_us"]) >= P(lo)),
             ("method=STATISTICAL", lambda r: r["method"] == "STATISTICAL"),
             ("type=PORT_SCAN&severity=CRITICAL&source_ip=203.0.113.250", lambda r: False)]
    for query, f in tests:
        got, want = {r["id"] for r in lib.get_all(f"/detections/?{query}")}, {r["id"] for r in rows if f(r)}
        c.check(got == want, f"API ?{query[:90]}: {len(got)} of {len(rows)} records, reference {len(want)}")
    status = http("/detections/?severity=NONE", headers=lib.auth_headers())[0]
    c.check(status == 400, f"API ?severity=NONE (value outside the enum): {status}, expected 400 (input validation, TC-029)")

    def go(page):
        want = len([r for r in rows if r["type"] == "PORT_SCAN" and r["severity"] == "MEDIUM"])
        open_page(page, "/history")
        page.select_option("#filter-severity", "MEDIUM")
        page.fill("#filter-type", "PORT_SCAN")
        with page.expect_response(lambda r: "severity=MEDIUM" in r.url and "type=PORT_SCAN" in r.url) as resp:
            page.click("button:has-text('Apply Filters')")
        page.wait_for_timeout(1000)
        c.check(resp.value.json()["count"] == want, f"history page filter (severity MEDIUM, type PORT_SCAN): {resp.value.json()['count']} records, reference {want}")
        body = page.locator("table tbody").last.inner_text()
        c.check("PORT_SCAN" in body and "BRUTE_FORCE" not in body and "CRITICAL" not in body, "the rendered table holds only matching rows")
        page.screenshot(path=c.evidence / "tc018-history-filter.png")
    browser(go)


@case("TC-019", ["F14"], "Simulator modes", "Normal plus all four anomaly types reproducibly generated by the simulator")
def tc019(c):
    files = [f for f in run("git", "ls-files", "modules/traffic-simulator").stdout.split() if not f.endswith(".gitkeep")]
    services = compose("config", "--services").stdout.split()
    c.check(files, f"modules/traffic-simulator contains an implementation ({len(files)} files besides .gitkeep)")
    c.check(any("simul" in s for s in services), "Compose defines a simulator service")
    c.note("the simulator is excluded from this campaign by the project owner; scripts/system-test/fixtures.py is test data, not a simulator")


# ------------------------------------------------------------------------- traceability
@case("TC-020", ["F15", "NFR08"], "End-to-end trace", "A selected input record can be followed to its detection, API and dashboard")
def tc020(c):
    d = scenario(c, "port-scan")
    ids = {m["headers"].get("netguard-flow-id") for m in d.flows}
    c.check(len(ids) == len(d.flows) and None not in ids, f"input -> Kafka: {len(ids)} flows carry a unique netguard-flow-id header")
    cols = [x for (x,) in sql("select column_name from information_schema.columns where table_name in ('core_networkflow','core_detection')")]
    c.check(any(x in cols for x in ("flow_id", "ingestion_id", "dataset_id", "trace_id")), f"a correlation identifier is stored with flows or detections (columns: {', '.join(sorted(set(cols)))})")
    named = [x for x in d.detections if x["_dataset_id"] and x["_trigger_flow_id"] in ids]
    c.check(d.detections and len(named) == len(d.detections),
            f"detections name their dataset and triggering flow (Kafka headers netguard-dataset-id, netguard-trigger-flow-id): "
            f"{len(named)} of {len(d.detections)}, every trigger flow id is one of the imported flows")
    api = {r["event_id"]: r for r in lib.get_all(f"/detections/?dataset_id={d.detections[0]['_dataset_id']}")}
    ok = [x for x in d.detections if api.get(x["_detection_id"], {}).get("trigger_flow_id") == x["_trigger_flow_id"]]
    c.check(len(ok) == len(d.detections), f"the API returns dataset and triggering flow of each detection: {len(ok)} of {len(d.detections)}")
    # content-based trace: is the flow that triggered the detection linked to it in the database?
    pick = lambda d: [x for x in d.detections if x["type"] == "PORT_SCAN" and x["method"] == "RULE"]
    n, linked, empty = linked_triggers(c, pick(d))
    c.check(n and linked == n, f"triggering flow linked to its detection through /windows/<id>/flows/: {linked} of {n} ({empty} detections have no linked flow at all)")
    lib.fresh_analysis()
    d2 = flows_first(lambda: import_file(FX / "port-scan.jsonl", f"tc020-{RUN}"))
    n, linked, empty = linked_triggers(c, pick(d2))
    c.note(f"same import with the detection consumer held back until all flows were stored: {linked} of {n} linked, {empty} without any flow "
           "(the difference is the race between the two backend consumers)")


# ------------------------------------------------------------------------ configuration
@case("TC-035", ["F06", "F09"], "Configurable thresholds", "Changing documented thresholds changes the decision, with correct evidence")
def tc035(c):
    def ports_detected(n, tag):
        d = Delta()
        src = f"10.77.35.{n}"
        publish(probe(datetime.now(timezone.utc), n, 0.5, src), f"tc035-{tag}-{n}-{RUN}")
        d.collect()
        return [x for x in d.detections if x["src_ip"] == src and x["method"] == "RULE" and x["duration_seconds"] == 1]
    t = PORT_T[0]
    low, high, new = t * 4 // 5, t + 5, t // 2
    c.check(not ports_detected(low, "default") and ports_detected(high, "default"), f"default threshold {t}: {low} ports no detection, {high} ports detection")
    conf = (lib.ROOT / "modules/analysis/Scripts/Config.py").read_text()
    changed = lib.re.sub(r"PortConnectedTresh\s*=\s*\[\s*\d+", f"PortConnectedTresh = [{new}", conf, count=1)
    assert changed != conf
    tmp = c.evidence / "tc035-Config.py"
    tmp.write_text(changed)
    over = c.evidence / "tc035-override.yaml"
    over.write_text(f"services:\n  analysis:\n    volumes:\n      - {tmp.resolve()}:/app/Config.py:ro\n")
    env = {**os.environ, "COMPOSE_FILE": os.environ["COMPOSE_FILE"] + f":{over.resolve()}"}
    try:
        compose("kill", "-s", "SIGINT", "analysis")
        run("docker", "compose", "up", "-d", "--no-deps", "analysis", env=env)
        hit = ports_detected(low, "changed")
        values = sorted(x["features"][0]["value"] for x in hit)  # one alert per severity step; partitions are unordered
        c.check(values and values[0] == new + 1, f"threshold changed to {new}: {low} ports detected, first alert at {values[:1]} ports (expected {new + 1})")
    finally:
        compose("kill", "-s", "SIGINT", "analysis", check=False)
        compose("up", "-d", "--no-deps", "--force-recreate", "analysis")
        tmp.unlink()
        over.unlink()
    c.check(not ports_detected(low, "restored"), f"default restored: {low} ports no detection")
    c.note("thresholds are Python constants (modules/analysis/Scripts/Config.py): changing them needs a rebuilt image or a mounted file plus a restart")


@case("TC-036", ["F08", "F10"], "Severity/confidence validity", "Severity within LOW/MEDIUM/HIGH/CRITICAL, confidence bounded, persisted and retrievable")
def tc036(c):
    kafka = [m["value"] for m in read_range(DETECTIONS, {}, end_offsets(DETECTIONS))]
    sev = collections.Counter(x["severity"] for x in kafka)
    c.check(set(sev) <= {"LOW", "MEDIUM", "HIGH", "CRITICAL"}, f"severities {dict(sev)}")
    c.check(all(0 <= x["confidence"] <= 1 for x in kafka), f"confidence in [0,1]: min {min(x['confidence'] for x in kafka)}, max {max(x['confidence'] for x in kafka)}")
    msgs = read_range(DETECTIONS, {}, end_offsets(DETECTIONS))
    by_id = {m["headers"].get("netguard-detection-id"): (m["value"]["severity"], m["value"]["confidence"]) for m in msgs}
    api = {r["event_id"]: (r["severity"], r["confidence"]) for r in lib.get_all("/detections/")}
    c.check(None not in by_id and api == by_id,
            f"severity/confidence of all {len(by_id)} distinct detections identical in the API ({len(kafka)} messages; a redelivered "
            f"detection carries the same id and is stored once); API rows {len(api)}")
    c.note("HIGH is never produced: FlowHandler.JudgeSeverity returns only LOW, MEDIUM or CRITICAL" if not sev["HIGH"] else "HIGH observed")


if __name__ == "__main__":
    lib.main("functional", sys.argv[2], sys.argv[3:])
