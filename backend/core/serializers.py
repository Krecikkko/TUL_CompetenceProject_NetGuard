from rest_framework import serializers
from .models import AnalysisConfiguration, TimeWindow, NetworkFlow, Detection


class PageSerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=5000, default=500)
    offset = serializers.IntegerField(min_value=0, max_value=10_000_000, default=0)


class FlowFilterSerializer(serializers.Serializer):
    start_timestamp_us = serializers.DateTimeField(required=False)
    end_timestamp_us = serializers.DateTimeField(required=False)
    source_ip = serializers.IPAddressField(required=False)
    destination_ip = serializers.IPAddressField(required=False)
    protocol = serializers.ChoiceField(choices=["TCP", "UDP", "ICMP", "ICMPV6", "OTHER"], required=False)
    dataset_id = serializers.CharField(max_length=128, required=False)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=1024, trim_whitespace=False)


class DetectionFilterSerializer(serializers.Serializer):
    start_timestamp_us = serializers.DateTimeField(required=False)
    end_timestamp_us = serializers.DateTimeField(required=False)
    type = serializers.CharField(max_length=32, required=False)
    severity = serializers.ChoiceField(
        choices=Detection.Severity.choices,
        required=False,
    )
    source_ip = serializers.IPAddressField(required=False)
    destination_ip = serializers.IPAddressField(required=False)
    method = serializers.ChoiceField(choices=["RULE", "STATISTICAL", "ML"], required=False)
    dataset_id = serializers.CharField(max_length=128, required=False)

    def validate(self, attrs):
        start = attrs.get("start_timestamp_us")
        end = attrs.get("end_timestamp_us")
        if start is not None and end is not None and start > end:
            raise serializers.ValidationError(
                {"end_timestamp_us": "Must be on or after start_timestamp_us."}
            )
        return attrs


class NetworkFlowSerializer(serializers.ModelSerializer):
    tcp_flags = serializers.SerializerMethodField()

    class Meta:
        model = NetworkFlow
        fields = "__all__"

    def get_tcp_flags(self, obj):
        if obj.tcp_flags is None:
            return None

        flags = {
            "CWR": 128,
            "ECE": 64,
            "URG": 32,
            "ACK": 16,
            "PSH": 8,
            "RST": 4,
            "SYN": 2,
            "FIN": 1,
        }

        return {
            name: bool(obj.tcp_flags & mask)
            for name, mask in flags.items()
        }

class TimeWindowSerializer(serializers.ModelSerializer):
    type = serializers.CharField(source="get_type_display")

    class Meta:
        model = TimeWindow
        fields = [
            "id",
            "start_timestamp_us",
            "duration_us",
            "type",
        ]


class DetectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Detection
        fields = "__all__"



class AnalysisConfigurationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnalysisConfiguration
        fields = "__all__"
