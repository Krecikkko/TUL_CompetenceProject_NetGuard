"""Pagination, filters, traceability (F15), configuration (F10) and Kafka message validation of the consumers."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from model_bakery import baker

from core.contract import ContractError
from core.management.commands.consume_detections import Command as DetectionCommand
from core.management.commands.consume_flows import Command as FlowCommand
from core.models import AnalysisConfiguration, Detection, NetworkFlow, TimeWindow

FLOW = {"start_time": "2026-11-23T09:00:01Z", "duration_ms": 1.5, "src_ip": "192.168.1.10", "src_port": 4000,
        "dst_ip": "10.0.0.5", "dst_port": 22, "protocol": "TCP", "packets": 3, "bytes": 180, "tcp_flags": 2}
DETECTION = {"type": "BRUTE_FORCE_LIKE", "method": "RULE", "rule_id": "BRUTE_FORCE_LIKE", "severity": "HIGH",
             "confidence": 0.5, "src_ip": "192.168.1.10", "dst_ip": "10.0.0.5", "timestamp": "2026-12-08T10:00:00Z",
             "window_start": "2026-11-23T09:00:00Z", "duration_seconds": 1,
             "features": [{"name": "Failed connections amount", "value": 9}], "explanation": "test explanation"}


def record(value, topic="flows.normalized", headers=None, offset=0):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return SimpleNamespace(value=raw, topic=topic, partition=0, offset=offset,
                           headers=[(k, v.encode()) for k, v in (headers or {}).items()])


def flow_command():
    c = FlowCommand()
    c.batch_size, c.stats = 100, {"stored": 0, "rejected": 0, "duplicates": 0}
    return c


def detection_command():
    c = DetectionCommand()
    c.batch_size, c.stats = 100, {"stored": 0, "rejected": 0, "duplicates": 0}
    return c


@pytest.mark.parametrize("value", [
    b"not json", b"\xff", [1, 2], {k: v for k, v in FLOW.items() if k != "protocol"}, dict(FLOW, extra=1),
    dict(FLOW, packets="3"), dict(FLOW, src_ip="999.1.1.1"), dict(FLOW, start_time="broken"),
    dict(FLOW, start_time="2026-11-23T09:00:01"), dict(FLOW, src_port=70000), dict(FLOW, protocol="XYZ"),
    dict(FLOW, protocol="UDP"),
], ids=["not-json", "not-utf8", "array", "missing", "extra", "type", "ip", "time", "naive-time", "port", "enum",
        "flags-on-udp"])
def test_invalid_flow_messages_are_rejected(value):
    with pytest.raises(ContractError):
        flow_command().deserialize_event(record(value))


@pytest.mark.parametrize("value", [
    dict(DETECTION, severity="EXTREME"), dict(DETECTION, confidence=7.0), dict(DETECTION, type="OTHER"),
    {k: v for k, v in DETECTION.items() if k != "explanation"}, dict(DETECTION, duration_seconds=5),
    dict(DETECTION, features=[]), dict(DETECTION, features=[{"name": "x", "value": "text"}]),
    dict(DETECTION, src_ip="not-an-ip"),
], ids=["severity", "confidence", "type", "missing", "duration", "no-features", "feature-type", "ip"])
def test_invalid_detection_messages_are_rejected(value):
    with pytest.raises(ContractError):
        detection_command().deserialize_event(record(value, topic="detections.created"))


@pytest.mark.django_db
def test_flows_store_provenance_and_ignore_redelivery():
    c = flow_command()
    headers = {"netguard-flow-id": "flow-1", "netguard-ingestion-id": "ing-1", "netguard-dataset-id": "ds-1"}
    c.store([c.deserialize_event(record(FLOW, headers=headers))])
    c.store([c.deserialize_event(record(FLOW, headers=headers))])   # the same message delivered again
    c.store([c.deserialize_event(record(FLOW, headers=dict(headers, **{"netguard-ingestion-id": "ing-2"})))])
    assert NetworkFlow.objects.count() == 2   # once per ingestion
    f = NetworkFlow.objects.order_by("id").first()
    assert (f.flow_id, f.ingestion_id, f.dataset_id) == ("flow-1", "ing-1", "ds-1")


@pytest.mark.django_db
def test_detections_are_stored_once_and_traceable(api_client):
    fc, dc = flow_command(), detection_command()
    headers = {"netguard-flow-id": "flow-1", "netguard-ingestion-id": "ing-1", "netguard-dataset-id": "ds-1"}
    det_headers = {"netguard-detection-id": "det-1", "netguard-dataset-id": "ds-1", "netguard-ingestion-id": "ing-1",
                   "netguard-trigger-flow-id": "flow-1"}
    # the detection arrives before its flow
    dc.store([dc.deserialize_event(record(DETECTION, "detections.created", det_headers))])
    dc.store([dc.deserialize_event(record(DETECTION, "detections.created", det_headers))])   # redelivered
    assert Detection.objects.count() == 1 and TimeWindow.objects.count() == 1
    fc.store([fc.deserialize_event(record(FLOW, headers=headers)),
              fc.deserialize_event(record(dict(FLOW, src_ip="10.0.0.5", dst_ip="192.168.1.10", src_port=22,
                                               dst_port=4000, tcp_flags=17), headers=dict(headers, **{"netguard-flow-id": "flow-2"}))),
              fc.deserialize_event(record(FLOW, headers=dict(headers, **{"netguard-flow-id": "flow-3", "netguard-dataset-id": "other"})))])
    d = Detection.objects.get()
    data = api_client.get(f"/api/detections/{d.id}/flows/").json()
    assert data["dataset_id"] == "ds-1" and data["trigger_flow"]["source_ip"] == "192.168.1.10"
    assert data["count"] == 2   # both directions of the pair, only this dataset
    assert api_client.get(f"/api/windows/{d.window_id}/flows/").json()["count"] == 2


@pytest.mark.django_db
def test_window_flows_include_long_flows_active_in_the_window(api_client):
    """A long flow that started before the window and still runs in it is part of the window's evidence (the importer
    emits it when it ends; the analysis counts it in the window open then). A flow that ended before is not."""
    fc, dc = flow_command(), detection_command()
    h = lambda fid: {"netguard-flow-id": fid, "netguard-ingestion-id": "ing-1", "netguard-dataset-id": "ds-1"}
    dc.store([dc.deserialize_event(record(DETECTION, "detections.created",
                                          {"netguard-detection-id": "det-long", "netguard-dataset-id": "ds-1"}))])
    fc.store([fc.deserialize_event(record(dict(FLOW, start_time="2026-11-23T08:59:00Z", duration_ms=60500.0), headers=h("long"))),
              fc.deserialize_event(record(dict(FLOW, start_time="2026-11-23T08:59:00Z", duration_ms=1000.0), headers=h("ended")))])
    d = Detection.objects.get()
    ids = [f["flow_id"] for f in api_client.get(f"/api/detections/{d.id}/flows/").json()["results"]]
    assert ids == ["long"]
    flow = NetworkFlow.objects.get(flow_id="long")
    assert api_client.get(f"/api/flows/{flow.id}/windows/").json()["count"] == 1


@pytest.mark.django_db
def test_configuration_is_stored_and_exposed(api_client):
    dc = detection_command()
    msg = {"published_at": "2026-12-08T10:00:00Z", "configuration": {"serviceIp": "10.0.0.5", "BruteConnectionsTresh": [8, 20, 60]}}
    dc.store([dc.deserialize_event(record(msg, topic="analysis.config"))])
    data = api_client.get("/api/config/").json()
    assert data["current"]["service_ip"] == "10.0.0.5"
    assert data["current"]["parameters"]["BruteConnectionsTresh"] == [8, 20, 60]
    assert AnalysisConfiguration.objects.count() == 1


@pytest.mark.django_db
def test_lists_are_bounded_and_filterable(api_client):
    base = datetime.fromisoformat("2026-11-23T09:00:00Z")
    for i in range(7):
        baker.make(NetworkFlow, start_timestamp_us=base + timedelta(seconds=i), duration_us=timedelta(0),
                   source_ip="10.1.1.1" if i % 2 else "10.1.1.2", destination_ip="10.0.0.5", protocol="TCP",
                   packet_count=1, byte_count=10, dataset_id="a" if i < 3 else "b")
    data = api_client.get("/api/flows/?limit=2&offset=1").json()
    assert data["count"] == 7 and len(data["results"]) == 2
    assert api_client.get("/api/flows/?source_ip=10.1.1.1").json()["count"] == 3
    assert api_client.get("/api/flows/?dataset_id=a").json()["count"] == 3
    assert api_client.get("/api/flows/?limit=0").status_code == 400
    assert api_client.get("/api/flows/?limit=999999").status_code == 400
    assert api_client.get("/api/flows/?unknown=1").status_code == 400
    assert api_client.get("/api/detections/?method=STATISTICAL").status_code == 200
    assert api_client.get("/api/detections/?method=EVIL").status_code == 400
    assert set(api_client.get("/api/statistics/").json()) >= {"flows", "detections", "detections_by_method"}


@pytest.mark.django_db
def test_new_endpoints_require_authentication():
    from rest_framework.test import APIClient
    anonymous = APIClient()
    for path in ("/api/config/", "/api/statistics/", "/api/detections/1/flows/"):
        assert anonymous.get(path).status_code == 403
