# Requirements traceability

Verdict rule: a requirement is **VERIFIED** only if every test mapped to it in the Test Plan passed, **NOT MET** if one failed,
and **NOT VERIFIED** if a test could not be completed.

| Requirement | Part of the system | Tests | Verdict | Issues |
|---|---|---|---|---|
| F01 Data ingestion | pcap-importer | TC-001, TC-002 | **VERIFIED** |  |
| F02 Flow extraction | pcap-importer | TC-003 | **VERIFIED** |  |
| F03 Feature extraction | analysis, backend | TC-004 | **NOT MET** | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |
| F04 Stream processing | Kafka, analysis | TC-005 | **VERIFIED** |  |
| F05 Time windows | analysis | TC-006 | **VERIFIED** |  |
| F06 Rule-based detection | analysis | TC-007, TC-008, TC-009, TC-010, TC-034, TC-035 | **NOT MET** | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) |
| F07 Second detection method | analysis | TC-011, TC-012, TC-034 | **VERIFIED** |  |
| F08 Classification | analysis, backend | TC-013, TC-036 | **VERIFIED** |  |
| F09 Explainability | analysis | TC-014, TC-035 | **VERIFIED** |  |
| F10 Database | backend | TC-015, TC-036 | **NOT MET** | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |
| F11 REST API | backend | TC-016 | **VERIFIED** |  |
| F12 Dashboard | frontend | TC-017 | **VERIFIED** |  |
| F13 Filtering | backend, frontend | TC-018 | **VERIFIED** |  |
| F14 Simulator | – | TC-007, TC-008, TC-009, TC-010, TC-019 | **NOT MET** | [#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18) |
| F15 Traceability | all modules | TC-020 | **NOT MET** | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |
| NFR01 5,000 flows/s for 5 minutes | all modules | TC-021 | **NOT MET** | [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) |
| NFR02 p95 latency at most 3 s | importer, analysis | TC-022 | **NOT MET** | [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) |
| NFR03 Scalability | importer, analysis | TC-023 | **VERIFIED** |  |
| NFR04 Resilience | Compose, all modules | TC-024, TC-025 | **NOT MET** | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32), [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) |
| NFR05 Reproducible deployment | Compose, README | TC-026 | **NOT VERIFIED** |  |
| NFR06 API security | backend | TC-027, TC-028, TC-029 | **NOT MET** | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20), [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |
| NFR07 Testability | all modules | TC-030 | **NOT MET** | [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30) |
| NFR08 Observability | all modules | TC-020, TC-031 | **NOT MET** | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |
| NFR09 No production dependency | Compose, fixtures | TC-032 | **VERIFIED** |  |
| NFR10 Documentation | docs | TC-033 | **VERIFIED** |  |

Issues are listed for tests that did not pass. Details of each test: [TEST_CASE_RESULTS.md](TEST_CASE_RESULTS.md).
