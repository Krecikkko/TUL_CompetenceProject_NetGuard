"""Throughput-related behaviour: parallel dataset processing gives exactly the
serial result, the contract fast path agrees with full JSON Schema validation,
and the Kafka key modes. Records come from genuine captures (and mutated
copies of them)."""
from __future__ import annotations

import copy
import json

import pytest
from conftest import genuine, native_records, read_jsonl

from netguard_ingest.config import IngestionConfig
from netguard_ingest.contract import FlowEventContract
from netguard_ingest.datasets.processing import PARALLEL_MIN_BYTES, resolve_workers
from netguard_ingest.kafka_sink import KafkaFlowPublisher, message_key
from netguard_ingest.pipeline import ingest_flow_dataset, ingest_pcap


@pytest.fixture(scope="module")
def events(tmp_path_factory):
    out = tmp_path_factory.mktemp("pcap-out")
    rows = []
    for name in ("v6.pcap", "dns.cap", "icmp_echo.pcapng", "tcp-ecn-sample.pcap", "tcp_handshake.pcapng"):
        rows.extend(native_records(ingest_pcap(genuine(name), IngestionConfig(output_root=out)).output_dir))
    return rows


def _mixed_dataset(path, events, copies=40):
    """Valid records, duplicates, invalid values, malformed and non-UTF-8 lines."""
    lines = []
    for n in range(copies):
        for i, event in enumerate(events):
            row = dict(event, flow_id=f"{event['flow_id']}-{n}")
            if i % 17 == 0:
                row["src_port"] = 70000
            if i % 23 == 0:
                row["flow_id"] = events[0]["flow_id"] + "-0"   # duplicate
            lines.append(json.dumps(row).encode())
        lines.extend([b"", b"{not json", b"[1, 2]", b"\xff\xfe broken"])
    path.write_bytes(b"\n".join(lines) + b"\n")
    return path


def _strip_ids(rows):
    return [{k: v for k, v in r.items() if k != "ingestion_id"} for r in rows]


class Recorder:
    def __init__(self):
        self.messages = []

    def produce(self, topic, key, value, headers, on_delivery):
        self.messages.append((key, value, [(k, v) for k, v in headers if k != "netguard-ingestion-id"]))
        on_delivery(None, None)

    def poll(self, _timeout):
        return 0

    def flush(self, _timeout):
        return 0


def _run(path, tmp_path, workers, name):
    producer = Recorder()
    config = IngestionConfig(output_root=tmp_path / name, workers=workers, dataset_id="mixed")
    result = ingest_flow_dataset(path, config, KafkaFlowPublisher("x:1", producer=producer))
    return result, producer.messages


def test_parallel_output_equals_serial(tmp_path, events):
    path = _mixed_dataset(tmp_path / "mixed.jsonl", events)
    serial, serial_msgs = _run(path, tmp_path, 1, "serial")
    parallel, parallel_msgs = _run(path, tmp_path, 3, "parallel")
    assert serial.report["workers"] == 1 and parallel.report["workers"] == 3
    assert serial.status == parallel.status == "COMPLETED_WITH_REJECTIONS"
    for name in ("flows.jsonl", "provenance.jsonl", "rejects.jsonl"):
        assert _strip_ids(read_jsonl(serial.output_dir / name)) == _strip_ids(read_jsonl(parallel.output_dir / name))
    assert serial_msgs == parallel_msgs and len(serial_msgs) == serial.report["flows"]["normalized"] > 0
    for section in ("flows", "records", "rejections", "dataset"):
        assert serial.report[section] == parallel.report[section]
    assert set(serial.report["rejections"]["by_code"]) >= {"DUPLICATE_RECORD", "INVALID_PORT", "MALFORMED_RECORD",
                                                           "INVALID_ENCODING"}


def test_parallel_csv_equals_serial(tmp_path, events):
    columns = ["flow_id", "start_time", "duration_ms", "src_ip", "src_port", "dst_ip", "dst_port", "protocol",
               "packets", "bytes", "tcp_flags"]
    rows = [",".join("" if e[c] is None else str(e[c]) for c in columns) for e in events * 20]
    path = tmp_path / "flows.csv"
    path.write_text(",".join(columns) + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    serial, serial_msgs = _run(path, tmp_path, 1, "serial")
    parallel, parallel_msgs = _run(path, tmp_path, 2, "parallel")
    assert read_jsonl(serial.output_dir / "flows.jsonl") == read_jsonl(parallel.output_dir / "flows.jsonl")
    assert serial_msgs == parallel_msgs
    assert serial.report["records"] == parallel.report["records"]


def test_automatic_workers_stay_serial_for_small_inputs():
    assert resolve_workers(0, PARALLEL_MIN_BYTES - 1) == 1
    assert resolve_workers(3, 10) == 3
    assert resolve_workers(0, PARALLEL_MIN_BYTES) >= 1


def _variants(event):
    yield event
    for field, value in (("src_port", 65536), ("src_port", -1), ("src_port", True), ("src_port", 1.0),
                         ("packets", -1), ("bytes", "12"), ("duration_ms", -0.5), ("duration_ms", "1"),
                         ("tcp_flags", 256), ("tcp_flags", 2), ("protocol", "SCTP"), ("src_ip", "999.1.1.1"),
                         ("dst_ip", "fe80::1%eth0"), ("start_time", "2004-13-01T00:00:00.000000Z"),
                         ("start_time", "yesterday"), ("dst_port", None)):
        mutated = copy.deepcopy(event)
        mutated[field] = value
        yield mutated
    extra = dict(event, flow_id="x")
    yield extra
    missing = dict(event)
    missing.pop("bytes")
    yield missing


def test_contract_fast_path_agrees_with_full_validation(events):
    fast = FlowEventContract()
    full = FlowEventContract()
    full.fast_path = False
    assert fast.fast_path
    checked = 0
    for event in events:
        flow_event = {k: event[k] for k in ("start_time", "duration_ms", "src_ip", "src_port", "dst_ip", "dst_port",
                                           "protocol", "packets", "bytes", "tcp_flags")}
        for variant in _variants(flow_event):
            assert bool(fast.errors(variant)) == bool(full.errors(variant)), variant
            checked += 1
    assert checked > 1000


def test_message_key_modes():
    assert message_key("dataset", "10.0.0.1", "10.0.0.2", "ds-1") == "ds-1"
    assert message_key("dataset", "10.0.0.1", "10.0.0.2", None) == "10.0.0.1"
    assert message_key("src_ip", "10.0.0.1", "10.0.0.2", "ds-1") == "10.0.0.1"
    assert message_key("conversation", "10.0.0.2", "10.0.0.1", "ds-1") == \
        message_key("conversation", "10.0.0.1", "10.0.0.2", "ds-1") == "10.0.0.1|10.0.0.2"
    with pytest.raises(ValueError):
        KafkaFlowPublisher("x:1", producer=Recorder(), key_mode="random")
