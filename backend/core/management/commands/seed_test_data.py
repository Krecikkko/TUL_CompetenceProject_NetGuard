from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from math import floor

from core.models import (
    TimeWindow,
    NetworkFlow,
    Detection,
)

class Command(BaseCommand):
    help = "Generate test network data"

    def handle(self, *args, **options):
        now = timezone.now()

        # Time windows
        def gen_time_window(time_delta_min: int, window_type: TimeWindow.WindowType):
            window, _ = TimeWindow.objects.get_or_create(
                start_timestamp_us=now - timedelta(minutes=time_delta_min),
                duration_us=timedelta(minutes=1, seconds=31, microseconds=3),
                type=window_type,
            )
            return window

        windows: list[TimeWindow] = []

        windows.append(gen_time_window(0, TimeWindow.WindowType.GLOBAL))

        for i, window_type in enumerate(TimeWindow.WindowType):
            windows.append(gen_time_window(i+1, window_type))

        windows.append(gen_time_window(50, TimeWindow.WindowType.SOURCE))

        # Network flows
        for i in range(40):
            i_halved = floor(i / 2)

            NetworkFlow.objects.get_or_create(
                start_timestamp_us=now - timedelta(seconds=6*i),
                source_ip=f"192.168.1.{i_halved + 10}",
                destination_ip=f"10.0.0.{i_halved + 1}",
                source_port=50000 + i_halved,
                destination_port=443,
                protocol="TCP",
                defaults={
                    "duration_us": timedelta(seconds=1, microseconds=2),
                    "packet_count": 100 + i * 10,
                    "byte_count": 5000 + i * 100,
                    "tcp_flags": 18,
                },
            )

        # Detections
        severities = list(Detection.Severity)

        for i, severity in enumerate(severities):
            Detection.objects.create(
                method="TEST",
                rule_id=f"TEST-{i + 1}",
                detected_at_us=now - timedelta(minutes=i),
                type=f"ANOMALY-{i + 1}",
                severity=severity,
                confidence=0.75 + i * 0.05,
                source_ip=f"192.168.1.{1+i}",
                destination_ip=f"10.0.0.{1+i}",
                key_feature_values={
                    "packet_count": 150,
                    "byte_count": 7500,
                },
                explanation=f"Test detection with severity {severity}",
                window=windows[i],
            )

        self.stdout.write(
            self.style.SUCCESS("Test data generated successfully!")
        )
    