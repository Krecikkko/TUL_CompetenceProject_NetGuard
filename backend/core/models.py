from django.db import models

class NetworkFlow(models.Model):
    id = models.BigAutoField(primary_key=True)
    start_timestamp_us = models.DateTimeField()
    duration_us = models.DurationField()

    source_ip = models.GenericIPAddressField()
    destination_ip = models.GenericIPAddressField()

    # null for protocols without ports (ICMP, ICMPV6, OTHER), as in FlowEvent v1
    source_port = models.PositiveIntegerField(null=True, blank=True)
    destination_port = models.PositiveIntegerField(null=True, blank=True)

    protocol = models.CharField(max_length=10)

    packet_count = models.PositiveBigIntegerField()
    byte_count = models.PositiveBigIntegerField()

    # null for non-TCP flows, as in FlowEvent v1
    tcp_flags = models.PositiveSmallIntegerField(null=True, blank=True)

    # Provenance from the importer's Kafka headers (netguard-flow-id, -ingestion-id, -dataset-id), F15. A flow is
    # stored once per ingestion: a redelivered message of the same ingestion is ignored.
    flow_id = models.CharField(max_length=64, null=True, blank=True)
    ingestion_id = models.CharField(max_length=64, null=True, blank=True)
    dataset_id = models.CharField(max_length=128, null=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ingestion_id", "flow_id"], name="unique_flow_per_ingestion"),
        ]
        indexes = [
            models.Index(fields=["start_timestamp_us"], name="flow_start_idx"),
            models.Index(fields=["source_ip", "start_timestamp_us"], name="flow_source_start_idx"),
        ]

    def __str__(self):
        return (
            f"FL{self.id}[{self.start_timestamp_us.now().isoformat()}] "
            f"{self.source_ip}:{self.source_port} -> "
            f"{self.destination_ip}:{self.destination_port} "
            f"({self.protocol})"
        )

class TimeWindow(models.Model):
    class WindowType(models.IntegerChoices):
        GLOBAL = 0, "GLOBAL"
        SOURCE = 1, "SOURCE"
        DESTIN = 2, "DESTIN"
        SO1DE1 = 3, "SO1DE1"

    # core fields
    id = models.BigAutoField(primary_key=True)
    start_timestamp_us = models.DateTimeField()
    duration_us = models.DurationField()

    type = models.PositiveSmallIntegerField(
        choices=WindowType.choices,
        default=WindowType.GLOBAL
    )

    def __str__(self):
        return (
            f"TW{self.id}[{self.start_timestamp_us.now().isoformat()} -> "
            f"{(self.start_timestamp_us + self.duration_us).now().isoformat()}] "
            f"{self.get_type_display()}"
        )

class Detection(models.Model):
    class Severity(models.TextChoices):
        LOW = "LOW", "LOW"
        MEDIUM = "MEDIUM", "MEDIUM"
        HIGH = "HIGH", "HIGH"
        CRITICAL = "CRITICAL", "CRITICAL"

    # core fields
    id = models.BigAutoField(primary_key=True)

    # Widths follow DetectionEvent v1: method enum (longest STATISTICAL),
    # rule_id maxLength 128, type enum (longest ABNORMAL_CONNECTION_PATTERN).
    method = models.CharField(max_length=16)
    rule_id = models.CharField(max_length=128)

    detected_at_us = models.DateTimeField()

    type = models.CharField(max_length=32)
    severity = models.CharField(
        max_length=8,
        choices=Severity.choices,
    )

    confidence = models.FloatField()

    source_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
    )

    destination_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
    )

    key_feature_values = models.JSONField()
    explanation = models.TextField()

    window = models.ForeignKey(
        TimeWindow,
        on_delete=models.CASCADE,
        related_name="detection",
    )

    # Provenance from the analysis' Kafka headers (F15): deterministic detection id (a redelivered or reprocessed
    # detection is stored once), the dataset and ingestion of the analysed flows and the flow that raised it.
    event_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    dataset_id = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    ingestion_id = models.CharField(max_length=64, null=True, blank=True)
    trigger_flow_id = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["detected_at_us"], name="detection_time_idx")]

    def __str__(self):
        return f"DE{self.id}[{self.type}: {self.severity}] -> TW{self.window_id}"


class AnalysisConfiguration(models.Model):
    """Detector configuration the analysis service ran with (F10). The analysis publishes it at every start (topic
    analysis.config); every start is kept, the newest one is the configuration in effect."""
    id = models.BigAutoField(primary_key=True)
    published_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    service_ip = models.GenericIPAddressField(null=True, blank=True)
    parameters = models.JSONField()

    def __str__(self):
        return f"CFG{self.id}[{self.published_at.isoformat()}] serviceIp={self.service_ip}"
