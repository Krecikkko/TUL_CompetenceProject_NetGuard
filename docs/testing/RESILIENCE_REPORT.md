# Resilience report

> **Update 9 December 2026 ([PHASE3_REPORT.md](PHASE3_REPORT.md)):** malformed messages no longer stop the consumers (TC-031, TC-037 pass); redelivered flows and detections are deduplicated by id; re-imports reset the dataset's analysis state. TC-025 still fails on delayed events (no allowed lateness); NFR04 partial.

> **Update 8 December 2026 ([PHASE2_REPORT.md](PHASE2_REPORT.md)):** Representative failure (analysis SIGKILL during a Slowloris import): restarted after about 2 s, all flows analysed and stored, DOS_LIKE still detected; in-memory state lost and some alerts duplicated. Malformed Kafka messages put consumers into crash loops that stop processing (TC-031, TC-037). NFR04 not met.

Tested on 4 December 2026, after the rollback of PR #14 and #15.

**One crashed instance does not stop the platform (TC-024 passes).** Duplicate, late and repeated messages change the alerts (TC-025 fails), and
one broken message can stop flow storage. NFR04 therefore counts as not met.

## Crash of one instance (TC-024)

Load: 1,000 flows/s for 70 s with 8 port scans per second as probes. The process was killed after 20 s, as an out-of-memory
kill would do.

| Killed | Result |
|---|---|
| Analysis | Back automatically. All 552 scans detected, up to 47 s late. All 69,996 flows stored. |
| Flow consumer | Back automatically. All 552 scans detected without delay. 69,996 flows sent, 70,015 stored: **19 stored twice**. |
| Importer, right after its start | Nothing published; a second importer finished normally |
| Importer, while publishing | 10,583 of 148,302 flows published; a second importer finished normally |

The API answered during every test. No flow was lost, and no scan was detected twice. The delay of 47 s is the time until Kafka
gives the partitions of the crashed instance to its successor.

**The service recovers, its state does not.** After a crash, the time windows and statistics of the analysis are empty. An attack
that is spread over the crash can be missed. The probes of this test are too short to show that.

A killed import does not continue where it stopped. Running it again stores the flows published before the kill twice ([#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32)).

Without the restart policy of `compose.yaml`, the analysis stayed down after a crash. That was measured before the rollback
([evidence](../evidence/final-2026-12-03/before-restart-policy/)).

## Duplicate, late and repeated messages (TC-025)

| Case | Result | Before the rollback |
|---|---|---|
| 4 failed logins, each delivered twice | **Wrong:** 2 brute-force alerts instead of none, 8 rows instead of 4 | Same |
| Half of a port scan arrives 30 s late | **Wrong:** no alert; in order there is one | Same |
| Same data again, new dataset id | **Wrong:** 62 alerts instead of 171 ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9)) | Identical alerts |
| Same data again, same dataset id | **Wrong:** 69 alerts instead of 171 ([#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12)) | 69 instead of 220 |
| Same data after a restart of the analysis | 167 alerts instead of 171, because the order of the flows is not fixed ([#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11)) | Not tested |

The team never agreed on how such messages should be handled. The test uses the plan's only rule: repeated messages must not
silently change the alerts.

## Broken messages

| Message | Result |
|---|---|
| JSON with an invalid time (TC-031) | The flow consumer logs and skips it. The **analysis crashes** and restarts ([#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33)). |
| Flow with an extreme duration (EXP-01) | The analysis crashes and restarts, then works again ([#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33)) |
| Not JSON (EXP-02) | **The flow consumer restarts again and again** and stores nothing more from that partition ([#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31)) |
| Database stopped for 8 s (TC-031) | Logged, all flows stored afterwards |
| Valid flows with only the ACK flag | Can crash the analysis ([#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10)). Reproduced in the module test; it did not happen in the live tests. |

EXP-01 and EXP-02 are extra experiments and not part of the test plan.
