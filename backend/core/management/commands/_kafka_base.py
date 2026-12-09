"""Shared loop of the backend Kafka consumers (consume_flows, consume_detections).

Per poll: every message is decoded and validated on its own. A message that violates the contract is logged with
topic/partition/offset/dataset and skipped; its offset is committed with the batch, so it can never block the
partition or crash the consumer (TC-031, TC-037). The valid messages are stored in one transaction; offsets are
committed only after it succeeded. A transient database failure (connection lost, database restarting) rewinds to
the start of the batch and retries it, so nothing valid is lost. Any other database error for the batch (a value the
database refuses) is retried record by record: the refused record is logged and skipped, the others are stored.
"""
import logging
import os
import signal
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, InterfaceError, OperationalError, close_old_connections, transaction
from kafka import KafkaConsumer
from kafka.errors import KafkaError

from core.contract import ContractError, header

logger = logging.getLogger("netguard.consumer")


class KafkaConsumerCommand(BaseCommand):
    TOPICS: tuple = ()
    GROUP_ID = ""
    DEFAULT_BATCH_SIZE = 500
    BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092").split(",")

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=self.DEFAULT_BATCH_SIZE,
                            help="Maximum number of events processed in one database transaction.")
        parser.add_argument("--auto-offset-reset", choices=["earliest", "latest"], default="earliest",
                            help="Where to start when no committed offset exists.")

    def handle(self, *args, **options):
        self.batch_size = options["batch_size"]
        if self.batch_size < 1:
            raise ValueError("--batch-size must be greater than zero")
        self.running = True
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        self.stats = {"stored": 0, "rejected": 0, "duplicates": 0}
        consumer = KafkaConsumer(
            *self.TOPICS,
            bootstrap_servers=self.BOOTSTRAP_SERVERS,
            group_id=self.GROUP_ID,
            enable_auto_commit=False,
            auto_offset_reset=options["auto_offset_reset"],
            max_poll_records=self.batch_size,
            fetch_max_wait_ms=100,
        )
        logger.info("Consuming Kafka topics %s from %s (group %s, batch %d)", list(self.TOPICS),
                    self.BOOTSTRAP_SERVERS, self.GROUP_ID, self.batch_size)
        try:
            self.consume(consumer)
        except KafkaError:
            logger.exception("Kafka consumer error")
            raise
        finally:
            consumer.close()
            logger.info("Kafka consumer stopped. Totals: %s", self.stats)

    def stop(self, signum, frame):
        logger.info("Shutdown signal received.")
        self.running = False

    # implemented by the commands
    def deserialize_event(self, message):
        """Kafka record -> object to store; raises ContractError for an invalid message."""
        raise NotImplementedError

    def save_batch(self, batch):
        """Store the deserialised objects; returns how many were new."""
        raise NotImplementedError

    def consume(self, consumer: KafkaConsumer):
        while self.running:
            records = consumer.poll(timeout_ms=1000, max_records=self.batch_size)
            if not records:
                continue
            batch = []
            for partition_records in records.values():
                for message in partition_records:
                    try:
                        batch.append(self.deserialize_event(message))
                    except ContractError as ex:
                        self.stats["rejected"] += 1
                        logger.warning("Invalid Kafka message. Topic=%s Partition=%s Offset=%s Dataset=%s "
                                       "Error=%s (rejected, not stored)", message.topic, message.partition, message.offset,
                                       header(message, "netguard-dataset-id"), ex)
            try:
                if batch:
                    self.store(batch)
                consumer.commit()
            except (OperationalError, InterfaceError):
                logger.exception("Database error (database unavailable) while storing a Kafka batch of %d; offsets "
                                 "not committed, the batch will be retried.", len(batch))
                # poll() has already advanced the fetch position, so rewind to the start of the failed batch;
                # otherwise the next successful commit would skip (lose) these records.
                for partition, partition_records in records.items():
                    consumer.seek(partition, partition_records[0].offset)
                close_old_connections()
                time.sleep(2)
            except KafkaError:
                logger.exception("Failed to commit Kafka offsets.")
                raise

    def store(self, batch):
        try:
            with transaction.atomic():
                new = self.save_batch(batch)
        except (OperationalError, InterfaceError):
            raise
        except DatabaseError:
            logger.exception("Batch refused by the database; storing its %d records one by one", len(batch))
            new = 0
            for item in batch:
                try:
                    with transaction.atomic():
                        new += self.save_batch([item])
                except (OperationalError, InterfaceError):
                    raise
                except DatabaseError as ex:
                    self.stats["rejected"] += 1
                    logger.error("Record refused by the database and skipped: %s (%s)", self.describe(item), ex)
        self.stats["stored"] += new
        self.stats["duplicates"] += len(batch) - new

    def describe(self, item):
        return repr(item)[:300]
