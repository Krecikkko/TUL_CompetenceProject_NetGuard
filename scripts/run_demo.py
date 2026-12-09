#!/usr/bin/env python3
"""NetGuard live demonstration: real captures through the real pipeline, results on the dashboard.

  scripts/run_demo.py                  interactive menu
  scripts/run_demo.py synscan          one scenario (names: scripts/system-test/scenario.py --list, or the menu number)
  scripts/run_demo.py --check          is the demo stack running, are all captures present? (no import)
  scripts/run_demo.py --main-stack ... use the normal stack (docker compose up) instead of the demo stack

Default target: the isolated Compose project netguard-systest-demo (dashboard http://127.0.0.1:23100), started on
request, so the normal stack and its data are never touched. --main-stack uses the normal project "netguard"
(dashboard http://127.0.0.1:3000): its analysis is restarted with each scenario's serviceIp and restored to the
default on exit; nothing is deleted. It needs an existing account in NETGUARD_TEST_USER / NETGUARD_TEST_PASSWORD.

Scenarios, captures and checks are the ones of the automated tests (scripts/system-test/scenarios.json, scenario.py).
"""
import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PY = ROOT / ".venv/bin/python"
try:
    import confluent_kafka  # noqa: F401
except ImportError:
    if VENV_PY.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        os.execv(str(VENV_PY), [str(VENV_PY), *sys.argv])
    sys.exit("missing Python packages: run scripts/test-modules.sh importer once (creates .venv), or "
             "pip install -r scripts/system-test/requirements.txt")

args = argparse.ArgumentParser(description="NetGuard live demonstration")
args.add_argument("scenario", nargs="?", help="run one scenario and exit")
args.add_argument("--main-stack", action="store_true", help="use the normal stack instead of the isolated demo stack")
args.add_argument("--timeout", type=int, default=900)
args.add_argument("--check", action="store_true", help="check the stack and the captures, then exit")
args = args.parse_args()

if args.main_stack:
    env_file = {k: v for k, v in (l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))} \
        if (ROOT / ".env").exists() else {}
    os.environ.update(COMPOSE_PROJECT_NAME="netguard", NETGUARD_ALLOW_MAIN_STACK="1", API_URL="http://127.0.0.1:3000/api",
                      FRONTEND_URL="http://127.0.0.1:3000",
                      KAFKA_BOOTSTRAP_SERVERS=f"127.0.0.1:{env_file.get('KAFKA_HOST_PORT', '9094').strip()}")
    os.environ.pop("COMPOSE_FILE", None)  # compose.yaml + compose.override.yaml, as for `docker compose up`
    if not os.environ.get("NETGUARD_TEST_PASSWORD"):
        sys.exit("--main-stack needs an existing dashboard account: set NETGUARD_TEST_USER and NETGUARD_TEST_PASSWORD")
else:
    os.environ.update(COMPOSE_PROJECT_NAME="netguard-systest-demo", FRONTEND_HOST_PORT="23100", BACKEND_HOST_PORT="28100",
                      KAFKA_HOST_PORT="29194", KAFKA_HOST_PORT_OVERRIDE="29194", API_URL="http://127.0.0.1:23100/api", FRONTEND_URL="http://127.0.0.1:23100",
                      KAFKA_BOOTSTRAP_SERVERS="127.0.0.1:29194",
                      COMPOSE_FILE=f"{ROOT}/compose.yaml:{ROOT}/scripts/system-test/compose.isolated.yaml")
sys.path.insert(0, str(ROOT / "scripts/system-test"))
import lib  # noqa: E402
from scenario import CATALOGUE, run_scenario  # noqa: E402

SCENARIOS = sorted(((v["menu"], k) for k, v in CATALOGUE["scenarios"].items() if "menu" in v))
DASHBOARD = os.environ["FRONTEND_URL"]


def stack_running():
    up = set(lib.compose("ps", "--status", "running", "--format", "{{.Service}}", check=False).stdout.split())
    return {"kafka", "postgres", "backend", "analysis", "frontend", "backend-flow-consumer", "backend-detection-consumer"} <= up


def demo_stack(action):
    """stack.sh on the demo project only: up (build and start) or fresh (delete the demo data and start empty)."""
    subprocess.run([str(ROOT / "scripts/system-test/stack.sh"), action], cwd=ROOT, check=True, stdin=subprocess.DEVNULL)


def demo_login():
    password = os.environ.get("NETGUARD_DEMO_PASSWORD") or secrets.token_urlsafe(9)
    lib.ensure_user("demo", password)
    print(f"Dashboard {DASHBOARD}   login: demo / {password}")


def show(r):
    print(f"\n--- {r['title']}: {r['status']}")
    kf = r.get("known_failure")
    if r["status"] == "FAIL" and kf:
        print(f"    KNOWN FAILING ({kf['cause']}): {kf['detail']}")
    if r.get("error"):
        print(f"    {r['error']}")
    failed = [c["text"] for c in r.get("checks", []) if not c["ok"]]
    for text in failed[:5]:
        print(f"    FAILED CHECK: {text}")
    exp = r.get("expected")
    if exp:
        print(f"    expected {exp['type']} by {'/'.join(exp['methods'])}; found {r.get('method_comparison')}")
    for d in (r.get("detections") or [])[:8]:
        print(f"    {d['count']:5} x {d['type']:28} {d['method']:11} {d['src_ip']} -> {d['dst_ip']}")
    if len(r.get("detections") or []) > 8:
        print(f"    ... {r['detections_total']} detections in total (this import only)")
    t = r.get("traceability") or {}
    if t.get("detection_id"):
        print(f"    Open the detection: {DASHBOARD}/detections/{t['detection_id']}   (time window #{t.get('window_id')}, "
              f"{t.get('window_flows')} input flows, dataset {t.get('dataset_id')})")
    print(f"    Dashboard: {DASHBOARD}/detections  (newest first; dataset of this run: {r.get('dataset')})")


def run(name):
    sc = CATALOGUE["scenarios"][name]
    print(f"\n=== {sc['title']}")
    if sc.get("notes"):
        print(f"    {sc['notes']}")
    r = run_scenario(name, args.timeout)
    show(r)
    return r


def restore_main():
    if args.main_stack:
        os.environ.pop("NETGUARD_SERVICE_IP", None)
        lib.compose("up", "-d", "--no-deps", "--force-recreate", "analysis", check=False)
        print("analysis of the normal stack restored to its default configuration")


def menu():
    while True:
        print("\nNETGUARD – LIVE DEMONSTRATION" + ("  [normal stack]" if args.main_stack else "  [demo stack]"))
        for n, k in SCENARIOS:
            sc = CATALOGUE["scenarios"][k]
            print(f"  {n}. {sc['title']}" + ("  (known failing)" if sc.get("known_failure") else "")
                  + ("  [synthetic]" if sc.get("synthetic") else ""))
        print("  a. Run all scenarios")
        print("  r. Reset dedicated demo data" + ("  (not available on the normal stack)" if args.main_stack else ""))
        print("  0. Exit")
        choice = input("> ").strip()
        names = dict((str(n), k) for n, k in SCENARIOS)
        if choice == "0":
            return
        if choice in names:
            run(names[choice])
        elif choice == "a":
            results = [run(k) for _, k in SCENARIOS]
            print("\nSummary:")
            for r in results:
                print(f"  {r['title']:55} {r['status']}{'  (known failing)' if r['status'] == 'FAIL' and r.get('known_failure') else ''}")
        elif choice == "r" and not args.main_stack:
            if input("Delete all data of the demo stack netguard-systest-demo? [y/N] ").strip().lower() == "y":
                demo_stack("fresh")
                demo_login()
        else:
            print("unknown choice")


def check():
    """Pre-flight: services running, API healthy, every capture of the menu present with the catalogued size."""
    from scenario import capture_path, preflight
    ok = True
    try:
        preflight()
        print("stack: all services running, API healthy")
    except Exception as e:  # noqa: BLE001
        print(f"stack: NOT READY: {e}")
        ok = False
    for _, k in SCENARIOS:
        cap = CATALOGUE["scenarios"][k]["capture"]
        try:
            capture_path(cap)
            print(f"capture {cap:20} ok")
        except FileNotFoundError as e:
            print(f"capture {cap:20} MISSING: {e}")
            ok = False
    return 0 if ok else 1


def main():
    by_number = {str(n): k for n, k in SCENARIOS}
    if args.scenario in by_number:
        args.scenario = by_number[args.scenario]
    if args.scenario and args.scenario not in CATALOGUE["scenarios"]:
        sys.exit(f"unknown scenario {args.scenario}; choose from {list(CATALOGUE['scenarios'])}")
    if args.check:
        return check()
    if not stack_running():
        if args.main_stack:
            sys.exit("the normal stack is not running: docker compose up -d --build --wait")
        if args.scenario or input("The demo stack is not running. Build and start it now (a few minutes)? [y/N] ").strip().lower() != "y":
            sys.exit("start the demo stack first: scripts/run_demo.py (answer y), or see docs/testing/DEMO.md")
        demo_stack("build")  # all images, including the importer behind its Compose profile
        demo_stack("up")
    if not args.main_stack:
        demo_login()
    else:
        print(f"Dashboard {DASHBOARD} (log in with your account)")
    try:
        if args.scenario:
            return 0 if run(args.scenario)["status"] == "PASS" else 1
        menu()
    except KeyboardInterrupt:
        print()
    finally:
        restore_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
