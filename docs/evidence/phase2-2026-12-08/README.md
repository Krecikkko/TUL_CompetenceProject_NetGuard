# Phase 2 evidence, 8 December 2026

Base commit `46dbbec` plus the uncommitted Phase 2 changes; isolated stack `netguard-systest`. Report:
[docs/testing/PHASE2_REPORT.md](../../testing/PHASE2_REPORT.md).

| File | Produced by |
|---|---|
| `scenarios.json`, `scenario-<name>.json` | `scripts/system-test/scenario.py <name>` (detections, checks, observations, importer reports) |
| `performance-diagnostic*.json`, `performance-formal.json` | `scripts/system-test/perf_pcap.py` (per-second samples of every stage) |
| `security.json`, `tc037-invalid-kafka-messages.json` | `security.py` (TC-027–TC-032, TC-037; TC-031/-032/-037 re-run after the TC-031 recovery fix) |
| `functional.json` | `functional.py` TC-004 TC-005 TC-006 TC-007 TC-008 TC-009 TC-010 TC-013 TC-014 TC-035 |
| `quality.json`, `quality-results.json` | `quality.py` (TC-011, TC-012, TC-034) |
| `module-suites.txt` | `scripts/test-modules.sh` |

The scenario `multi-importer` was run three times: twice BLOCKED by a harness error (split parts written to a folder the
importer container could not read, fixed in scenario.py), then PASS. All other results are from single runs.
