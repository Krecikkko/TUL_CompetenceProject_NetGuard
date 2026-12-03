# Resilience report

**One crashed instance does not stop the platform (TC-024 passes).** This needed one infrastructure change: the analysis service
now restarts after a crash. Duplicate and late messages change the alerts (TC-025 fails), and one broken message can stop flow
storage. NFR04 therefore counts as not met.

## Crash of one instance (TC-024)

Load: 1,000 flows/s for 70 s with 8 port scans per second as probes. The process was killed after 20 s, as an out-of-memory
kill would do.

| Killed | Before the change | With the restart policy | With two analysis instances |
|---|---|---|---|
| Analysis | Stayed down, 395 of 552 scans not detected | Back automatically, all 552 detected, up to 47 s late | All 552 detected, up to 45 s late |
| Flow consumer | Restarted, all flows stored | Restarted, all 69,994 flows stored | All 69,998 flows stored |
| Importer, while reading | Nothing published; a second importer finished normally | Same | Same |
| Importer, while publishing | 10,320 of 148,302 flows published; a second importer finished normally | Same (11,035) | Same (10,255) |

The API answered during every test. No flow was lost and no scan was detected twice. The delay of about 45 s is the time until
Kafka gives the partitions of a crashed instance to another one. A second instance does not shorten it for those partitions.

A killed import does not continue where it stopped. Running it again stores the flows published before the kill twice
([#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32)).

## Duplicate, late and repeated messages (TC-025)

| Case | Result |
|---|---|
| 4 failed logins, each delivered twice | **Wrong:** 2 brute-force alerts instead of none, 8 rows instead of 4 |
| Half of a port scan arrives 30 s late | **Wrong:** no alert; in order there is one |
| Same data under a new dataset id | Identical alerts (220) |
| Same data under the same dataset id | **Wrong:** 69 alerts instead of 220 ([#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12)) |

The team never agreed on how such messages should be handled. The test uses the plan's only rule: repeated messages must not
silently change the alerts.

## Broken messages

| Message | Result |
|---|---|
| JSON that breaks the schema | Logged and skipped (TC-031) |
| Flow with an extreme duration (EXP-01) | The analysis crashes and restarts, then works again. Its state is lost ([#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33)). |
| Not JSON (EXP-02) | **The flow consumer restarts again and again** and stores nothing more from that partition ([#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31)) |
| Database stopped for 8 s (TC-031) | Logged, all flows stored afterwards |

EXP-01 and EXP-02 are extra experiments and not part of the test plan.
