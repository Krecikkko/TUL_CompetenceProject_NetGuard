from datetime import datetime

from django.db.models import DateTimeField, ExpressionWrapper, F, Q
from django.db.models.aggregates import Count, Sum
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET
from django.shortcuts import get_object_or_404

from .models import Detection, NetworkFlow, TimeWindow
from .serializers import DetectionSerializer, NetworkFlowSerializer, TimeWindowSerializer


@require_GET
def health_check(request):
    return JsonResponse({
        "status": "ok",
        "service": "netguard-backend",
    })

# FLOWS

@require_GET
def flows(request, pk=None):
    if pk is not None:
        flow = get_object_or_404(NetworkFlow, pk=pk)
        serializer = NetworkFlowSerializer(flow)

        return JsonResponse(serializer.data)

    # multiple
    flows = NetworkFlow.objects.all()
    serializer = NetworkFlowSerializer(flows, many=True)

    return JsonResponse({
        "count": flows.count(),
        "results": serializer.data,
    })

@require_GET
def flow_windows(request, pk):
    flow = get_object_or_404(NetworkFlow, pk=pk)
    flow_end = flow.start_timestamp_us + flow.duration_us
    windows = (
        TimeWindow.objects
        .annotate(
            window_end_timestamp_us=ExpressionWrapper(
                F("start_timestamp_us") + F("duration_us"),
                output_field=DateTimeField(),
            )
        )
        .filter(
            start_timestamp_us__lte=flow.start_timestamp_us,
            window_end_timestamp_us__gte=flow_end,
        )
        .filter(
            Q(type=TimeWindow.WindowType.GLOBAL)
            | Q(
                type=TimeWindow.WindowType.SOURCE,
                detection__source_ip=flow.source_ip,
            )
            | Q(
                type=TimeWindow.WindowType.DESTIN,
                detection__destination_ip=flow.destination_ip,
            )
            | Q(
                type=TimeWindow.WindowType.SO1DE1,
                detection__source_ip=flow.source_ip,
                detection__destination_ip=flow.destination_ip,
            )
        )
        .distinct()
    )
    serializer = TimeWindowSerializer(windows, many=True)

    return JsonResponse({
        "count": windows.count(),
        "results": serializer.data,
    })

# WINDOWS

@require_GET
def windows(request, pk=None):
    if pk is not None:
        window = get_object_or_404(TimeWindow, pk=pk)
        serializer = TimeWindowSerializer(window)

        return JsonResponse(serializer.data)

    # multiple
    windows = TimeWindow.objects.all()
    serializer = TimeWindowSerializer(windows, many=True)

    return JsonResponse({
        "count": windows.count(),
        "results": serializer.data,
    })

@require_GET
def window_flows(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)
    flows = _flows_for_window(window)
    serializer = NetworkFlowSerializer(flows, many=True)

    return JsonResponse({
        "count": flows.count(),
        "results": serializer.data,
    })


def _flows_for_window(window: TimeWindow):
    window_end = window.start_timestamp_us + window.duration_us
    flows = (
        NetworkFlow.objects
        .filter(start_timestamp_us__range=(window.start_timestamp_us, window_end))
        .annotate(
            end_timestamp_us=ExpressionWrapper(
                F("start_timestamp_us") + F("duration_us"),
                output_field=DateTimeField(),
            )
        )
        .filter(end_timestamp_us__range=(window.start_timestamp_us, window_end))
    )

    if window.type == TimeWindow.WindowType.GLOBAL:
        return flows

    detection_addresses = window.detection.values_list(
        "source_ip",
        "destination_ip",
    )
    matching_addresses = Q()

    for source_ip, destination_ip in detection_addresses:
        if window.type == TimeWindow.WindowType.SOURCE and source_ip is not None:
            matching_addresses |= Q(source_ip=source_ip)
        elif window.type == TimeWindow.WindowType.DESTIN and destination_ip is not None:
            matching_addresses |= Q(destination_ip=destination_ip)
        elif (
            window.type == TimeWindow.WindowType.SO1DE1
            and source_ip is not None
            and destination_ip is not None
        ):
            matching_addresses |= Q(
                source_ip=source_ip,
                destination_ip=destination_ip,
            )

    if not matching_addresses:
        return flows.none()

    return flows.filter(matching_addresses)


@require_GET
def window_statistics(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)

    flows = _flows_for_window(window)
    stats = flows.aggregate(
        total_network_flows=Count("id"),
        total_packets=Sum("packet_count"),
        total_bytes=Sum("byte_count"),
    )

    duration_seconds = window.duration_us.total_seconds()

    if duration_seconds > 0:
        packets_per_second = (
            (stats["total_packets"] or 0) / duration_seconds
        )

        bytes_per_second = (
            (stats["total_bytes"] or 0) / duration_seconds
        )
    else:
        packets_per_second = 0
        bytes_per_second = 0

    active_connections = (
        flows.values(
            "source_ip",
            "source_port",
            "destination_ip",
            "destination_port",
            "protocol",
        ).distinct().count()
    )

    return JsonResponse({
        "total_network_flows": stats["total_network_flows"],
        "packets_per_second": packets_per_second,
        "bytes_per_second": bytes_per_second,
        "active_connections": active_connections
    })

@require_GET
def window_detection(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)
    serializer = DetectionSerializer(window.detection, many=True)

    if len(serializer.data) == 0:
        raise Http404("Window doesn't have a detection")

    return JsonResponse(serializer.data[0], safe=False)

# DETECTIONS

@require_GET
def detections(request, pk=None):
    if pk is not None:
        detection = get_object_or_404(Detection, pk=pk)
        serializer = DetectionSerializer(detection)

        return JsonResponse(serializer.data)

    # multiple
    detections = Detection.objects.all()

    #filters
    start = request.GET.get("start_timestamp_us")
    end = request.GET.get("end_timestamp_us")

    if start:
        try:
            timestamp = datetime.fromisoformat(start)
        except ValueError:
            return JsonResponse(
                {"error": "Invalid start_timestamp_us"},
                status=400,
            )

        detections = detections.filter(detected_at_us__gte=timestamp)

    if end:
        try:
            timestamp = datetime.fromisoformat(end)

        except ValueError:
            return JsonResponse(
                {"error": "Invalid end_timestamp_us"},
                status=400,
            )

        detections = detections.filter(detected_at_us__lte=timestamp)

    filters = [
        "type",
        "severity",
        "source_ip",
        "destination_ip"
    ]

    for filter in filters:
        value = request.GET.get(filter)

        if value:
            detections = detections.filter(**{filter: value})

    # serializer & return
    serializer = DetectionSerializer(
        detections,
        many=True,
    )

    return JsonResponse({
        "count": detections.count(),
        "results": serializer.data,
    })

@require_GET
def detection_window(request, pk):
    detection = get_object_or_404(Detection, pk=pk)
    serializer = TimeWindowSerializer(detection.window)

    return JsonResponse(serializer.data)
