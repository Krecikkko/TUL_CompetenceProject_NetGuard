import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_data_endpoints_require_authentication():
    response = APIClient().get("/api/flows/")

    assert response.status_code == 403


@pytest.mark.django_db
def test_health_endpoint_remains_public():
    response = APIClient().get("/api/health/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "netguard-backend",
    }


@pytest.mark.django_db
def test_login_requires_csrf_and_authenticates_user(user):
    client = Client(enforce_csrf_checks=True)
    csrf_response = client.get("/api/auth/csrf/")
    csrf_token = csrf_response.json()["csrfToken"]

    response = client.post(
        "/api/auth/login/",
        {"username": user.username, "password": "test-password"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )

    assert response.status_code == 200
    assert response.json() == {"username": user.username, "is_staff": False}
    assert client.get("/api/auth/me/").status_code == 200

    logout_response = client.post(
        "/api/auth/logout/",
        content_type="application/json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )
    assert logout_response.status_code == 200
    assert client.get("/api/auth/me/").status_code == 403


@pytest.mark.django_db
def test_login_rejects_missing_csrf_token(user):
    response = Client(enforce_csrf_checks=True).post(
        "/api/auth/login/",
        {"username": user.username, "password": "test-password"},
        content_type="application/json",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_detection_filters_are_validated(api_client):
    for params in (
        {"start_timestamp_us": "not-a-date"},
        {"severity": "URGENT"},
        {"source_ip": "not-an-ip"},
        {
            "start_timestamp_us": "2026-11-24T00:00:00Z",
            "end_timestamp_us": "2026-11-23T00:00:00Z",
        },
        {"unexpected": "value"},
    ):
        response = api_client.get("/api/detections/", params)
        assert response.status_code == 400


@pytest.mark.django_db
def test_login_is_rate_limited_by_client_ip():
    from django.core.cache import cache

    cache.clear()
    client = APIClient()
    for _ in range(5):
        response = client.post(
            "/api/auth/login/",
            {"username": "analyst", "password": "wrong"},
            format="json",
        )
        assert response.status_code == 401

    response = client.post(
        "/api/auth/login/",
        {"username": "analyst", "password": "wrong"},
        format="json",
    )
    assert response.status_code == 429
    cache.clear()


@pytest.mark.django_db
def test_admin_requires_staff_account(user):
    client = Client()
    assert client.get("/admin/").status_code == 302

    client.force_login(user)
    assert client.get("/admin/").status_code == 302

    staff_user = get_user_model().objects.create_user(
        username="admin",
        password="admin-password",
        is_staff=True,
    )
    client.force_login(staff_user)
    assert client.get("/admin/").status_code == 200
