"""Kafka publisher for normalised flows (topic ``flows.normalized``).

The message value is the FlowEvent v1 object (exactly the contract fields),
serialised once and shared byte-for-byte with ``flows.jsonl``.

Message key (``--kafka-key``, default ``dataset``):

* ``dataset``      - the dataset ID. Every flow of one import goes to one
  partition, in publication order, so one analysis instance sees the whole
  dataset and its totals/statistics are complete. Different datasets spread
  over the partitions (and therefore over analysis instances).
* ``src_ip``       - the flow's source address (the earlier behaviour). Spreads
  one dataset over all partitions; responses of one server all share a key.
* ``conversation`` - both endpoint addresses in sorted order, so both
  directions between two hosts share a partition.

Provenance that is not part of the contract travels as message headers:
flow ID, ingestion ID, source type, dataset ID and a per-ingestion sequence
number (1-based, gap-free in publication order), so consumers can trace,
order-check and de-duplicate events without the payload changing.
``scenario_label`` is ground truth and is never published.

``confluent-kafka`` is imported lazily, so file-only ingestion works without it.
"""
from __future__ import annotations

import logging
from typing import Any

DEFAULT_TOPIC = "flows.normalized"
DEFAULT_MESSAGE_TIMEOUT_MS = 30_000
DEFAULT_FLUSH_TIMEOUT_S = 60.0

KEY_DATASET = "dataset"
KEY_SRC_IP = "src_ip"
KEY_CONVERSATION = "conversation"
KEY_MODES = (KEY_DATASET, KEY_SRC_IP, KEY_CONVERSATION)
DEFAULT_KEY_MODE = KEY_DATASET

HEADER_FLOW_ID = "netguard-flow-id"
HEADER_INGESTION_ID = "netguard-ingestion-id"
HEADER_SOURCE_TYPE = "netguard-source-type"
HEADER_DATASET_ID = "netguard-dataset-id"
HEADER_SEQUENCE = "netguard-sequence"

_log = logging.getLogger(__name__)


class KafkaUnavailable(RuntimeError):
    """confluent-kafka is not installed or the producer could not be created."""


def message_key(mode: str, src_ip: str, dst_ip: str, dataset_id: str | None) -> str:
    """Kafka message key of one flow for the configured key mode."""
    if mode == KEY_DATASET and dataset_id:
        return dataset_id
    if mode == KEY_CONVERSATION:
        return f"{src_ip}|{dst_ip}" if src_ip <= dst_ip else f"{dst_ip}|{src_ip}"
    return src_ip


class KafkaFlowPublisher:
    """Publishes serialised FlowEvents and accounts for deliveries per ingestion run.

    Usage per ingestion: :meth:`begin` with the run's constant headers,
    :meth:`publish` for each flow, then :meth:`end`, which flushes and returns
    that run's delivery stats.
    """

    def __init__(self, bootstrap_servers: str, topic: str = DEFAULT_TOPIC, *,
                 message_timeout_ms: int = DEFAULT_MESSAGE_TIMEOUT_MS,
                 flush_timeout_s: float = DEFAULT_FLUSH_TIMEOUT_S, producer: Any = None,
                 key_mode: str = DEFAULT_KEY_MODE) -> None:
        if key_mode not in KEY_MODES:
            raise ValueError(f"kafka key mode must be one of {KEY_MODES}")
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self.key_mode = key_mode
        self.flush_timeout_s = flush_timeout_s
        if producer is None:
            try:
                from confluent_kafka import Producer
            except ImportError as exc:  # pragma: no cover - depends on environment
                raise KafkaUnavailable("Kafka publishing needs 'confluent-kafka' (pip install confluent-kafka)") from exc
            try:
                producer = Producer({
                    "bootstrap.servers": bootstrap_servers,
                    "enable.idempotence": True,
                    "acks": "all",
                    "message.timeout.ms": message_timeout_ms,
                    "linger.ms": 20,
                    "batch.size": 1_000_000,
                    "batch.num.messages": 10_000,
                    "compression.type": "lz4",
                    "queue.buffering.max.messages": 500_000,
                    "queue.buffering.max.kbytes": 262_144,
                })
            except Exception as exc:  # KafkaException on bad config
                raise KafkaUnavailable(f"cannot create Kafka producer: {exc}") from exc
        self._producer = producer
        self._static_headers: list[tuple[str, bytes]] = []
        self._reset()

    def _reset(self) -> None:
        self.produced = 0
        self.delivered = 0
        self.failed = 0
        self.errors: list[str] = []

    def _on_delivery(self, err: Any, _msg: Any) -> None:
        if err is None:
            self.delivered += 1
        else:
            self.failed += 1
            if len(self.errors) < 10:
                self.errors.append(str(err))

    def begin(self, static_headers: dict[str, str | None] | None = None) -> None:
        """Start a run; ``static_headers`` are attached to every message of the run."""
        self._reset()
        self._static_headers = [(k, v.encode("utf-8")) for k, v in (static_headers or {}).items() if v is not None]

    def publish(self, key: str, value: str, flow_id: str) -> None:
        """Publish one serialised FlowEvent (``value`` is the JSON text)."""
        headers = [(HEADER_FLOW_ID, flow_id.encode("utf-8")), *self._static_headers,
                   (HEADER_SEQUENCE, str(self.produced + 1).encode("ascii"))]
        payload = value.encode("utf-8")
        key_bytes = key.encode("utf-8")
        while True:
            try:
                self._producer.produce(self.topic, key=key_bytes, value=payload, headers=headers,
                                       on_delivery=self._on_delivery)
                break
            except BufferError:
                # Local queue full: serve delivery callbacks to drain it, then retry.
                self._producer.poll(0.5)
        self.produced += 1
        self._producer.poll(0)

    def end(self) -> dict[str, Any]:
        """Flush outstanding messages and return this run's delivery report."""
        pending = self._producer.flush(self.flush_timeout_s)
        if pending:
            _log.error("%d flow events still undelivered after %.0fs", pending, self.flush_timeout_s)
        return {
            "enabled": True,
            "topic": self.topic,
            "bootstrap_servers": self.bootstrap_servers,
            "key_mode": self.key_mode,
            "produced": self.produced,
            "delivered": self.delivered,
            "failed": self.failed,
            "undelivered": pending,
            "errors": list(self.errors),
            "complete": self.delivered == self.produced and pending == 0,
        }
