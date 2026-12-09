from django.urls import path
from . import views

urlpatterns = [
    path("health/", views.health_check, name="health-check"),
    path("auth/csrf/", views.csrf_token, name="csrf-token"),
    path("auth/login/", views.login_view, name="login"),
    path("auth/me/", views.current_user, name="current-user"),
    path("auth/logout/", views.logout_view, name="logout"),

    # Flows
    path("flows/", views.flows, name="flows"),
    path("flows/<int:pk>/", views.flows, name="flow-detail"),
    path(
        "flows/<int:pk>/windows/",
        views.flow_windows,
        name="flow-windows",
    ),

    # Time windows
    path("windows/", views.windows, name="windows"),
    path("windows/<int:pk>/", views.windows, name="window-detail"),
    path(
        "windows/<int:pk>/statistics/",
        views.window_statistics,
        name="window-statistics",
    ),
    path(
        "windows/<int:pk>/flows/",
        views.window_flows,
        name="window-flows",
    ),
    path(
        "windows/<int:pk>/detection/",
        views.window_detection,
        name="window-detection",
    ),

    # Detections
    path("detections/", views.detections, name="detections"),
    path(
        "detections/<int:pk>/",
        views.detections,
        name="detection-detail",
    ),
    path(
        "detections/<int:pk>/window/",
        views.detection_window,
        name="detection-window",
    ),
    path(
        "detections/<int:pk>/flows/",
        views.detection_flows,
        name="detection-flows",
    ),

    # Configuration in effect (F10) and dashboard totals
    path("config/", views.analysis_configuration, name="analysis-configuration"),
    path("statistics/", views.statistics, name="statistics"),
]

