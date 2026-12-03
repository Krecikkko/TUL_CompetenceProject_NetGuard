"""Flows are emitted in end-time order (ANALYSIS-003 / GitHub issue #11). Flows come from genuine
captures; dataset rows are those flows, re-timed where a test needs a specific overlap."""
from __future__ import annotations

import importlib.util
import json
import random

import pytest
from conftest import ALL, FLOW_EVENT_FIELDS, MODULE_ROOT, genuine, native_records, read_jsonl
from test_dataset_ingestion import write_csv, write_jsonl
from test_kafka_sink import FakeProducer

from netguard_ingest import pipeline
from netguard_ingest.kafka_sink import KafkaFlowPublisher
from netguard_ingest.pipeline import ingest_flow_dataset, ingest_pcap

# The analysis module's own time arithmetic: the order must match ITS window expiration rule.
_spec = importlib.util.spec_from_file_location(
    "analysis_time_utils", MODULE_ROOT.parent / "analysis" / "Scripts" / "TimeUtils.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
TimeUtils = _module.TimeUtils


def end(event):
    return TimeUtils.add(TimeUtils.parse(event["start_time"]), 0, event["duration_ms"])


def publish(ingest, path, config):
    producer = FakeProducer()
    result = ingest(path, config, KafkaFlowPublisher("kafka:9092", producer=producer))
    return result, [m["value"] for m in producer.messages]


@pytest.fixture
def rows(config):
    return native_records(ingest_pcap(genuine("v6.pcap"), config).output_dir)


@pytest.mark.parametrize("name", ALL)
def test_pcap_flows_published_by_end_time(name, config):
    result, events = publish(ingest_pcap, genuine(name), config)
    assert [end(e) for e in events] == sorted(end(e) for e in events)
    flows = result.report["flows"]
    assert flows["extracted"] == flows["normalized"] + flows["rejected"]
    assert len(events) == flows["normalized"] == result.report["kafka"]["delivered"]


def test_end_of_capture_burst_is_reordered(config):
    """Flows still open at the end of the capture close together, in first-packet order."""
    result, events = publish(ingest_pcap, genuine("v6.pcap"), config)
    provenance = read_jsonl(result.output_dir / "provenance.jsonl")
    first = [p["first_packet_index"] for p in provenance if p["end_reason"] == "END_OF_CAPTURE"]
    assert len(first) > 10 and first != sorted(first)
    assert [e["start_time"] for e in events] != sorted(e["start_time"] for e in events)


@pytest.mark.parametrize("write,name", [(write_csv, "d.csv"), (write_jsonl, "d.jsonl")])
def test_dataset_order_is_independent_of_input_order(write, name, tmp_path, config, rows):
    # a flow that starts first and ends last, and several flows with one common end time
    multi = [r for r in rows if r["packets"] > 1]
    long_running, tied = multi[0], multi[1:5]
    long_running.update(start_time="2001-01-01T00:00:00.000001Z", duration_ms=3_600_000.5)
    for seconds, row in enumerate(tied):
        row.update(start_time=f"2001-01-01T00:00:{10 + seconds}.000000Z", duration_ms=(20 - seconds) * 1000.0)
    tied[1].update(start_time=tied[0]["start_time"], duration_ms=tied[0]["duration_ms"])  # same start, same end
    rows = [long_running, *tied]

    sequences = []
    for seed in range(5):
        random.Random(seed).shuffle(rows)
        _, events = publish(ingest_flow_dataset, write(tmp_path / name, rows), config)
        sequences.append(events)
    assert all(s == sequences[0] for s in sequences)
    assert len({end(e) for e in sequences[0][:-1]}) == 1          # ties first ...
    assert sequences[0][-1]["duration_ms"] == 3_600_000.5         # ... the long-running flow last


def test_dataset_export_is_published_like_its_capture(tmp_path, config, rows):
    _, from_pcap = publish(ingest_pcap, genuine("v6.pcap"), config)
    random.Random(1).shuffle(rows)
    _, from_dataset = publish(ingest_flow_dataset, write_jsonl(tmp_path / "x.jsonl", rows), config)
    assert from_dataset == from_pcap and list(from_dataset[0]) == FLOW_EVENT_FIELDS


def test_invalid_records_keep_location_and_counts(tmp_path, config, rows):
    rows.reverse()
    rows[0]["src_ip"] = "10.0.0.999"     # rejected while reading
    rows[3]["bytes"] = 1                 # rejected by validate_flow, after sorting
    result, events = publish(ingest_flow_dataset, write_jsonl(tmp_path / "x.jsonl", rows), config)
    got = {r["location"]["record_number"]: r["code"] for r in read_jsonl(result.output_dir / "rejects.jsonl")}
    assert got == {1: "INVALID_IP_ADDRESS", 4: "INCONSISTENT_COUNTERS"}
    n = len(rows)
    assert result.report["records"] == {"read": n, "accepted": n - 2, "rejected": 2}
    flows = result.report["flows"]
    assert (flows["extracted"], flows["normalized"], flows["rejected"]) == (n - 1, n - 2, 1)
    assert len(events) == result.report["kafka"]["delivered"] == n - 2


def test_unrepresentable_end_time_does_not_fail_the_import(tmp_path, config, rows):
    row = next(r for r in rows if r["packets"] > 1)
    row["duration_ms"] = 1e18
    result, events = publish(ingest_flow_dataset, write_jsonl(tmp_path / "x.jsonl", rows), config)
    assert result.status == "COMPLETED" and len(events) == len(rows)
    assert events[-1]["duration_ms"] == 1e18


def test_nothing_is_published_when_preparation_fails(tmp_path, config, rows, monkeypatch):
    def broken(_path):
        yield from list(real(_path))[:5]
        raise OSError("disk error")

    real = pipeline.iter_jsonl
    monkeypatch.setattr(pipeline, "iter_jsonl", broken)
    result, events = publish(ingest_flow_dataset, write_jsonl(tmp_path / "x.jsonl", rows), config)
    assert result.status == "FAILED" and result.report["data_imported"] is False and events == []
    assert json.loads((result.output_dir / "report.json").read_text())["kafka"]["produced"] == 0
