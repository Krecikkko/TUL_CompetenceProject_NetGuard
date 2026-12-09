from AlertCrafter import *   # first: its star import also exports names such as time() and datetime
from kafkaReciever import FlowReceiver, header
from FlowHandler import FlowProcessor
from kafkaProducer import AlertProducer

import json
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

# 127.0.0.1:9094 is the broker's host-side listener; inside the compose
# network use KAFKA_BOOTSTRAP_SERVERS=kafka:9092.
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9094")
BATCH_SIZE = int(os.getenv("NETGUARD_ANALYSIS_BATCH", "2000"))
STATS_INTERVAL_S = 10
DETECTION_NAMESPACE = uuid.UUID("0b6c5f6e-3d1a-4c55-9a51-7e2f3c1d9b44")

logging.basicConfig(level=os.getenv("NETGUARD_LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("netguard.analysis")


class Dataset:
    """Detection state of one dataset (Kafka header netguard-dataset-id): independent imports never share windows,
    statistics or alert deduplication (issue #9). Flows without the header share the dataset '-'."""

    def __init__(self, dataset_id: str):
        self.id = dataset_id
        self.processor = FlowProcessor()
        self.crafter = AlertCrafterLogic()
        self.processor.SetAlertCrafter(self.crafter)
        self.ingestions: set[str] = set()
        self.latest = None  # newest event time (flow start) seen in this dataset
        self.flows = 0
        self.detections = 0
        self.last_seen = time.monotonic()


# A new import that starts more than the longest window before a dataset's newest event is treated as a replay.
REPLAY_GAP = timedelta(seconds=60)


def late_trigger(trigger, alert):
    """"1" if the flow that raised the detection had ended before the detection's window began: a late flow (e.g. from
    a second importer of the same dataset that is behind in event time), counted in the window open when it arrived."""
    if trigger is None:
        return None
    try:
        end = TimeUtils.parse(trigger.start_time) + timedelta(milliseconds=trigger.duration_ms)
        return "1" if end < TimeUtils.parse(alert.window_start) else "0"
    except (TypeError, ValueError):
        return None


def detection_id(dataset: str, alert) -> str:
    """Deterministic id of a detection: the same detection of the same dataset (e.g. reprocessed after a restart)
    gets the same id, so the backend stores it once."""
    key = "|".join(str(x) for x in (dataset, alert.type, alert.rule_id, alert.method, alert.severity, alert.src_ip,
                                     alert.dst_ip, alert.window_start, alert.duration_seconds))
    return str(uuid.uuid5(DETECTION_NAMESPACE, key))


def main():

    # Initialize Kafka receiver
    flow_receiver = FlowReceiver(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        group_id="netguard-analysis",
        topic="flows.normalized"
    )

    # Initialize Kafka producer
    alert_producer = AlertProducer(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        topic="detections.created"
    )

    # F10: publish the configuration in effect; the backend stores it (history of configurations).
    active = Config.active()
    alert_producer.produceAlert(json.dumps({"published_at": TimeUtils.to_string(datetime.now(timezone.utc)),
                                            "configuration": active}), topic="analysis.config", key="analysis")
    alert_producer.flush()
    log.info("NetGuard Detection Engine started: serviceIp=%s batch=%d configuration=%s",
             Config.serviceIp, BATCH_SIZE, json.dumps(active))

    datasets: dict[str, Dataset] = {}
    processed = rejected = published = 0
    window_t, window_flows = time.monotonic(), 0

    try:
        while True:

            # Receive a batch of network flows
            messages = flow_receiver.receive_batch(max_messages=BATCH_SIZE, timeout=0.2)
            rejected_now = flow_receiver.rejected
            rejected += len(rejected_now)

            for message, flow in messages:
                dataset_id = header(message, "netguard-dataset-id") or "-"
                ds = datasets.get(dataset_id)
                if ds is None:
                    ds = datasets[dataset_id] = Dataset(dataset_id)
                    log.info("Dataset %s: first flow (partition %s offset %s ingestion %s)", dataset_id,
                             message.partition(), message.offset(), header(message, "netguard-ingestion-id"))
                ingestion = header(message, "netguard-ingestion-id")
                start = TimeUtils.parse(flow.start_time)
                if ingestion and ingestion not in ds.ingestions:
                    # A new import of the dataset that begins long before the dataset's newest event is a replay of
                    # earlier data (issue #12): it starts from a fresh analysis state, so it gives the same alerts as
                    # the first import (their detection ids are equal, so the backend stores them once). Concurrent
                    # importers of one dataset differ by seconds and keep the shared state.
                    if ds.latest is not None and start < ds.latest - REPLAY_GAP:
                        log.info("Dataset %s: import %s starts %.0f s before the newest event: replay, analysis state "
                                 "of the dataset reset", dataset_id, ingestion, (ds.latest - start).total_seconds())
                        old = ds
                        ds = datasets[dataset_id] = Dataset(dataset_id)
                        ds.flows, ds.detections = old.flows, old.detections
                    if len(ds.ingestions) < 64:
                        ds.ingestions.add(ingestion)
                if ds.latest is None or start > ds.latest:
                    ds.latest = start
                flow.flow_id = header(message, "netguard-flow-id")
                flow.ingestion_id = ingestion
                ds.flows += 1
                ds.last_seen = time.monotonic()
                # Classify flow
                ds.processor.ClassifyFlow(flow)
                # Kafka timestamp of the input that completed the evidence (latency measurement, NFR02)
                ts_type, accepted_ms = message.timestamp()

                # Publish alert if generated
                if ds.crafter.alertQueue:
                    alertsToSend = ds.crafter.alertQueue.copy()
                    ds.crafter.alertQueue.clear()
                    for alert in alertsToSend:
                        trigger = getattr(alert, "trigger_flow", None)
                        did = detection_id(dataset_id, alert)
                        alert_producer.produceAlert(alert, headers={
                            "netguard-detection-id": did,
                            "netguard-dataset-id": dataset_id,
                            "netguard-ingestion-id": getattr(trigger, "ingestion_id", None),
                            "netguard-trigger-flow-id": getattr(trigger, "flow_id", None),
                            "netguard-trigger-flow-start": getattr(trigger, "start_time", None),
                            "netguard-trigger-late": late_trigger(trigger, alert),
                            "netguard-input-accepted-ms": str(accepted_ms) if accepted_ms and accepted_ms > 0 else None,
                        })
                        ds.detections += 1
                        published += 1
                        log.info("Detection %s dataset=%s type=%s rule=%s method=%s severity=%s %s -> %s window=%s+%ss "
                                 "trigger_flow=%s", did, dataset_id, alert.type, alert.rule_id, alert.method,
                                 alert.severity, alert.src_ip, alert.dst_ip, alert.window_start,
                                 alert.duration_seconds, getattr(trigger, "flow_id", None))

            # Commit offsets only after every flow in the batch was processed (invalid messages included: they are
            # logged and skipped, never retried).
            flow_receiver.commit_batch([m for m, _ in messages] + [m for m, _ in rejected_now])
            processed += len(messages)
            window_flows += len(messages)

            now = time.monotonic()
            if now - window_t >= STATS_INTERVAL_S:
                if window_flows or rejected_now:
                    log.info("Processed %d flows in %.0f s (%.0f flows/s); total %d flows, %d invalid skipped, "
                             "%d detections; %d active datasets", window_flows, now - window_t,
                             window_flows / (now - window_t), processed, rejected, published, len(datasets))
                for k in [k for k, d in datasets.items() if now - d.last_seen > Config.DatasetIdleSeconds]:
                    d = datasets.pop(k)
                    log.info("Dataset %s idle: state released after %d flows, %d detections", k, d.flows, d.detections)
                window_t, window_flows = now, 0

    except KeyboardInterrupt:
        log.info("Stopping NetGuard Detection Engine...")

    finally:
        alert_producer.flush()
        flow_receiver.close()

        log.info("NetGuard Detection Engine stopped.")


if __name__ == "__main__":
    main()
