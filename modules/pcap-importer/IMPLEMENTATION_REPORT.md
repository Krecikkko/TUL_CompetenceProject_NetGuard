# NetGuard PCAP/flow ingestion: implementation report

Module: `modules/pcap-importer/` (package `netguard_ingest`)
Owner: Member 1, Network Data & Flow Processing
Requirements covered: F01 (import prepared PCAP/flow data and validate input),
F02 (convert traffic into a normalised flow model), provenance for F15.

Technical details are in [docs/DESIGN.md](docs/DESIGN.md); commands in
[docs/HOW_TO_RUN.md](docs/HOW_TO_RUN.md). This report summarises what exists,
how it was tested, measured performance, deviations and limitations.

## 1. Implemented capabilities

* Import of prepared **pcap** (µs and ns, both byte orders) and **pcapng**
  (multiple sections and interfaces, per-interface link type and timestamp
  resolution) captures.
* Import of prepared **NetGuard-native flow datasets** in CSV and JSON-lines,
  with explicit, versioned mapping profiles (`netguard-native` built in).
* Packet decoding with dpkt: Ethernet (VLAN, QinQ, MPLS), Linux SLL/SLL2,
  NULL/LOOP, raw IP; IPv4, IPv6 with extension headers; TCP, UDP, ICMP, ICMPv6.
* **Unidirectional** flow extraction with idle timeout, active timeout,
  end-of-capture flush and a bounded flow table.
* Normalisation and validation identical for both input types, followed by a
  JSON Schema check against `contracts/kafka/flow-event.v1.schema.json`.
* Output as JSON-lines per ingestion: `flows.jsonl` (FlowEvent v1),
  `provenance.jsonl`, `rejects.jsonl`, `report.json`, plus the catalogue
  `ingestions.jsonl`. Directories appear atomically.
* Item-level rejection with stable error codes; the tool does not stop on
  malformed packets or records.
* No traffic is generated or simulated. Dataset records marked as simulator
  output are rejected (`SYNTHETIC_RECORD_REJECTED`).

## 2. Files

```text
modules/pcap-importer/
├── netguard_ingest/
│   ├── __init__.py, __main__.py
│   ├── cli.py              commands pcap | flows | list | validate-output
│   ├── config.py           defaults < environment < CLI
│   ├── pipeline.py         file checks, SHA-256, orchestration, report
│   ├── serialize.py        final check and single JSON serialisation of a flow
│   ├── capture/reader.py   pcap/pcapng record framing
│   ├── capture/decoder.py  link/network/transport decoding (dpkt)
│   ├── capture/aggregator.py  flow table and timeouts
│   ├── datasets/reader.py  CSV / JSON-lines streaming
│   ├── datasets/mapping.py mapping profiles, type conversion
│   ├── datasets/processing.py  per-record processing, worker processes
│   ├── datasets/profiles/netguard-native.json
│   ├── normalize.py        value rules
│   ├── validation.py       cross-field rules
│   ├── contract.py         FlowEvent v1 JSON Schema check
│   ├── output.py           atomic output directory, catalogue
│   ├── kafka_sink.py       Kafka publishing, key modes, headers
│   ├── model.py, errors.py, ids.py, logging_setup.py
├── tests/                  pytest suite, genuine captures in tests/data/pcap
├── scripts/fetch_test_pcaps.sh, scripts/bench_dataset.py
├── docs/DESIGN.md, docs/HOW_TO_RUN.md, docs/ANALYSIS_INTEGRATION.md
├── README.md, IMPLEMENTATION_REPORT.md
├── pyproject.toml, requirements.txt, requirements-dev.txt
```

No source, contract or test file outside `modules/pcap-importer/` was changed.

## 3. Libraries

| Library | Version | Use |
|---|---|---|
| dpkt | 1.9.8 | pcap/pcapng header classes and all protocol parsing |
| jsonschema[format] | 4.26.0 | FlowEvent v1 contract check (the `format` extra enables `date-time`, `ipv4`, `ipv6`) |
| pytest | dev only | tests |

dpkt's own `pcap.Reader`/`pcapng.Reader` are not used for framing, because they
drop the original packet length, apply only the first pcapng interface and
return float timestamps (DESIGN.md §2). Headers are still decoded with dpkt
classes.

## 4. Key policies (summary)

| Topic | Policy |
|---|---|
| Flow key | `(src_ip, src_port, dst_ip, dst_port, IP protocol number)`; ports `null` for ICMP/ICMPv6/OTHER; A→B and B→A are separate flows |
| Timeouts | idle 60 s, active 1800 s, table limit 1,000,000 (all configurable) |
| Flow end | idle timeout, active timeout, end of capture, table limit; TCP FIN/RST do not close flows |
| Bytes | IP layer as captured (IP header to end of IP packet); link-layer headers, padding and FCS excluded |
| Fragments | non-first fragments rejected (`IP_FRAGMENT_NOT_REASSEMBLED`), no reassembly |
| Timestamps | RFC 3339 UTC, µs precision; naive dataset timestamps rejected unless a zone is configured |
| IP addresses | IPv4 dotted quad; IPv6 RFC 5952 lower-case; IPv4-mapped as `::ffff:a.b.c.d` on every Python version |
| Missing vs zero | empty cell / `null` means unavailable and is never turned into `0` |
| `tcp_flags` | bitwise OR of observed flags; `null` for non-TCP |
| Identifiers | `flow_id` deterministic (UUIDv5), `ingestion_id` per run; both in `provenance.jsonl` and Kafka headers, not in the slim FlowEvent |

## 5. Tests executed

Command: `python -m pytest` in `modules/pcap-importer`.

| Interpreter | Result |
|---|---|
| Python 3.11.18 (Linux) | 190 passed |
| Python 3.14 (Linux, the Docker image's version) | 190 passed |

| Test file | Tests | Scope |
|---|---:|---|
| test_capture_reader.py | 30 | framing, multi-interface pcapng, truncation, bad magic, unsupported formats |
| test_packet_decoder.py | 19 | link types, IPv4/IPv6, transport headers, malformed packets |
| test_flow_aggregation.py | 25 | direction, counters, timeouts, table limit, flags |
| test_dataset_ingestion.py | 11 | CSV/JSON-lines, malformed lines, encoding, missing columns, simulator records |
| test_normalize_validate.py | 66 | value rules, cross-field rules, contract check |
| test_integration.py | 27 | CLI end to end on genuine captures, outputs, report, provenance |
| test_kafka_sink.py | 7 | key, headers incl. sequence, delivery accounting, full producer queue |
| test_throughput.py | 5 | parallel = serial output (JSON-lines and CSV, incl. rejects and duplicates), contract fast path = full validation, key modes |

All captures in `tests/data/pcap/` are public captures listed with URL and
SHA-256 in `tests/data/pcap/SOURCES.md`; `conftest.py` checks the hashes before
the tests run. Malformed-input tests modify temporary copies only.

### End-to-end run on all sample captures

Every capture in `tests/data/pcap/` was imported with the CLI, then checked:
`validate-output` passes, `flows.jsonl` / `provenance.jsonl` / `rejects.jsonl`
agree with `report.json`, examined packets = packets in flows + rejected
packets, and each `flows.jsonl` re-imports as a NetGuard-native dataset with
status `COMPLETED`. Output was identical on Python 3.11.18 and 3.12.10 (apart
from `ingestion_id` in provenance).

| Capture | Packets | Flows | Rejected | Reason |
|---|---:|---:|---:|---|
| 200722_tcp_anon.pcapng | 35 | 4 | 0 | |
| arp-storm.pcap | 622 | 0 | 622 | NON_IP_PACKET (ARP) |
| arp_resolution.pcapng | 2 | 0 | 2 | NON_IP_PACKET (ARP) |
| dns.cap | 38 | 19 | 0 | |
| http_ip4and6.pcapng | 20 | 4 | 0 | |
| icmp_echo.pcapng | 8 | 2 | 0 | |
| icmp_traceroute.pcapng | 54 | 10 | 0 | |
| ipv4frags.pcap | 3 | 2 | 1 | IP_FRAGMENT_NOT_REASSEMBLED |
| loopback.pcap | 6 | 0 | 6 | NON_IP_PACKET (ethertype 0x9000) |
| sr-header.pcap | 10 | 1 | 4 | UNSUPPORTED_IP_PROTOCOL (IPv6-in-IPv6) |
| synscan.pcapng | 2011 | 2002 | 0 | |
| tcp-ecn-sample.pcap | 479 | 2 | 0 | |
| tcp_handshake.pcapng | 3 | 2 | 0 | |
| tcp_teardown.pcapng | 4 | 2 | 0 | |
| telnet-raw.pcap | 272 | 2 | 0 | |
| tfp_capture.pcapng | 1648 | 19 | 977 | UNSUPPORTED_LINK_TYPE=975 (USB interface), UNSUPPORTED_IP_PROTOCOL=2 |
| udp_dnsrequest.pcapng | 1 | 1 | 0 | |
| v6.pcap | 161 | 64 | 0 | |

Total: 18 captures, 2,136 flows. The rejections are expected for the content
of these files.

### Not tested on genuine data

SLL, SLL2, NULL/LOOP, raw-IP files, VLAN, MPLS, big-endian files,
nanosecond-resolution pcap, and pcapng Packet/Simple Packet blocks. They are
implemented from the format specifications, but no downloaded capture
contains them.

## 6. Performance

### NFR01: 1.5 million flows (5 minutes at 5,000 flows/s)

Dataset: the shape of `scripts/system-test/importer_capacity.py` (JSON-lines,
1,500,000 flows, 290 MB), imported with `scripts/bench_dataset.py`. Kafka 3.9.0
broker with 6 partitions on the same host. The host allowed **one CPU** (cgroup
quota) for the importer *and* the broker, so these are single-core figures.
All runs: status `COMPLETED`, 1,500,000 of 1,500,000 messages delivered.

| Version | Python | Kafka | Flows/s | Duration |
|---|---|---|---:|---:|
| before (7a27ce5 importer) | 3.11 | discarded | 5,172 | 290 s |
| before (7a27ce5 importer) | 3.14 | real broker | 5,346 | 281 s |
| now, 1 process | 3.11 | discarded | 23,255 | 64.5 s |
| now, 1 process | 3.11 | real broker | 17,683 | 84.8 s |
| now, 1 process | 3.14 | real broker | **19,276** | 77.8 s |
| now, 4 workers on the same single CPU | 3.11 | real broker | 16,836 | 89.1 s |

The single-process path is **3.6 times faster** with a real broker on the same
CPU. On the test laptop of TC-021/TC-022 (1,808 flows/s before), the same factor
gives about 6,500 flows/s on one core. The worker run on one CPU shows the
process overhead only: it gives the same output, but cannot be faster without a
second core. The gain from workers on several cores was **not measured** here;
reading, writing and publishing stay in the main process, so it is bounded by
that process.

What changed (DESIGN.md §13):

| Cost before (profile, per flow) | Change |
|---|---|
| JSON Schema validation with `jsonschema`, ~60 % | Fast path for the exact FlowEvent v1 schema with the same format checker; full validation only for events that fail it |
| Event serialised twice (file and Kafka) | Serialised once, same text for both |
| IP parsing and canonicalisation per record and again in validation, ~10 % | Cached per address |
| RFC 3339 parsing with two regular-expression passes | Direct parse of the canonical form |
| Everything in one process | Flow datasets: workers parse, normalise, validate and serialise; the main process keeps input order |

### PCAP

`synscan.pcapng` (2,011 packets, 2,002 flows), in-process, best of 3,
Python 3.11: 0.203 s, about **9,900 flows/s** (before: about 5,500). PCAP
aggregation stays in one process.

### Not measured here

The full system test (`importer_capacity.py`) with analysis and flow storage
needs the Docker stack, which was not available. Memory: the main process holds
at most `4 × workers` batches of 1,000 records; each worker holds one batch.

## 7. Quick reference

```bash
cd modules/pcap-importer
python -m pip install -r requirements-dev.txt
bash scripts/fetch_test_pcaps.sh                      # only if captures are missing

python -m netguard_ingest pcap tests/data/pcap/telnet-raw.pcap --output-dir ./ingestion-output
python -m netguard_ingest pcap tests/data/pcap --output-dir ./ingestion-output      # whole directory
python -m netguard_ingest flows my_flows.csv --output-dir ./ingestion-output
python -m netguard_ingest flows my_flows.jsonl --output-dir ./ingestion-output
python -m netguard_ingest list --output-dir ./ingestion-output
python -m netguard_ingest validate-output ./ingestion-output/<ingestion_id>/flows.jsonl
python -m pytest
```

Options: `--idle-timeout`, `--active-timeout`, `--max-active-flows`,
`--dataset-id`, `--scenario-label`, `--emit-other-protocols`,
`--no-contract-validation`, `--fail-on-rejections`, `--kafka-key`, `--workers`, `--json`; global
`--log-level`, `--log-format json`. Full table in HOW_TO_RUN.md §7.

## 8. Deviations

* Publishing to Kafka topic `flows.normalized` is optional (configured bootstrap
  servers); JSON-lines files are always written.
* The Kafka key is the dataset ID by default, not `src_ip` as in
  `examples/kafka/common.kafka_key` (reason: docs/ANALYSIS_INTEGRATION.md).
* No time-window features (pps, bps, unique ports/IPs, new-connection rate);
  these belong downstream.
* Only the `netguard-native` mapping profile is included.

## 9. Known limitations

* No IP reassembly: non-first fragments are rejected and counted, so flows
  with fragmented datagrams undercount packets and bytes.
* Tunnels (GRE, IP-in-IP, VXLAN, PPPoE) are not decapsulated.
* TCP FIN/RST and port reuse within the idle timeout do not split flows.
* Bidirectional dataset records (for example CICFlowMeter) cannot be mapped to
  unidirectional flows by a profile alone.
* Link types and formats listed in §5 "Not tested on genuine data".
* NFR01 was measured for the importer alone (§6), not yet in the full stack.
* PCAP flow aggregation runs in one process.
* With several importers and analysis instances, correct detections need
  changes in the analysis module (docs/ANALYSIS_INTEGRATION.md).
