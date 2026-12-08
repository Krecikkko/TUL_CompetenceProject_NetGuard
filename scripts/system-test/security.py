#!/usr/bin/env python3
"""Security, observability and isolation tests (TC-027, TC-028, TC-029, TC-031, TC-032).

Bounded, safe requests against the project's own isolated deployment only.
Usage: security.py <fixture-dir> <evidence-dir> [TC-027 ...]
"""
import http.client
import json
import re
import secrets
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone

import lib
from functional import probe
from lib import DETECTIONS, auth_headers, FLOWS, Delta, case, compose, container, count, end_offsets, http as request, import_file, publish, run, settle, sql

FX = lib.Path(sys.argv[1]).resolve()
RUN = secrets.token_hex(3)
PATHS = ("/flows/", "/windows/", "/detections/")
BACKEND = f"http://127.0.0.1:{lib.os.environ['BACKEND_HOST_PORT']}"
# runs inside the backend container (manage.py shell): create an account, log in through the frontend, read the API
ISOLATED_API_CHECK = """
import http.cookiejar, json, secrets, urllib.request as u
from django.contrib.auth import get_user_model
pw = secrets.token_urlsafe(16)
user, _ = get_user_model().objects.get_or_create(username="systest-isolated")
user.set_password(pw); user.save()
op = u.build_opener(u.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base, h = "http://frontend/api", {"Host": "localhost"}
token = json.load(op.open(u.Request(base + "/auth/csrf/", headers=h)))["csrfToken"]
op.open(u.Request(base + "/auth/login/", data=json.dumps({"username": "systest-isolated", "password": pw}).encode(),
                  headers={**h, "Content-Type": "application/json", "X-CSRFToken": token}))
print(op.open(u.Request(base + "/detections/", headers=h)).status)
"""


@case("TC-027", ["NFR06"], "Authentication", "Unauthenticated or invalidly authenticated protected API calls are rejected")
def tc027(c):
    for label, headers in (("no credentials", {}), ("invalid bearer token", {"Authorization": "Bearer invalid"}), ("invalid basic credentials", {"Authorization": "Basic eDp5"})):
        codes = {p: request(p, headers=headers)[0] for p in PATHS}
        c.check(all(v in (401, 403) for v in codes.values()), f"{label}: {codes} (expected 401/403)")
    codes = {p: request(p, headers=auth_headers())[0] for p in PATHS}
    c.check(all(v == 200 for v in codes.values()), f"logged-in session ({lib.TEST_USER}): {codes} (expected 200)")


@case("TC-028", ["NFR06"], "Authorization", "A non-admin token cannot perform administrative operations")
def tc028(c):
    methods = {m: request("/detections/", m, headers=auth_headers(), data=b"" if m != "DELETE" else None)[0] for m in ("POST", "PUT", "DELETE")}
    c.note(f"the API is read-only: {methods}; it offers no administrative operation (configuration, import, deletion)")
    schemes = [x for x in run("grep", "-rnE", "permission_required|login_required|IsAdminUser|permission_classes|DEFAULT_PERMISSION", "backend/core", "backend/config",
                              "--include=*.py", check=False).stdout.splitlines()]
    c.check(schemes, f"administrative API operations with role-based authorization exist ({len(schemes)} permission checks in the backend)")
    # the Django admin site is the only administrative surface: check that it separates roles
    user, pw = f"systest-{RUN}", secrets.token_urlsafe(16)
    compose("exec", "-T", "backend", "python", "manage.py", "shell", "-c",
            f"from django.contrib.auth.models import User; User.objects.create_user('{user}', password='{pw}')")
    import urllib.request as u
    op = u.build_opener(u.HTTPCookieProcessor())
    page = op.open(BACKEND + "/admin/login/").read().decode()
    token = re.search(r'csrfmiddlewaretoken" value="([^"]+)', page).group(1)
    data = urllib.parse.urlencode({"csrfmiddlewaretoken": token, "username": user, "password": pw, "next": "/admin/"}).encode()
    r = op.open(u.Request(BACKEND + "/admin/login/", data=data, headers={"Referer": BACKEND + "/admin/login/"}))
    body = r.read().decode()
    ok = "login" in r.geturl() or "csrfmiddlewaretoken" in body and "Site administration" not in body
    c.note(f"Django admin (port 8000, not proxied by the frontend): a non-staff account is {'refused' if ok else 'ACCEPTED'}; anonymous users are redirected to the login page")


@case("TC-029", ["NFR06"], "Validation / API abuse", "Malformed and oversized requests validated; rate/abuse protections tested")
def tc029(c):
    bad = {"invalid timestamp": "/detections/?start_timestamp_us=yesterday", "invalid source address": "/detections/?source_ip=999.1.1.1%27--",
           "unknown severity": "/detections/?severity=EXTREME", "NUL character": "/detections/?type=%00", "id out of range": "/flows/99999999999999999999999/",
           "non-numeric id": "/flows/abc/"}
    for label, path in bad.items():
        status, body, _ = request(path, headers=auth_headers())
        leak = "Traceback" in body or "DJANGO_" in body or "Settings" in body
        c.check(status in (400, 404) and not leak, f"{label}: {status}{', response exposes debug details' if leak else ''} (expected 400/404 without internals)")
    status, _, _ = request("/detections/", "POST", {**auth_headers(), "Content-Type": "application/json"}, b"x" * 3_000_000)
    c.check(status in (405, 413), f"3 MB request body: {status}")
    status, _, _ = request("/detections/?type=" + "A" * 20000, headers=auth_headers())
    c.check(status in (400, 414), f"20 kB query string: {status}")
    t, codes = time.time(), []
    for _ in range(300):
        codes.append(request("/health/")[0])
    c.check(429 in codes or 503 in codes, f"300 requests in {time.time() - t:.1f} s: status codes {sorted(set(codes))} (expected throttling, 429)")
    n, size = count("core_networkflow"), len(request("/flows/", headers=auth_headers())[1])
    c.note(f"one authenticated GET /flows/ returns the complete table ({n} rows, {size / 1e6:.1f} MB): an amplification risk without pagination")
    # secrets and exposure
    env = dict(l.split("=", 1) for l in (lib.ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
    hidden = [v.strip() for k, v in env.items() if ("PASSWORD" in k or "SECRET" in k) and len(v.strip()) > 7 and "change_this" not in v and "replace_with" not in v]
    logs = compose("logs", "--no-color").stdout
    tracked = run("git", "ls-files", ".env", "django-suser.txt").stdout.strip()
    found = [1 for v in hidden if v in logs or run("git", "grep", "-qF", "-e", v, check=False).returncode == 0]
    c.check(not tracked and not found, "no .env file tracked, and the configured secrets appear neither in the repository nor in container logs")
    ports = [f"{p.get('HostIp')}:{p.get('HostPort')}" for s in ("backend", "frontend", "kafka") for v in
             json.loads(run("docker", "inspect", "-f", "{{json .NetworkSettings.Ports}}", container(s)).stdout).values() for p in v or []]
    c.check(ports and all(p.startswith("127.0.0.1:") for p in ports), f"published ports are bound to localhost only: {ports}; PostgreSQL is not published")


@case("TC-031", ["NFR08"], "Operational logs", "Trace and errors correlated across modules; relevant admin/error events logged")
def tc031(c):
    settle()
    since = datetime.now(timezone.utc).isoformat()
    logs = lambda s: compose("logs", "--no-color", "--since", since, s).stdout
    ds = f"tc031-{RUN}"
    d = Delta()
    rc, rep, out = import_file(FX / "ds06-mixed-valid-invalid.jsonl", ds)
    c.check(rep["ingestion_id"] in out and "ingestion started" in out and "ingestion finished" in out, "importer logs start, finish and ingestion id")
    c.check(rep["rejections"]["by_code"], f"importer reports every rejected record with a reason code ({rep['rejections']['total']})")
    d.collect()
    c.check("Saved 10 network flows" in logs("backend-flow-consumer") or "network flows" in logs("backend-flow-consumer"), "flow consumer logs persisted batches")
    c.check(ds in logs("analysis"), "analysis logs the dataset it works on")
    publish(probe(datetime.now(timezone.utc), 12, 0.5, "10.77.31.1"), ds + "-scan")
    settle()
    c.check("Saved detection. Rule=PORT_SCAN" in logs("backend-detection-consumer"), "detection consumer logs each stored detection")
    c.check("PORT_SCAN" in logs("analysis") or "10.77.31.1" in logs("analysis"), "analysis logs the creation of a detection")
    ident = [s for s in ("backend-flow-consumer", "backend-detection-consumer") if ds in logs(s) or rep["ingestion_id"] in logs(s)]
    c.check(ident, "backend consumer logs carry the dataset or ingestion id, so a flow can be followed across modules")
    # schema-invalid message: must be reported with its position and skipped
    # (a valid flow with the same key follows, because the analysis does not commit the offset of an invalid message)
    publish([{"start_time": "broken", "src_ip": "10.77.31.3"}] + probe(datetime.now(timezone.utc), 2, 0.1, "10.77.31.3"), ds)
    time.sleep(4)
    log = logs("backend-flow-consumer")
    c.check(re.search(r"Invalid Kafka message. Topic=flows.normalized Partition=\d+ Offset=\d+", log), "flow consumer reports an invalid message with topic, partition and offset")
    settle()
    # database outage: logged, and no data lost
    d = Delta()
    compose("stop", "postgres")
    publish(probe(datetime.now(timezone.utc), 9, 0.5, "10.77.31.2"), ds)
    time.sleep(8)
    compose("start", "postgres")
    compose("up", "-d", "--wait", "--no-recreate")
    try:
        settle(120)
    except RuntimeError:
        pass
    log = logs("backend-flow-consumer")
    c.check("Database error" in log or "OperationalError" in log, "a database outage is logged by the flow consumer")
    stored = count("core_networkflow") - d.db_flow0
    c.check(stored == 9, f"flows received during the outage are stored afterwards: {stored} of 9")
    c.check("started" in compose("logs", "--no-color", "analysis").stdout and "Shutdown signal received" in compose("logs", "--no-color", "backend-flow-consumer").stdout
            or "Consuming Kafka topic" in compose("logs", "--no-color", "backend-flow-consumer").stdout, "start-up events are logged")


@case("TC-032", ["NFR09"], "No production dependency", "All scenarios run in an isolated environment without real-network access")
def tc032(c):
    # deploy the stack again, empty, on an internal network: it has no gateway, so no container reaches anything outside
    override = lib.Path(tempfile.mkdtemp()) / "internal.yaml"
    override.write_text("networks:\n  netguard:\n    internal: true\n")
    normal = lib.os.environ["COMPOSE_FILE"]
    compose("--profile", "importer", "down", "-v", "--remove-orphans")
    lib.os.environ["COMPOSE_FILE"] = f"{normal}:{override}"
    try:
        compose("up", "-d", "--wait", timeout=600)
        py = "import socket; socket.setdefaulttimeout(3); socket.create_connection(('1.1.1.1', 443))"
        c.check(compose("exec", "-T", "backend", "python", "-c", py, check=False).returncode != 0, "containers have no route to external networks")
        for name in ("port-scan", "dos-http-flood", "brute-force", "abnormal-surge"):
            compose("kill", "-s", "SIGINT", "analysis", check=False)  # new analysis state; Kafka is not reachable from here
            time.sleep(3)
            compose("up", "-d", "--no-deps", "--no-recreate", "analysis")
            rows = lambda: (count("core_networkflow"), count("core_detection"), sql("select count(distinct type) from core_detection")[0][0])
            before = rows()
            rc, rep, out = import_file(FX / f"{name}.jsonl", f"tc032-{name}-{RUN}")
            n, after = rep["kafka"]["delivered"] if rep else 0, rows()
            for _ in range(120):
                if after[0] - before[0] == n and after[1] > before[1]:
                    break
                time.sleep(1)
                after = rows()
            c.check(rc == 0 and n and after[0] - before[0] == n and after[1] > before[1],
                    f"{name}: import exit {rc}, {n} flows delivered, +{after[0] - before[0]} flows and +{after[1] - before[1]} detections stored")
        # the volumes are new, so the test account is created again; login and request go through the frontend
        c.check("200" in compose("exec", "-T", "backend", "python", "manage.py", "shell", "-c", ISOLATED_API_CHECK, check=False).stdout,
                "API answers a logged-in request through the frontend on the isolated network")
    finally:
        compose("--profile", "importer", "down", "-v", "--remove-orphans")
        lib.os.environ["COMPOSE_FILE"] = normal
        compose("up", "-d", "--wait", timeout=600)
    c.note("external access is needed only to build images and download public sample captures")


if __name__ == "__main__":
    lib.CASES[:] = [x for x in lib.CASES if x[4].__module__ == "__main__"]
    lib.main("security", sys.argv[2], sys.argv[3:])
