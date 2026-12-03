# Known limitations

Found in the final system test. Each issue has the steps to reproduce it. The areas are responsible for the fixes; none of
them was repaired in this campaign, because application code was out of its scope.

## Missing functions

| Limitation | Requirement | Issue |
|---|---|---|
| The traffic simulator does not exist | F14 | [#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18) |
| Unique hosts and the new-connection rate are not calculated | F03 | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |
| The detection configuration is not stored | F10 | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |
| A detection cannot be traced back to its import | F15 | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24) |
| The API has no login, roles or rate limit | NFR06 | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20) |

## Wrong results

| Limitation | Issue |
|---|---|
| Normal traffic raises alerts in every time block, mostly brute force | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) |
| The analysis only works correctly for a service at 127.1.1.1 | [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) |
| SYN floods are missed, distributed floods are missed by the rules | [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28) |
| Many detections are stored without their flows | [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |
| The time window shown for a detection can be wrong | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17) |
| Duplicate and late messages change alerts and stored data | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32) |
| Importing the same dataset id again within 15 minutes changes the alerts | [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) |
| Severity HIGH is never used | [#29](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/29) |

## Stability and speed

| Limitation | Issue |
|---|---|
| One message that is not JSON stops flow storage until someone removes it | [#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31) |
| A flow with an extreme duration restarts the analysis, which loses its state | [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33) |
| Detections are stored at 13 per second, so they pile up under load | [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34) |
| One large import cannot use more than one analysis instance | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| The importer sends nothing before it has read the whole file | [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) |
| The API fails when the flow table is large | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |
| The analysis unit tests fail | [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30) |

## Limits of the tests

- All labelled traffic is synthetic. The detection quality on real traffic is unknown.
- Performance was measured on one laptop, with the load generator on the same machine.
- Kafka and PostgreSQL run as single instances. Their failure was tested only as a short database outage.
- The team still has to set the pass limits for detection quality and the rules for late and duplicate messages.
