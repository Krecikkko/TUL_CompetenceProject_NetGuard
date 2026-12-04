# Test data

The test data is synthetic and written by [fixtures.py](../../scripts/system-test/fixtures.py). The same seed always gives
the same file. The complete manifest, with full checksums, labels and the time of each anomaly, is
[manifest.json](../evidence/final-2026-12-03/manifest.json).

```bash
python3 scripts/system-test/fixtures.py <folder>      # writes all files and manifest.json
```

| Dataset | File | Records | Label | Seed | SHA-256 |
|---|---|---|---|---|---|
| DS-01 | `normal.jsonl` | 3428 | NORMAL | 101 | `7eb3ea9e5c51c507…` |
| DS-02 | `port-scan.jsonl` | 4644 | PORT_SCAN | 200 | `d24e81e92129f190…` |
| DS-03 | `dos-http-flood.jsonl` | 15491 | DOS_LIKE | 201 | `fd4afe1f2992d1b0…` |
| DS-03 | `dos-held-open.jsonl` | 4606 | DOS_LIKE | 202 | `3f875fffeb120bd4…` |
| DS-03 | `dos-syn-flood.jsonl` | 9469 | DOS_LIKE | 203 | `b7790421def59777…` |
| DS-03 | `dos-distributed.jsonl` | 15940 | DOS_LIKE | 204 | `7f2607c5b656d4b4…` |
| DS-04 | `brute-force.jsonl` | 3997 | BRUTE_FORCE_LIKE | 205 | `5af0259bcfe2dfd6…` |
| DS-05 | `abnormal-surge.jsonl` | 14267 | ABNORMAL_CONNECTION_PATTERN | 206 | `401c20f1a725e6b8…` |
| DS-05 | `abnormal-transfer.jsonl` | 3510 | ABNORMAL_CONNECTION_PATTERN | 207 | `5b7f6ef19a892314…` |
| DS-05 | `abnormal-fan-out.jsonl` | 4728 | ABNORMAL_CONNECTION_PATTERN | 208 | `91772357d690a9c8…` |
| DS-QE | `quality-calibration.jsonl` | 148302 | MIXED | 4101 | `d0d49e5de9b0370c…` |
| DS-QE | `quality-evaluation.jsonl` | 149736 | MIXED | 9203 | `0379ee67f1950d18…` |
| DS-06 | `ds06-mixed-valid-invalid.jsonl` | – | 10 valid + 8 invalid records | – | `f1a673c243dd9da2…` |
| DS-06 | `ds06-missing-tcp-flags.jsonl` | – | optional field absent | – | `42439a3dcbc15076…` |
| DS-06 | `ds06-empty.jsonl` | – | empty input | – | `e3b0c44298fc1c14…` |
| DS-06 | `ds06-corrupt.pcap` | – | not a capture | – | `ab4989427c5f6f74…` |
| DS-06 | `ds06-unsupported.xlsx` | – | unsupported format | – | `7890943cdac899a1…` |
| DS-06 | `ds06-bad-header.csv` | – | required columns missing | – | `8fbda5ba89829871…` |
| DS-06 | `ds06-valid.csv` | – | 20 valid records | – | `bd7bd88da6e98a75…` |
| DS-06 | `ds06-truncated.pcap` | – | last packet cut | – | `679f4213bad2234d…` |
| DS-06 | `known-packets.pcap` | – | 7 packets, 4 known flows | – | `24585dd53daaa192…` |

Each scenario file also exists as `<name>-other-service.jsonl`. It is the same traffic with the monitored service at 10.20.0.5
instead of 127.1.1.1, the only address the analysis knows ([#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).

**Detection quality data.** `quality-calibration` was for checking the measurement only. `quality-evaluation` is the held-out
set: 40 blocks of 120 s, of which 24 are normal and 16 contain one anomaly each (4 per type). No detector setting was changed
for either set.

**Load (DS-07).** The paced generator in `performance.py` creates it while the test runs: 5,100 flows/s from 5,000 clients on
6 datasets, plus latency probes. `importer_capacity.py` writes 1.5 million flows to one file. Neither is stored in Git.

**TC-023** uses two halves of the public `bigFlows` capture. [NFR03.md](../NFR03.md) describes where it comes from and how it was split.

Generated labels stay outside the detector input: the importer keeps them in its own report.
