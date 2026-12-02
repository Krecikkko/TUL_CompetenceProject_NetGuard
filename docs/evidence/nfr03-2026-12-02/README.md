# NFR03 final-run evidence (2026-12-02, isolated project `netguard-nfr03`)

Produced by `scripts/nfr03-parallel-importers.sh` (exit code 0, `RESULT: PASSED`); see
[docs/NFR03.md](../../NFR03.md). Host paths are replaced by `.` / `<scratch>`.

| File | Content |
|---|---|
| `console.txt`, `summary.txt`, `script-exit.txt` | full script output, PASS/FAIL lines, exit code |
| `commands.txt` | exact importer commands |
| `timeline.tsv` | container state, CPU and `flows.normalized` total sampled during the run |
| `nfr03-importer-{a,b}.report.json`, `.log.txt`, `.exit` | importer JSON reports, JSON logs, exit codes |
| `kafka_flows_summary.txt`, `ranges.json` | per-dataset Kafka counts, schema validation, interleaving, time ranges |
| `backend-flow-consumer.log.txt`, `backend-detection-consumer.extract.log.txt` | consumer logs since t0 (detection log as filtered extract) |
| `frontend_flows.txt`, `frontend_detections.txt` | text of the pages rendered by headless Chrome |
| `main-stack-before.txt`, `main-stack-after.txt` | normal `netguard` stack counts/offsets, unchanged by the run |
| `analysis_replay.txt` | ANALYSIS-001 replay (isolated / sequential / interleaved / live) |
| `analysis_keyerror.txt` | ANALYSIS-002 reproduction (consumption vs time-sorted order) |

Not committed (large, regenerable): `kafka_flows.tsv`, `kafka_detections.jsonl`, API JSON dumps, full detection-consumer log.
