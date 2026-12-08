from collections.abc import Sequence
from confluent_kafka import Consumer, KafkaException, Message, TopicPartition
from typing import Protocol
import Decoder
from WebData import WebRecordData


class CommittableMessage(Protocol):
    def topic(self) -> str: ...

    def partition(self) -> int: ...

    def offset(self) -> int: ...


class FlowReceiver:

    def __init__(self, bootstrap_servers="127.0.0.1:9094",
                 group_id="netguard-analysis",
                 topic="flows.normalized"):

        config = {
            "bootstrap.servers": bootstrap_servers,
            "group.id": group_id,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False
        }

        self.consumer = Consumer(config)
        self.consumer.subscribe([topic])

    def receive_batch(
        self, max_messages: int = 10, timeout: float = 1.0
    ) -> list[tuple[Message, WebRecordData]]:
        messages = self.consumer.consume(
            num_messages=max_messages,
            timeout=timeout
        )
        decoded_messages = []

        for msg in messages:
            if msg is None:
                continue
            if msg.error():
                raise KafkaException(msg.error())

            decoded_messages.append((msg, Decoder.decode_message(msg)))

        return decoded_messages

    def commit_batch(self, messages: Sequence[CommittableMessage]) -> None:
        offsets_by_partition: dict[tuple[str, int], int] = {}
        for msg in messages:
            key = (msg.topic(), msg.partition())
            offsets_by_partition[key] = msg.offset() + 1

        offsets = [
            TopicPartition(topic, partition, offset)
            for (topic, partition), offset in offsets_by_partition.items()
        ]
        if not offsets:
            return

        committed_offsets = self.consumer.commit(
            offsets=offsets,
            asynchronous=False
        )
        for committed_offset in committed_offsets:
            if committed_offset.error is not None:
                raise KafkaException(committed_offset.error)

    def close(self):
        self.consumer.close()