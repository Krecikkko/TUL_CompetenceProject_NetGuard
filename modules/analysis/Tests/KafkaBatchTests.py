from pathlib import Path
import sys
from unittest import TestCase, mock

from confluent_kafka import TopicPartition

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))

import kafkaReciever


class FakeMessage:
    def __init__(self, partition: int, offset: int) -> None:
        self._partition = partition
        self._offset = offset

    def error(self) -> None:
        return None

    def topic(self) -> str:
        return "flows.normalized"

    def partition(self) -> int:
        return self._partition

    def offset(self) -> int:
        return self._offset


class FakeConsumer:
    def __init__(self, messages: list[FakeMessage]) -> None:
        self.messages = messages
        self.commit_result: list[TopicPartition] = []

    def subscribe(self, topics: list[str]) -> None:
        pass

    def consume(self, num_messages: int, timeout: float) -> list[FakeMessage]:
        return self.messages[:num_messages]

    def commit(
        self, offsets: list[TopicPartition], asynchronous: bool
    ) -> list[TopicPartition]:
        self.committed_offsets = offsets
        self.asynchronous = asynchronous
        return self.commit_result


class TestKafkaBatching(TestCase):
    def test_receive_batch_consumes_and_decodes_messages(self) -> None:
        message = FakeMessage(partition=0, offset=4)
        consumer = FakeConsumer([message])
        flow = object()

        with mock.patch.object(kafkaReciever, "Consumer", return_value=consumer), \
                mock.patch.object(kafkaReciever.Decoder, "decode_message", return_value=flow):
            receiver = kafkaReciever.FlowReceiver()
            received = receiver.receive_batch(max_messages=25, timeout=0.5)

        self.assertEqual(received, [(message, flow)])

    def test_commit_batch_commits_highest_next_offset_per_partition(self) -> None:
        messages = [
            FakeMessage(partition=0, offset=4),
            FakeMessage(partition=1, offset=8),
            FakeMessage(partition=0, offset=5),
        ]
        consumer = FakeConsumer(messages)

        with mock.patch.object(kafkaReciever, "Consumer", return_value=consumer):
            receiver = kafkaReciever.FlowReceiver()
            receiver.commit_batch(messages)

        committed = {
            (offset.topic, offset.partition): offset.offset
            for offset in consumer.committed_offsets
        }
        self.assertEqual(committed, {
            ("flows.normalized", 0): 6,
            ("flows.normalized", 1): 9,
        })
        self.assertFalse(consumer.asynchronous)

    def test_commit_batch_skips_empty_batches(self) -> None:
        consumer = FakeConsumer([])

        with mock.patch.object(kafkaReciever, "Consumer", return_value=consumer):
            receiver = kafkaReciever.FlowReceiver()
            receiver.commit_batch([])

        self.assertFalse(hasattr(consumer, "committed_offsets"))
