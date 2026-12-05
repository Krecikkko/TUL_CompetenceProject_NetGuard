"""Per-record processing of flow datasets, serial or in worker processes.

:class:`DatasetRecordProcessor` turns one framed input item into one compact,
picklable *outcome*. The pipeline consumes outcomes strictly in input order,
so output files, Kafka messages, rejects and statistics are identical whether
records are processed in the main process or by :func:`parallel_outcomes`.

Only state that depends on earlier records (duplicate ``flow_id`` detection,
counters, numbering) is kept in the main process.
"""
from __future__ import annotations

import json
import multiprocessing
import os
from collections import deque
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

from ..contract import FlowEventContract
from ..errors import ErrorCode, RejectRecord, ValidationIssue
from ..ids import dataset_flow_id
from ..kafka_sink import message_key
from ..model import NormalizedFlow, SourceType
from ..serialize import check_and_serialize
from .mapping import MappingProfile
from .reader import RecordError, SourceRecord, parse_jsonl_line

# Outcome kinds (first tuple element)
RECORD_ERROR = 0   # (kind, record_number, reject)
CONVERT_REJECT = 1  # (kind, unmapped_keys, reject)
FLOW = 2           # (kind, unmapped_keys, source_flow_id, duplicate_reject, reject, event, provenance, key, flow_id)

BATCH_SIZE = 1000
PARALLEL_MIN_BYTES = 8 * 1024 * 1024
MAX_AUTO_WORKERS = 8


def _json_safe(value: Any, limit: int = 2048) -> Any:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else text[:limit] + "...<truncated>"


@dataclass(slots=True)
class DatasetSpec:
    """Everything a worker needs; sent once to each worker process."""

    profile: MappingProfile
    fmt: str
    allow_other: bool
    assume_timezone: str | None
    sha256: str
    dataset_id: str
    ingestion_id: str
    source_file: str
    contracts_dir: Path | None   # None = no contract validation
    key_mode: str


class DatasetRecordProcessor:
    def __init__(self, spec: DatasetSpec, contract: FlowEventContract | None = None) -> None:
        self.spec = spec
        if contract is None and spec.contracts_dir is not None:
            contract = FlowEventContract(spec.contracts_dir)
        self.contract = contract
        self.csv = spec.fmt == "csv"

    def process(self, item: SourceRecord | RecordError | tuple[int, int, str]) -> tuple:
        if type(item) is tuple:
            item = parse_jsonl_line(*item)
        if isinstance(item, RecordError):
            return (RECORD_ERROR, item.record_number,
                    RejectRecord(item.code, item.message,
                                 {"record_number": item.record_number or None, "line_number": item.line_number},
                                 raw=item.raw))
        spec = self.spec
        location = {"record_number": item.record_number, "line_number": item.line_number}
        unmapped = () if self.csv else spec.profile.unmapped(item.values)
        try:
            conv = spec.profile.convert(item.values, csv=self.csv, allow_other=spec.allow_other,
                                        assume_timezone=spec.assume_timezone)
        except ValidationIssue as issue:
            return (CONVERT_REJECT, unmapped,
                    RejectRecord(issue.code, issue.message, location, issue.field, issue.value,
                                 raw=_json_safe(item.values)))
        duplicate = None
        if conv.source_flow_id is not None:
            duplicate = RejectRecord(ErrorCode.DUPLICATE_RECORD,
                                     f"flow_id {conv.source_flow_id!r} already imported from this dataset",
                                     location, "flow_id", conv.source_flow_id, raw=_json_safe(item.values))
        flow_id = dataset_flow_id(spec.sha256, item.record_number)
        flow = NormalizedFlow(
            flow_id=flow_id, start_time=conv.start_time, duration_ms=conv.duration_ms,
            src_ip=conv.src_ip, src_port=conv.src_port, dst_ip=conv.dst_ip, dst_port=conv.dst_port,
            protocol=conv.protocol, packets=conv.packets, bytes=conv.bytes, tcp_flags=conv.tcp_flags,
            source_type=SourceType.FLOW_DATASET, scenario_label=conv.scenario_label, dataset_id=spec.dataset_id,
        )
        provenance = {
            "flow_id": flow_id,
            "ingestion_id": spec.ingestion_id,
            "source_type": SourceType.FLOW_DATASET.value,
            "source_file": spec.source_file,
            "source_sha256": spec.sha256,
            "record_number": item.record_number,
            "line_number": item.line_number,
            "source_flow_id": conv.source_flow_id,
            "original_source_type": conv.original_source_type,
            "source_dataset_id": conv.source_dataset_id,
            "ip_protocol_number": conv.ip_proto,
            "mapping_profile": spec.profile.name,
            "mapping_profile_version": spec.profile.version,
            "scenario_label_origin": "dataset" if conv.scenario_label else None,
        }
        reject, event, prov = check_and_serialize(flow, provenance, {**location, "flow_id": flow_id}, self.contract)
        key = message_key(spec.key_mode, flow.src_ip, flow.dst_ip, flow.dataset_id)
        return FLOW, unmapped, conv.source_flow_id, duplicate, reject, event, prov, key, flow_id


# ------------------------------------------------------------------ workers
_WORKER: DatasetRecordProcessor | None = None


def _init_worker(spec: DatasetSpec) -> None:
    global _WORKER
    _WORKER = DatasetRecordProcessor(spec)


def _process_batch(items: list) -> list[tuple]:
    process = _WORKER.process
    return [process(item) for item in items]


def available_cpus() -> int:
    """CPUs this process may use (affinity and cgroup v2 quota, e.g. a container limit)."""
    try:
        count = len(os.sched_getaffinity(0))
    except AttributeError:  # pragma: no cover - not Linux
        count = os.cpu_count() or 1
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            count = min(count, max(1, int(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    return max(1, count)


def resolve_workers(requested: int, input_size: int) -> int:
    """``requested`` 0 = automatic: serial for small inputs, otherwise one
    worker per available CPU minus one for the main process."""
    if requested > 0:
        return requested
    if input_size < PARALLEL_MIN_BYTES:
        return 1
    return max(1, min(available_cpus() - 1, MAX_AUTO_WORKERS))


def _batches(items: Iterable, size: int) -> Iterator[list]:
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


def parallel_outcomes(items: Iterable, spec: DatasetSpec, workers: int) -> Iterator[tuple]:
    """Process ``items`` in ``workers`` processes; yield outcomes in input order.

    At most ``4 * workers`` batches are in flight, so memory stays bounded
    and the main process publishes while later records are still being read.
    """
    methods = multiprocessing.get_all_start_methods()
    context = multiprocessing.get_context("forkserver" if "forkserver" in methods else "spawn")
    with ProcessPoolExecutor(workers, mp_context=context, initializer=_init_worker, initargs=(spec,)) as pool:
        pending: deque = deque()
        for batch in _batches(items, BATCH_SIZE):
            pending.append(pool.submit(_process_batch, batch))
            if len(pending) >= 4 * workers:
                yield from pending.popleft().result()
        while pending:
            yield from pending.popleft().result()
