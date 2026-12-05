# Known limitations

Checked on 4 December 2026, after the rollback of PR #14 and #15. Each issue has the steps to reproduce it. The areas are
responsible for the fixes; none of them was repaired in this campaign, because application code was out of its scope.

## Missing functions

| Limitation | Requirement | Issue |
|---|---|---|
| The traffic simulator does not exist. The team removed it from its scope, but the specification demands it. | F14 | [#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18) |
| Unique hosts and the new-connection rate are not calculated | F03 | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |
| The detection configuration is not stored | F10 | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |
| A detection cannot be traced back to its import | F15 | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24) |
| The API has no login, roles or rate limit | NFR06 | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20) |

## Wrong results

| Limitation | Issue |
|---|---|
| **All imports share one analysis state**, so they change each other's alerts. Restart the analysis before each independent import. | [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9) |
| **Alerts depend on the order in which flows arrive**, and that order is not fixed | [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11) |
| Importing the same data again without a restart changes the alerts | [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) |
| Several analysis instances give wrong alerts. Run only one. | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| Normal traffic raises alerts in every time block, mostly brute force | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) |
| The analysis only works correctly for a service at 127.1.1.1 | [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) |
| SYN floods are missed, distributed floods are missed by the rules | [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28) |
| Some detections are stored without the flow that caused them | [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |
| The time window shown for a detection can be wrong | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17) |
| Duplicate and late messages change alerts and stored data | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32) |
| Severity HIGH is never used | [#29](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/29) |

## Stability and speed

| Limitation | Issue |
|---|---|
| One message that is not JSON stops flow storage until someone removes it | [#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31) |
| Some valid flows with only the ACK flag crash the analysis, which loses its state | [#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10) |
| A flow with an extreme duration or an invalid time crashes the analysis, which loses its state | [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33) |
| Detections are stored at about 20 per second, so they pile up under load | [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34) |
| The analysis handles about 2,200 flows/s, and one Kafka partition receives more than half of the traffic | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| ~~The importer reaches 1,808 flows/s instead of 5,000~~ Resolved on candidate branch (see #36 and [IMPORTER_OPTIMIZATION_REPORT.md](IMPORTER_OPTIMIZATION_REPORT.md)); not yet merged to main | [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) |
| The API fails when the flow table is large | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |
| The analysis unit tests fail | [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30) |

## Limits of the tests

- All labelled traffic is synthetic. The detection quality on real traffic is unknown.
- Performance was measured on one laptop, with the load generator on the same machine. On battery the results were up to half as high.
- Kafka and PostgreSQL run as single instances. Their failure was tested only as a short database outage.
- The team still has to set the pass limits for detection quality and the rules for late and duplicate messages.
