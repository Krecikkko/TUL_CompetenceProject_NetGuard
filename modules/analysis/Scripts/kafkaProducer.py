import json
import logging
from confluent_kafka import Producer, KafkaException
from dataclasses import asdict
from typing import Any, cast
import AlertData

log = logging.getLogger("netguard.analysis")


class AlertProducer:

    def __init__(self, bootstrap_servers: str, topic: str):
        self.topic = topic

        self.producer = Producer({
            "bootstrap.servers": bootstrap_servers,
            "linger.ms": 5,
            "batch.num.messages": 10000,
            "compression.type": "lz4"
        })

    @staticmethod
    def delivery_report(err, msg):
        if err is not None:
            log.error("Alert delivery failed: %s", err)

    def produceAlert(self, alert: AlertData.AlertData, headers: dict[str, str] | None = None, topic: str | None = None,
                     key: str | None = None):
        """Publish one DetectionEvent v1 (payload = the contract fields only; provenance travels in headers)."""
        data = json.dumps(asdict(cast(Any, alert))) if not isinstance(alert, (dict, str)) else \
            (alert if isinstance(alert, str) else json.dumps(alert))
        hdrs = [(k, v.encode("utf-8")) for k, v in (headers or {}).items() if v is not None]

        while True:
            try:
                self.producer.produce(
                    topic=topic or self.topic,
                    value=data.encode("utf-8"),
                    key=key.encode("utf-8") if key else None,
                    headers=hdrs,
                    callback=self.delivery_report
                )

                break

            except BufferError:
                # Local producer queue is full.
                # Wait for some messages to be delivered.
                self.producer.poll(0.1)

        # Handle delivery callbacks without blocking.
        self.producer.poll(0)

    def flush(self):
        remaining = self.producer.flush(timeout=10)

        if remaining > 0:
            log.warning("%d alerts were not delivered.", remaining)
