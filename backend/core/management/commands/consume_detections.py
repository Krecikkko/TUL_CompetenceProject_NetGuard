import logging
from datetime import timedelta

from core.contract import ContractError, decode, header, parse_time, validate_detection
from core.models import AnalysisConfiguration, Detection, TimeWindow

from ._kafka_base import KafkaConsumerCommand

logger = logging.getLogger("netguard.consumer")
CONFIG_TOPIC = "analysis.config"


class Command(KafkaConsumerCommand):
    help = ("Consume detections (DetectionEvent v1) and the analysis configuration from Kafka and persist them "
            "with their time windows.")

    TOPICS = ("detections.created", CONFIG_TOPIC)
    GROUP_ID = "netguard-detection-consumer"
    DEFAULT_BATCH_SIZE = 500

    def deserialize_event(self, message):
        event = decode(message.value)
        if message.topic == CONFIG_TOPIC:
            if type(event) is not dict or type(event.get("configuration")) is not dict:
                raise ContractError("analysis configuration must be an object with 'configuration'")
            cfg = event["configuration"]
            ip = cfg.get("serviceIp")
            return {"config": True, "published_at": parse_time(event.get("published_at"), "published_at"),
                    "service_ip": ip if isinstance(ip, str) else None, "parameters": cfg}
        validate_detection(event)
        return {
            "method": event["method"],
            "rule_id": event["rule_id"],
            "detected_at_us": parse_time(event["timestamp"], "timestamp"),
            "type": event["type"],
            "severity": event["severity"],
            "confidence": event["confidence"],
            "source_ip": event["src_ip"],
            "destination_ip": event["dst_ip"],
            "key_feature_values": {feature["name"]: feature["value"] for feature in event["features"]},
            "explanation": event["explanation"],
            "window_start": parse_time(event["window_start"], "window_start"),
            "duration": timedelta(seconds=event["duration_seconds"]),
            "event_id": header(message, "netguard-detection-id"),
            "dataset_id": header(message, "netguard-dataset-id"),
            "ingestion_id": header(message, "netguard-ingestion-id"),
            "trigger_flow_id": header(message, "netguard-trigger-flow-id"),
        }

    @staticmethod
    def window_type(event):
        # Abnormal Connection Pattern is a window-level detection (all hosts); its addresses are an example flow.
        if event["type"] == "ABNORMAL_CONNECTION_PATTERN":
            return TimeWindow.WindowType.GLOBAL
        if event["source_ip"] is None and event["destination_ip"] is None:
            return TimeWindow.WindowType.GLOBAL
        if event["source_ip"] is None:
            return TimeWindow.WindowType.DESTIN
        if event["destination_ip"] is None:
            return TimeWindow.WindowType.SOURCE
        return TimeWindow.WindowType.SO1DE1

    def save_batch(self, batch):
        new = 0
        for cfg in (e for e in batch if e.get("config")):
            row = AnalysisConfiguration.objects.create(published_at=cfg["published_at"], service_ip=cfg["service_ip"],
                                                       parameters=cfg["parameters"])
            logger.info("Saved analysis configuration %s: serviceIp=%s", row.id, row.service_ip)
            new += 1
        events = [e for e in batch if not e.get("config")]
        # A detection redelivered or reprocessed after a restart carries the same id: store it once.
        ids = {e["event_id"] for e in events if e["event_id"]}
        known = set(Detection.objects.filter(event_id__in=ids).values_list("event_id", flat=True)) if ids else set()
        fresh, seen = [], set()
        for e in events:
            if e["event_id"] and (e["event_id"] in known or e["event_id"] in seen):
                continue
            seen.add(e["event_id"])
            fresh.append(e)
        if not fresh:
            return new
        windows = TimeWindow.objects.bulk_create([
            TimeWindow(start_timestamp_us=e["window_start"], duration_us=e["duration"], type=self.window_type(e))
            for e in fresh])
        fields = ("method", "rule_id", "detected_at_us", "type", "severity", "confidence", "source_ip",
                  "destination_ip", "key_feature_values", "explanation", "event_id", "dataset_id", "ingestion_id",
                  "trigger_flow_id")
        Detection.objects.bulk_create([Detection(window=w, **{f: e[f] for f in fields}) for e, w in zip(fresh, windows)],
                                      ignore_conflicts=True)
        for e, w in zip(fresh, windows):
            logger.info("Saved detection. Rule=%s Type=%s Method=%s Severity=%s %s -> %s Window=%s Dataset=%s Id=%s "
                        "TriggerFlow=%s", e["rule_id"], e["type"], e["method"], e["severity"], e["source_ip"],
                        e["destination_ip"], w.id, e["dataset_id"], e["event_id"], e["trigger_flow_id"])
        logger.info("Saved %d detections.", len(fresh))
        return new + len(fresh)

    def describe(self, item):
        return f"detection {item.get('event_id')} {item.get('rule_id')} dataset {item.get('dataset_id')}"
