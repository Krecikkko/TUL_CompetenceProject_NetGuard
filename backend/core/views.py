from datetime import timedelta

from django.contrib.auth import authenticate, login, logout
from django.db.models import DateTimeField, ExpressionWrapper, F, Q
from django.db.models.aggregates import Count, Sum
from django.http import Http404, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from rest_framework.decorators import (
    api_view,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import AnalysisConfiguration, Detection, NetworkFlow, TimeWindow
from .serializers import (
    AnalysisConfigurationSerializer,
    DetectionFilterSerializer,
    DetectionSerializer,
    FlowFilterSerializer,
    LoginSerializer,
    NetworkFlowSerializer,
    PageSerializer,
    TimeWindowSerializer,
)
from .throttles import LoginRateThrottle

# Collections are bounded (F11, NFR06): ?limit= (default 500, at most 5000) and ?offset=, newest first. "count" is the
# number of all matching rows, "results" the requested page.
SYN = 2
SYN_FLAG_VALUES = [v for v in range(256) if v & SYN]


def _page(request, queryset, serializer_class):
    page = PageSerializer(data={k: v for k, v in request.query_params.items() if k in ("limit", "offset")})
    page.is_valid(raise_exception=True)
    limit, offset = page.validated_data["limit"], page.validated_data["offset"]
    rows = queryset[offset:offset + limit]
    return JsonResponse({
        "count": queryset.count(),
        "results": serializer_class(rows, many=True).data,
    })


def _reject_unknown(request, serializer):
    unknown = set(request.query_params) - set(serializer.fields) - {"limit", "offset"}
    if unknown:
        return Response({"detail": f"Unknown filter: {', '.join(sorted(unknown))}."}, status=400)
    return None


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response({
        "status": "ok",
        "service": "netguard-backend",
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def csrf_token(request):
    return Response({"csrfToken": get_token(request)})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def login_view(request):
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    user = authenticate(
        request,
        username=serializer.validated_data["username"],
        password=serializer.validated_data["password"],
    )
    if user is None:
        return Response({"detail": "Invalid username or password."}, status=401)

    login(request, user)
    return Response({
        "username": user.get_username(),
        "is_staff": user.is_staff,
    })


# DRF exempts API views from Django's CSRF middleware by default.
login_view.csrf_exempt = False


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_user(request):
    return Response({
        "username": request.user.get_username(),
        "is_staff": request.user.is_staff,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_view(request):
    logout(request)
    return Response({"detail": "Logged out."})


# FLOWS

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def flows(request, pk=None):
    if pk is not None:
        flow = get_object_or_404(NetworkFlow, pk=pk)
        serializer = NetworkFlowSerializer(flow)

        return JsonResponse(serializer.data)

    # multiple: bounded page, newest first, optional filters
    filters = FlowFilterSerializer(data=request.query_params)
    error = _reject_unknown(request, filters)
    if error:
        return error
    filters.is_valid(raise_exception=True)
    validated = filters.validated_data
    flows = NetworkFlow.objects.order_by("-id")
    if "start_timestamp_us" in validated:
        flows = flows.filter(start_timestamp_us__gte=validated["start_timestamp_us"])
    if "end_timestamp_us" in validated:
        flows = flows.filter(start_timestamp_us__lte=validated["end_timestamp_us"])
    for field in ("source_ip", "destination_ip", "protocol", "dataset_id"):
        if field in validated:
            flows = flows.filter(**{field: validated[field]})
    return _page(request, flows, NetworkFlowSerializer)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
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
        .filter(  # windows in which the flow was active (same rule as _flows_for_window)
            start_timestamp_us__lte=flow_end,
            window_end_timestamp_us__gte=flow.start_timestamp_us,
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
            | Q(
                type=TimeWindow.WindowType.SO1DE1,
                detection__source_ip=flow.destination_ip,
                detection__destination_ip=flow.source_ip,
            )
        )
        .filter(Q(detection__dataset_id__isnull=True) | Q(detection__dataset_id=flow.dataset_id))
        .distinct()
        .order_by("-id")
    )
    return _page(request, windows, TimeWindowSerializer)

# WINDOWS

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def windows(request, pk=None):
    if pk is not None:
        window = get_object_or_404(TimeWindow, pk=pk)
        serializer = TimeWindowSerializer(window)

        return JsonResponse(serializer.data)

    # multiple: bounded page, newest first
    return _page(request, TimeWindow.objects.order_by("-id"), TimeWindowSerializer)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def window_flows(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)
    return _page(request, _flows_for_window(window).order_by("start_timestamp_us", "id"), NetworkFlowSerializer)


# Longest flow the importer emits (its active timeout, 30 min): bounds the overlap query below to an index range.
MAX_FLOW_DURATION = timedelta(minutes=30)


def _flows_for_window(window: TimeWindow):
    """Flows of this window: flows active in [start, start + duration], i.e. starting in it or started earlier and
    still running (the importer emits a long flow when it ends, and the analysis counts it in the window open when it
    arrives); of the detection's dataset; exchanged by the detection's hosts (both directions). Computed at query
    time, so a detection stored before its flows still finds them."""
    window_end = window.start_timestamp_us + window.duration_us
    flows = (NetworkFlow.objects
             .filter(start_timestamp_us__range=(window.start_timestamp_us - MAX_FLOW_DURATION, window_end))
             .alias(end_timestamp=ExpressionWrapper(F("start_timestamp_us") + F("duration_us"), output_field=DateTimeField()))
             .filter(end_timestamp__gte=window.start_timestamp_us))

    datasets = {d for d in window.detection.values_list("dataset_id", flat=True) if d}
    if datasets:
        flows = flows.filter(dataset_id__in=datasets)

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
            ) | Q(
                source_ip=destination_ip,
                destination_ip=source_ip,
            )

    if not matching_addresses:
        return flows.none()

    return flows.filter(matching_addresses)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def window_statistics(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)

    flows = _flows_for_window(window)
    # F03 features of the window: a new connection is a TCP flow carrying SYN, or a UDP/ICMP/other flow
    stats = flows.aggregate(
        total_network_flows=Count("id"),
        total_packets=Sum("packet_count"),
        total_bytes=Sum("byte_count"),
        unique_destination_ports=Count("destination_port", distinct=True),
        unique_destination_addresses=Count("destination_ip", distinct=True),
        new_connections=Count("id", filter=~Q(protocol="TCP") | Q(tcp_flags__in=SYN_FLAG_VALUES)),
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
        "active_connections": active_connections,
        "connections_per_window": stats["total_network_flows"],
        "unique_destination_ports": stats["unique_destination_ports"],
        "unique_destination_addresses": stats["unique_destination_addresses"],
        "new_connections": stats["new_connections"],
        "new_connection_rate": stats["new_connections"] / duration_seconds if duration_seconds > 0 else 0,
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def window_detection(request, pk):
    window = get_object_or_404(TimeWindow, pk=pk)
    serializer = DetectionSerializer(window.detection, many=True)

    if len(serializer.data) == 0:
        raise Http404("Window doesn't have a detection")

    return JsonResponse(serializer.data[0], safe=False)

# DETECTIONS

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detections(request, pk=None):
    if pk is not None:
        detection = get_object_or_404(Detection, pk=pk)
        serializer = DetectionSerializer(detection)

        return JsonResponse(serializer.data)

    # multiple: bounded page, newest first
    detections = Detection.objects.order_by("-id")

    filters = DetectionFilterSerializer(data=request.query_params)
    if set(request.query_params) - set(filters.fields) - {"limit", "offset"}:
        return Response({"detail": "Unknown detection filter."}, status=400)
    filters.is_valid(raise_exception=True)
    validated = filters.validated_data

    if "start_timestamp_us" in validated:
        detections = detections.filter(
            detected_at_us__gte=validated["start_timestamp_us"]
        )
    if "end_timestamp_us" in validated:
        detections = detections.filter(
            detected_at_us__lte=validated["end_timestamp_us"]
        )
    for field in ("type", "severity", "source_ip", "destination_ip", "method", "dataset_id"):
        if field in validated:
            detections = detections.filter(**{field: validated[field]})

    return _page(request, detections, DetectionSerializer)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detection_window(request, pk):
    detection = get_object_or_404(Detection, pk=pk)
    serializer = TimeWindowSerializer(detection.window)

    return JsonResponse(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detection_flows(request, pk):
    """Traceability (F15): the input behind a detection: its dataset and ingestion, the flow that raised it, and the
    flows of its time window that the analysis counted."""
    detection = get_object_or_404(Detection, pk=pk)
    trigger = None
    if detection.trigger_flow_id:
        trigger = (NetworkFlow.objects.filter(flow_id=detection.trigger_flow_id)
                   .filter(Q(ingestion_id=detection.ingestion_id) if detection.ingestion_id else Q())
                   .order_by("id").first())
    flows = _flows_for_window(detection.window).order_by("start_timestamp_us", "id")
    page = PageSerializer(data={k: v for k, v in request.query_params.items() if k in ("limit", "offset")})
    page.is_valid(raise_exception=True)
    limit, offset = page.validated_data["limit"], page.validated_data["offset"]
    return JsonResponse({
        "detection": detection.id,
        "dataset_id": detection.dataset_id,
        "ingestion_id": detection.ingestion_id,
        "trigger_flow_id": detection.trigger_flow_id,
        "trigger_flow": NetworkFlowSerializer(trigger).data if trigger else None,
        "window": TimeWindowSerializer(detection.window).data,
        "count": flows.count(),
        "results": NetworkFlowSerializer(flows[offset:offset + limit], many=True).data,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def analysis_configuration(request):
    """F10: the detector configuration in effect (newest start of the analysis) and the earlier ones."""
    rows = AnalysisConfiguration.objects.order_by("-id")
    current = rows.first()
    return JsonResponse({
        "current": AnalysisConfigurationSerializer(current).data if current else None,
        "count": rows.count(),
        "history": AnalysisConfigurationSerializer(rows[:20], many=True).data,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def statistics(request):
    """Totals for the dashboard (F11, F12): stored flows and detections by type, method and severity."""
    by = lambda field: dict(Detection.objects.values_list(field).annotate(n=Count("id")).order_by())
    return JsonResponse({
        "flows": NetworkFlow.objects.count(),
        "detections": Detection.objects.count(),
        "detections_by_type": by("type"),
        "detections_by_method": by("method"),
        "detections_by_severity": by("severity"),
    })
