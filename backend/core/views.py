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

from .models import Detection, NetworkFlow, TimeWindow
from .serializers import (
    DetectionFilterSerializer,
    DetectionSerializer,
    LoginSerializer,
    NetworkFlowSerializer,
    TimeWindowSerializer,
)
from .throttles import LoginRateThrottle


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

    # multiple
    flows = NetworkFlow.objects.all()
    serializer = NetworkFlowSerializer(flows, many=True)

    return JsonResponse({
        "count": flows.count(),
        "results": serializer.data,
    })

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

@api_view(["GET"])
@permission_classes([IsAuthenticated])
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

@api_view(["GET"])
@permission_classes([IsAuthenticated])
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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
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

    # multiple
    detections = Detection.objects.all()

    filters = DetectionFilterSerializer(data=request.query_params)
    if set(request.query_params) - set(filters.fields):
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
    for field in ("type", "severity", "source_ip", "destination_ip"):
        if field in validated:
            detections = detections.filter(**{field: validated[field]})

    # serializer & return
    serializer = DetectionSerializer(
        detections,
        many=True,
    )

    return JsonResponse({
        "count": detections.count(),
        "results": serializer.data,
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detection_window(request, pk):
    detection = get_object_or_404(Detection, pk=pk)
    serializer = TimeWindowSerializer(detection.window)

    return JsonResponse(serializer.data)
