"""Shared helpers for the NetGuard system tests. Needs the isolated stack and environment
variables of scripts/system-test/env.sh; only reads from or publishes to that stack."""
import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from confluent_kafka import Consumer, Producer, TopicPartition

ROOT = Path(__file__).resolve().parents[2]
MAIN_STACK = os.environ.get("NETGUARD_ALLOW_MAIN_STACK") == "1"  # explicit opt-in of scripts/run_demo.py --main-stack
if not (os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("netguard-systest") or MAIN_STACK):
    sys.exit("refusing to run: source scripts/system-test/env.sh first (isolated stack only)")
API, FRONTEND, BOOTSTRAP = os.environ["API_URL"], os.environ["FRONTEND_URL"], os.environ["KAFKA_BOOTSTRAP_SERVERS"]
FLOWS, DETECTIONS = "flows.normalized", "detections.created"
GROUPS = {"netguard-analysis": FLOWS, "netguard-flow-consumer": FLOWS, "netguard-detection-consumer": DETECTIONS}


def run(*cmd, check=True, timeout=600, **kw):
    # Child processes (docker compose exec/run) must not read the caller's stdin: the demo menu reads its choices there.
    if "input" not in kw:
        kw.setdefault("stdin", subprocess.DEVNULL)
    p = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True, timeout=timeout, **kw)
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))[:200]} -> {p.returncode}\n{p.stderr[-1500:]}")
    return p


def compose(*args, **kw):
    return run("docker", "compose", *args, **kw)


def container(service):
    return compose("ps", "-aq", service).stdout.split()[0]


def sql(query):
    out = compose("exec", "-T", "postgres", "sh", "-c",
                  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -F "|" -c "$0"', query).stdout
    return [line.split("|") for line in out.splitlines() if line]


def count(table):
    return int(sql(f"select count(*) from {table}")[0][0])


def http(path, method="GET", headers=None, data=None, base=API, timeout=60):
    """(status, body text, headers); never raises for HTTP errors."""
    req = urllib.request.Request(base + path, method=method, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)


TEST_USER = os.environ.get("NETGUARD_TEST_USER", "systest-api")
_session = {}


def ensure_user(username, password):
    """Create the account, or reset its password, inside the backend container."""
    compose("exec", "-T", "-e", f"NG_USER={username}", "-e", f"NG_PASSWORD={password}", "backend",
            "python", "manage.py", "shell", "-c",
            "import os\nfrom django.contrib.auth import get_user_model\n"
            "u, _ = get_user_model().objects.get_or_create(username=os.environ['NG_USER'])\n"
            "if not (u.is_active and u.check_password(os.environ['NG_PASSWORD'])):\n"
            "    u.set_password(os.environ['NG_PASSWORD']); u.is_active = True; u.save()")
    # an unchanged password keeps the existing sessions (a new hash would log out open dashboards)


def auth_headers():
    """Headers of a logged-in API session (session cookie + CSRF token); logs in once per process.
    Uses NETGUARD_TEST_PASSWORD for an existing account, otherwise creates TEST_USER with a random password."""
    if not _session:
        import http.cookiejar
        import secrets
        password = os.environ.get("NETGUARD_TEST_PASSWORD")
        if not password:
            password = secrets.token_urlsafe(24)
            ensure_user(TEST_USER, password)
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        token = json.load(opener.open(API + "/auth/csrf/", timeout=60))["csrfToken"]
        body = json.dumps({"username": TEST_USER, "password": password}).encode()
        opener.open(urllib.request.Request(API + "/auth/login/", data=body, headers={
            "Content-Type": "application/json", "X-CSRFToken": token}), timeout=60)
        cookies = {c.name: c.value for c in jar}
        _session.update({"Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
                         "X-CSRFToken": cookies.get("csrftoken", token)})
    return dict(_session)


def get_all(path):
    """Every record of a paginated list endpoint (pages of 5,000)."""
    sep = "&" if "?" in path else "?"
    out, offset = [], 0
    while True:
        page = get(f"{path}{sep}limit=5000&offset={offset}")
        out += page["results"]
        offset += len(page["results"])
        if not page["results"] or offset >= page["count"]:
            return out


def get(path):
    """Authenticated GET of an API path; raises unless 200."""
    for _ in range(10):  # the API throttles (NFR06): wait as told by Retry-After instead of failing the test
        status, body, h = http(path, headers=auth_headers())
        if status == 403 and _session:  # session invalidated (e.g. another test process reset the password): log in again
            _session.clear()
            continue
        if status != 429:
            break
        time.sleep(min(float(h.get("Retry-After") or 5), 60))
    if status != 200:
        raise RuntimeError(f"GET {path} -> {status}")
    return json.loads(body)


# ------------------------------------------------------------------------------- Kafka
def _client(group="systest-reader"):
    return Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": group, "enable.auto.commit": False,
                     "auto.offset.reset": "earliest"})


def partitions(topic):
    c = _client()
    n = len(c.list_topics(topic, timeout=20).topics[topic].partitions)
    c.close()
    return range(n)


def end_offsets(topic):
    c = _client()
    ends = {p: c.get_watermark_offsets(TopicPartition(topic, p), timeout=20)[1]
            for p in c.list_topics(topic, timeout=20).topics[topic].partitions}
    c.close()
    return ends


def lag(group, by_partition=False):
    topic = GROUPS[group]
    c = _client(group)  # reads committed offsets only, never subscribes, so it does not join the group
    tps = [TopicPartition(topic, p) for p in c.list_topics(topic, timeout=20).topics[topic].partitions]
    lags = {}
    for tp in c.committed(tps, timeout=20):
        low, high = c.get_watermark_offsets(tp, timeout=20)
        lags[tp.partition] = high - (tp.offset if tp.offset >= 0 else low)
    c.close()
    return lags if by_partition else sum(lags.values())


def read_range(topic, start, end):
    """All messages in [start, end) as dicts with value, headers, partition, offset, timestamp."""
    c, out, want = _client(), [], sum(end[p] - start.get(p, 0) for p in end)
    c.assign([TopicPartition(topic, p, start.get(p, 0)) for p in end if end[p] > start.get(p, 0)])
    deadline = time.time() + 120
    while len(out) < want and time.time() < deadline:
        for m in c.consume(1000, 1.0):
            if not m.error() and m.offset() < end[m.partition()]:
                out.append({"value": json.loads(m.value()), "partition": m.partition(), "offset": m.offset(),
                            "timestamp": m.timestamp()[1], "key": (m.key() or b"").decode(),
                            "headers": {k: v.decode() for k, v in m.headers() or []}})
    c.close()
    if len(out) < want:
        raise RuntimeError(f"read {len(out)} of {want} messages from {topic}")
    return out


def publish(events, dataset_id, flow_ids=None):
    """Publish FlowEvents the way the importer does (key src_ip; headers dataset id, one ingestion id per call and a
    flow id per record). flow_ids: the flow id of each event, to publish a redelivery (same id twice)."""
    import uuid
    p = Producer({"bootstrap.servers": BOOTSTRAP, "enable.idempotence": True, "linger.ms": 20})
    ingestion = f"ing-test-{uuid.uuid4().hex}"
    for n, e in enumerate(events):
        fid = flow_ids[n] if flow_ids else f"flow-{uuid.uuid4()}"
        p.produce(FLOWS, key=e["src_ip"].encode(), value=json.dumps(e).encode(),
                  headers=[("netguard-dataset-id", dataset_id.encode()), ("netguard-ingestion-id", ingestion.encode()),
                           ("netguard-flow-id", fid.encode()), ("netguard-sequence", str(n).encode())])
        p.poll(0)
    assert p.flush(30) == 0


def drain(*groups, timeout=600):
    """Wait until these consumer groups have caught up; False if they did not within the timeout."""
    deadline = time.time() + timeout
    while any(lag(g) for g in groups):
        if time.time() > deadline:
            return False
        time.sleep(0.5)
    return True


def fresh_analysis():
    """Restart the analysis service so that the next scenario starts without the state of earlier ones: the
    service keeps one state for all datasets (issue #9). SIGINT is its regular way to stop; after `docker
    compose restart` Kafka would keep the partitions assigned to the old process for another 45 s."""
    if not drain("netguard-analysis", timeout=300):
        raise RuntimeError(f"analysis did not catch up before the restart: lag {lag('netguard-analysis')}")
    running = lambda: compose("ps", "-q", "--status", "running", "analysis").stdout.strip()
    compose("kill", "-s", "SIGINT", "analysis", check=False)
    for _ in range(30):
        if not running():
            break
        time.sleep(0.5)
    compose("up", "-d", "--no-deps", "--no-recreate", "analysis")


def running_service_ip():
    p = compose("exec", "-T", "analysis", "python", "-c", "from Config import Config; print(Config.serviceIp)", check=False)
    return p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else None


def configure_analysis(service_ip, timeout=90, force=False):
    """Make the analysis run with Config.serviceIp = service_ip (environment NETGUARD_SERVICE_IP). The container is
    recreated only if it runs with another address (or force). Every import has its own dataset id and therefore its
    own detection state in the analysis (issue #9), so no restart is needed between scenarios. Verifies the address of
    the running process and the configuration the backend stored for it (F10, GET /api/config/).
    Returns (address, restarted, id of the stored configuration)."""
    os.environ["NETGUARD_SERVICE_IP"] = service_ip
    restarted = force or running_service_ip() != service_ip
    if restarted:
        if not drain("netguard-analysis", timeout=300):
            raise RuntimeError(f"analysis did not catch up before the restart: lag {lag('netguard-analysis')}")
        compose("up", "-d", "--no-deps", "--force-recreate", "analysis")
    deadline, active, stored = time.time() + timeout, None, None
    while time.time() < deadline:
        active = running_service_ip()
        cfg = get("/config/").get("current") or {}
        if active == service_ip and cfg.get("service_ip") == service_ip:
            stored = cfg["id"]
            break
        time.sleep(1)
    if active != service_ip:
        raise RuntimeError(f"analysis runs with serviceIp {active!r}, not {service_ip!r}: rebuild its image "
                           "(docker compose build analysis) so that it reads NETGUARD_SERVICE_IP")
    if stored is None:
        raise RuntimeError(f"the backend has not stored the analysis configuration with serviceIp {service_ip} (GET /api/config/)")
    return active, restarted, stored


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


def analysis_crashes(since):
    """Exceptions that ended the analysis process since a time; the restart policy starts it again."""
    log = compose("logs", "--no-color", "--no-log-prefix", "--since", since, "analysis", check=False).stdout
    return re.findall(r"^(\w+Error: .*)$", log, re.M) if "Traceback" in log else []


def settle(timeout=600, stable=3):
    """Wait until every consumer group has caught up and no new detections appear."""
    deadline, last, since = time.time() + timeout, None, time.time()
    while time.time() < deadline:
        now = (sum(lag(g) for g in GROUPS), sum(end_offsets(DETECTIONS).values()))
        if now[0] or now != last:
            last, since = now, time.time()
        elif time.time() - since >= stable:
            return
        time.sleep(0.5)
    raise RuntimeError(f"pipeline did not settle within {timeout}s: lag={[(g, lag(g)) for g in GROUPS]}")


# ---------------------------------------------------------------------------- importer
def import_file(path, dataset_id=None, kind=None, extra=()):
    """Run one real pcap-importer container; returns (exit code, report or None, output text)."""
    path = Path(path).resolve()
    kind = kind or ("pcap" if path.suffix in (".pcap", ".pcapng", ".cap") else "flows")
    args = ["--dataset-id", dataset_id] if dataset_id else []
    p = compose("--profile", "importer", "run", "--rm", "--no-deps", "-T", "-v", f"{path.parent}:/data/systest:ro",
                "pcap-importer", kind, f"/data/systest/{path.name}", "--json", *args, *extra, check=False, timeout=3600)
    try:
        report = json.loads(p.stdout)[0]
    except (ValueError, IndexError):
        report = None
    return p.returncode, report, p.stdout + p.stderr


class Delta:
    """Everything one experiment added to the topics and tables."""

    def __init__(self):
        self.flow0, self.det0 = end_offsets(FLOWS), end_offsets(DETECTIONS)
        self.db_flow0, self.db_det0 = count("core_networkflow"), count("core_detection")
        self.max_id = int(sql("select coalesce(max(id),0) from core_detection")[0][0])

    def collect(self):
        settle()
        self.flows = read_range(FLOWS, self.flow0, end_offsets(FLOWS))
        self.detections = detection_values(read_range(DETECTIONS, self.det0, end_offsets(DETECTIONS)))
        self.db_flows = count("core_networkflow") - self.db_flow0
        self.db_dets = count("core_detection") - self.db_det0
        return self


def config_list(name):
    """A list constant of modules/analysis/Scripts/Config.py, e.g. PortConnectedTresh -> [20, 40, 80]. Test data that
    must cross or stay below a rule threshold is sized from it, so it follows threshold changes."""
    text = (ROOT / "modules/analysis/Scripts/Config.py").read_text()
    return [int(x) for x in re.search(rf"{name}\s*=\s*\[([^\]]*)\]", text).group(1).split(",")]


PORT_T = config_list("PortConnectedTresh")  # port scan: more than PORT_T[i] distinct ports in 1 / 10 / 60 s
SCAN = PORT_T[0] + 2                        # ports of a probe that the 1 s port-scan rule must detect


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def detection_values(messages):
    """Detection payloads plus the provenance the analysis sends in headers (the DetectionEvent v1 payload allows no
    extra fields): '_trigger_start' (event time of the flow that raised it), '_trigger_flow_id', '_dataset_id',
    '_ingestion_id', '_detection_id' and '_trigger_late' ("1": the trigger had ended before the window began)."""
    h = lambda m, k: m["headers"].get(f"netguard-{k}")
    return [dict(m["value"], _trigger_start=h(m, "trigger-flow-start"), _trigger_flow_id=h(m, "trigger-flow-id"),
                 _dataset_id=h(m, "dataset-id"), _ingestion_id=h(m, "ingestion-id"), _detection_id=h(m, "detection-id"),
                 _trigger_late=h(m, "trigger-late"))
            for m in messages]


def trigger_time(d):
    """Event time of the flow that raised a detection (header netguard-trigger-flow-start). Without the header: the
    start of the detection's window, which contains that flow."""
    if d.get("_trigger_start"):
        return parse_time(d["_trigger_start"])
    return parse_time(d["window_start"])


# --------------------------------------------------------------------- result recorder
CASES = []


def case(tc, reqs, title, expected):
    def wrap(fn):
        CASES.append((tc, reqs, title, expected, fn))
        return fn
    return wrap


class Recorder:
    def __init__(self, evidence):
        self.checks, self.notes, self.evidence = [], [], evidence

    def check(self, ok, text):
        """An acceptance condition; any failing one makes the test case FAIL."""
        self.checks.append({"ok": bool(ok), "text": text})
        print(f"  {'ok  ' if ok else 'FAIL'} {text}", flush=True)
        return bool(ok)

    def note(self, text):
        """An observation without influence on the status."""
        self.notes.append(text)
        print(f"  note {text}", flush=True)

    def save(self, name, data):
        self.evidence.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data, indent=1, default=str)
        (self.evidence / name).write_text(text.rstrip("\n") + "\n")


def main(suite, evidence, only=()):
    """Run all registered cases and write <evidence>/<suite>.json. Exit 1 if any case did not pass."""
    evidence = Path(evidence)
    commit = run("git", "rev-parse", "HEAD").stdout.strip()
    results = []
    target = evidence / f"{suite}.json"
    if only and target.exists():
        results = [r for r in json.loads(target.read_text()) if r["id"] not in only]
    for tc, reqs, title, expected, fn in CASES:
        if only and tc not in only:
            continue
        print(f"\n== {tc} {title}", flush=True)
        rec, t0, error = Recorder(evidence), time.time(), None
        since = datetime.now(timezone.utc).isoformat()
        try:
            fresh_analysis()
            fn(rec)
            status = "PASS" if rec.checks and all(c["ok"] for c in rec.checks) else "FAIL"
        except Exception:  # the harness could not finish the test: not a verdict about the system
            error, status = re.sub(r"/(home|tmp)/\S+/", "", traceback.format_exc()[-1500:]), "BLOCKED"
            print(error)
        crashes = analysis_crashes(since)
        if crashes:
            rec.note(f"the analysis service crashed and restarted {len(crashes)} times during this test: {sorted(set(crashes))[:3]}")
        print(f"-> {tc} {status}", flush=True)
        results.append({"id": tc, "requirements": reqs, "title": title, "expected": expected, "status": status,
                        "checks": rec.checks, "notes": rec.notes, "error": error, "analysis_crashes": len(crashes), "commit": commit,
                        "started": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"),
                        "duration_s": round(time.time() - t0, 1)})
        evidence.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(sorted(results, key=lambda r: r["id"]), indent=1) + "\n")
    bad = [r["id"] for r in results if r["status"] != "PASS"]
    print(f"\n{len(results) - len(bad)} passed, {len(bad)} not passed: {' '.join(bad)}")
    sys.exit(1 if bad else 0)
