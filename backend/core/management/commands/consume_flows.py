import logging
from collections import Counter
from datetime import timedelta

from core.contract import decode, header, parse_time, validate_flow
from core.models import NetworkFlow

from ._kafka_base import KafkaConsumerCommand

logger = logging.getLogger("netguard.consumer")


class Command(KafkaConsumerCommand):
    help = "Consume normalized network flows (FlowEvent v1) from Kafka and save them to the database."

    TOPICS = ("flows.normalized",)
    GROUP_ID = "netguard-flow-consumer"
    DEFAULT_BATCH_SIZE = 2000

    def deserialize_event(self, message):
        event = decode(message.value)
        validate_flow(event)
        # FlowEvent duration is milliseconds; Django DurationField expects a timedelta.
        return NetworkFlow(
            start_timestamp_us=parse_time(event["start_time"], "start_time"),
            duration_us=timedelta(microseconds=round(event["duration_ms"] * 1000)),
            source_ip=event["src_ip"],
            source_port=event["src_port"],
            destination_ip=event["dst_ip"],
            destination_port=event["dst_port"],
            protocol=event["protocol"],
            packet_count=event["packets"],
            byte_count=event["bytes"],
            tcp_flags=event["tcp_flags"],
            flow_id=header(message, "netguard-flow-id"),
            ingestion_id=header(message, "netguard-ingestion-id"),
            dataset_id=header(message, "netguard-dataset-id"),
        )

    def save_batch(self, batch):
        # A redelivered message of the same ingestion (same flow id) is ignored (unique constraint).
        NetworkFlow.objects.bulk_create(batch, batch_size=self.batch_size, ignore_conflicts=True)
        datasets = Counter(f.dataset_id for f in batch)
        logger.info("Saved %d network flows (datasets %s).", len(batch), dict(datasets))
        return len(batch)

    def describe(self, item):
        return f"flow {item.flow_id} dataset {item.dataset_id} {item.source_ip} -> {item.destination_ip}"
