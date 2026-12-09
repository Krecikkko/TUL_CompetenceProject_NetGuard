# Test data

## PCAP captures (scenarios and demonstration)

The PCAP scenarios ([scenario.py](../../scripts/system-test/scenario.py)) and the demonstration
([run_demo.py](../../scripts/run_demo.py)) use the captures below. They are **not in Git** (`data/pcap-input/*` and
`data/nfr03/` are ignored, and the repository has no Git LFS). The machine-readable manifest, with the scenario of each
capture, is [scenarios.json](../../scripts/system-test/scenarios.json); the runner checks the size before each run and
the SHA-256 with `--verify-checksums`, and names the missing file and its expected location if a capture is absent.

**Getting the files:** copy them from the team's shared storage into exactly these paths, unchanged.
*Outstanding:* the team has not yet named the shared location; until then, ask the person who supplied them.

```
data/
├── pcap-input/
│   ├── dns.cap
│   ├── mutated_packets_mutated_packets_DoS_slowloris_16_06_2024.pcap
│   ├── Sunday_2022-04-10_2335_BRUTEFORCE_HTTPS_150s.pcap
│   ├── synscan.pcapng
│   └── synthetic/                          generated, not copied (see below)
│       ├── abnormal-surge.pcap
│       ├── normal-baseline.pcap
│       └── brute-force-lab.pcap
└── nfr03/
    ├── smallFlows.pcap
    └── bigFlows.pcap
```

| File | Path | Size (bytes) | SHA-256 | Synthetic | Scenario | serviceIp | Expected detection (method) |
|---|---|---:|---|---|---|---|---|
| dns.cap | `data/pcap-input/dns.cap` | 4,338 | `041eeb6f98bb398f1ee8b09651b5b5a84f6a62639f95bf226f9e7b77355d9f28` | no | smoke | 184.0.48.150 | none |
| smallFlows.pcap | `data/nfr03/smallFlows.pcap` | 9,444,731 | `77d06d3f33f1a95fb9f2610f20ead8ce978449077d6ba22d4945b85bd48f75d1` | no | normal-real (observation) | 184.0.48.150 | none expected; unlabelled |
| mutated_packets_…_DoS_slowloris_16_06_2024.pcap | `data/pcap-input/` | 11,605,556 | `46491c205fbbb96fae4fecb1844abd0d0fcc522dc098f71abcb9452ce45345ad` | no | slowloris, multi-importer, resilience, resilience-consumer | 192.168.1.100 | DOS_LIKE (RULE) |
| Sunday_2022-04-10_2335_BRUTEFORCE_HTTPS_150s.pcap | `data/pcap-input/` | 275,188,455 | `efeee340ff4b150fac3f0d538839192bf2de27c5c6c87207b20666e3280e82a2` | no | brute-https (supplementary) | 184.0.48.150 | none (too slow for short windows) |
| synscan.pcapng | `data/pcap-input/synscan.pcapng` | 185,072 | `3ef7a9011bcc2901080d3800d52fd5bb5cbcc1aeb8b5943bed3810868400aa58` | no | synscan | 64.13.134.52 | PORT_SCAN (RULE) |
| abnormal-surge.pcap | `data/pcap-input/synthetic/` | 12,150,579 | `bd5c4766f38ca2bd588104687136ae9ba9dcc9661f45cf3a1c4cf7a31ff16fba` | **yes** | abnormal, statistical | 198.18.0.10 | ABNORMAL_CONNECTION_PATTERN (RULE and STATISTICAL) at 12:05:00–12:05:10 |
| normal-baseline.pcap | `data/pcap-input/synthetic/` | 7,332,604 | `02ee3d0ab58ab17ca5a5ca13caf064637a5c554f030d0235a386489461c78200` | **yes** | normal (benign control) | 198.18.0.10 | no RULE detection |
| brute-force-lab.pcap | `data/pcap-input/synthetic/` | 2,657,192 | `37f280ce6a78dd582109e3df2f56ae8769eda0218532a6481cbdbf27460072fb` | **yes** | brute-force | 198.18.0.10 | BRUTE_FORCE_LIKE (RULE), 198.19.66.6 → 198.18.0.10 at 12:01:00–12:01:30 |
| bigFlows.pcap | `data/nfr03/bigFlows.pcap` | 368,083,648 | `2b630291cc848c79949e12a54edebe07d20f644747db28899ac4d568c42dc141` | no | performance | 184.0.48.150 | load only |

Provenance and limitations (also in scenarios.json):

- **dns.cap**: Wireshark sample capture, 19 flows. Smoke test only.
- **smallFlows.pcap**: tcpreplay sample capture, mixed application traffic. **Unlabelled**: mostly ordinary traffic but not
  certified benign, so its detections are observations, not false positives. 18 non-IP frames are rejected.
- **Slowloris**: supplied by the team; attacker 192.168.1.101, web server 192.168.1.100:80; original source not documented.
  17,515 non-IP frames are rejected by the importer; contains UDP noise from spoofed addresses. Used unchanged.
- **Brute HTTPS**: supplied by the team; attacker 203.178.143.112 (2,048 connections to 184.0.48.150:443); original source not
  documented. Event time spans 5 hours despite the name. Kept unchanged as a **historical, supplementary** dataset (scenario
  `brute-https`, observation only): at most 3 / 4 / 15 server-side closures per client in 1 / 10 / 60 s (offline replay of
  the importer output; the Phase 1 audit measured 2 / 5 / 16), far below any short-window brute-force rule (now more than
  12 / 25 / 60). The mandatory Brute Force check uses the laboratory fixture `brute-force-lab.pcap`.
- **synscan.pcapng**: Wireshark sample capture, nmap SYN scan 172.16.0.8 → 64.13.134.52.
- **abnormal-surge.pcap**: **synthetic test data**, written by
  [make_abnormal_pcap.py](../../scripts/system-test/make_abnormal_pcap.py) offline (no packet is sent) and byte-identical on
  every run; the runner generates it when missing. Baseline of about 4 HTTPS connections/s, a 10 s surge to about 40/s with
  20 kB responses at 12:05:00–12:05:10 UTC (event time 2026-01-10), all in 198.18.0.0/15 (RFC 2544). Temporary: replace it by
  changing `captures.abnormal-synthetic` in scenarios.json. It is not a detection-quality benchmark.
- **normal-baseline.pcap** (Stage 3): **synthetic** benign control, `make_abnormal_pcap.py --kind normal`. 360 s of complete
  HTTPS connections, about 8 per second (Poisson) from 40 clients 198.18.1.1–40 to 198.18.0.10:443. Ground truth: no anomaly;
  acceptance: no RULE detection. The window-level statistical method still flags a few 1 s windows (its false-positive rate),
  which the scenario reports.
- **brute-force-lab.pcap** (Stage 3): **synthetic** laboratory scenario, `make_abnormal_pcap.py --kind brute`. The benign
  baseline for 0–120 s; from 60 s to 90 s the client 198.19.66.6 makes 10 login attempts per second to 198.18.0.10:22. Each
  attempt is a complete, short TCP connection (about 40 ms: handshake, about 300 bytes of filler "credentials", about 75 bytes
  of filler rejection, FIN sent by the service). No authentication is performed by anyone: the file is written offline.
  **Demonstration fixture**: its rate is above the 10 s and 60 s thresholds (100 > 25, 300 > 60; the 1 s window, 10 < 12,
  does not fire) by design, so it is no independent validation of
  the detector on real traffic.
- All synthetic files: written offline by [make_abnormal_pcap.py](../../scripts/system-test/make_abnormal_pcap.py) (no
  socket is opened, no packet is sent), byte-identical on every run (fixed seeds), addresses only from 198.18.0.0/15
  (RFC 2544, never routed), Ethernet/IPv4/TCP frames with valid checksums that the **real pcap-importer** decodes into flows.
  The runner generates a missing file. Regenerate by hand:
  `python3 scripts/system-test/make_abnormal_pcap.py [--kind abnormal|normal|brute] <output.pcap>`.
- **bigFlows.pcap**: tcpreplay sample capture, 791,615 packets, 42,755 flows. Load only.

**Demonstration fixtures vs. evaluation data.** The synthetic PCAPs above are demonstration/functional fixtures built for
a documented laboratory behaviour; they are not independent quality benchmarks. Detection quality (precision, recall, F1)
is evaluated separately on the labelled held-out flow fixtures below (DS-QE, `quality-evaluation.jsonl`).

## Labelled flow fixtures (functional and quality stages)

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
instead of 127.1.1.1. The isolated test stack runs the analysis with `NETGUARD_SERVICE_IP=127.1.1.1` (env.sh), so
the fixtures match its configured service ([#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).

**Detection quality data.** `quality-calibration` was for checking the measurement only. `quality-evaluation` is the held-out
set: 40 blocks of 120 s, of which 24 are normal and 16 contain one anomaly each (4 per type). No detector setting was changed
for either set.

**Load.** NFR01/NFR02 use `bigFlows.pcap` through the real importer ([perf_pcap.py](../../scripts/system-test/perf_pcap.py)).
The synthetic paced generator in `performance.py` remains only as background load for `resilience-extended`.

**Multiple importers (NFR03)** split a capture at run time with [split_pcap.py](../../scripts/system-test/split_pcap.py): by
connection, packets and timestamps unchanged, parts written to a temporary folder.

Generated labels stay outside the detector input: the importer keeps them in its own report.
