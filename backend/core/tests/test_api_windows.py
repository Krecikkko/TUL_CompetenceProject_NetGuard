import pytest

from core.models import NetworkFlow

# Endpoints tested:
# - /api/flows/<int:pk>/windows/
# - /api/windows/
# - /api/windows/<int:pk>/
# - /api/windows/<int:pk>/statistics/
# - /api/windows/<int:pk>/flows/

@pytest.mark.django_db
def test_window_details(api_client, time_window):
    response = api_client.get(f"/api/windows/{time_window.id}/")

    assert response.status_code == 200
    
    data = response.json()

    assert data["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert data["duration_us"] == "00:01:00"
    assert data["type"] == "SO1DE1"

@pytest.mark.django_db
def test_window_details_from_list(api_client, time_window):
    response = api_client.get(f"/api/windows/")

    assert response.status_code == 200
    
    data = response.json()

    assert set(data) == {"count", "results"}
    assert data["count"] == 1

    result = data["results"][0]

    assert result["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert result["duration_us"] == "00:01:00"
    assert result["type"] == "SO1DE1"

@pytest.mark.django_db
def test_window_flows_are_matched_on_request(
    api_client,
    time_window,
    detection,
    network_flow_tcp,
    network_flow_icmp,
):
    # Flow/window matching is computed from timestamps and the detection's IPs.
    response = api_client.get(f"/api/windows/{time_window.id}/flows/")
    
    assert response.status_code == 200

    data = response.json()

    assert data["count"] == 2

    # in event-time order
    result_tcp = data["results"][1]

    assert result_tcp["start_timestamp_us"] == "2026-11-23T09:00:01Z"
    assert result_tcp["protocol"] == "TCP"

    result_icmp = data["results"][0]

    assert result_icmp["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert result_icmp["protocol"] == "ICMP"

    # tcp flow -> window relationship
    response = api_client.get(f"/api/flows/{network_flow_tcp.id}/windows/")

    assert response.status_code == 200
    
    data = response.json()

    assert data["count"] == 1

    result_tcp_window = data["results"][0]

    assert result_tcp_window["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert result_tcp_window["duration_us"] == "00:01:00"
    assert result_tcp_window["type"] == "SO1DE1"

    # icmp flow -> window relationship
    response = api_client.get(f"/api/flows/{network_flow_icmp.id}/windows/")

    assert response.status_code == 200
    
    data = response.json()

    assert data["count"] == 1

    result_tcp_window = data["results"][0]

    assert result_tcp_window["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert result_tcp_window["duration_us"] == "00:01:00"
    assert result_tcp_window["type"] == "SO1DE1"

@pytest.mark.django_db
def test_window_stats(
    api_client,
    time_window,
    detection,
    network_flow_tcp,
    network_flow_icmp,
):
    #verifying stats
    response = api_client.get(f"/api/windows/{time_window.id}/statistics/")
        
    assert response.status_code == 200

    data = response.json()

    assert data["total_network_flows"] == 2
    assert pytest.approx(data["packets_per_second"], abs=0.00001) == 1.68333
    assert pytest.approx(data["bytes_per_second"], abs=0.00001) == 250.83333
    assert data["active_connections"] == 2
    # F03 features: both flows go to 10.0.0.5; the TCP flow carries PSH|ACK (no SYN), the ICMP flow is connectionless
    assert data["connections_per_window"] == 2
    assert data["unique_destination_addresses"] == 1
    assert data["unique_destination_ports"] == 1   # port 22; ICMP has none
    assert data["new_connections"] == 1
    assert pytest.approx(data["new_connection_rate"]) == 1 / 60

@pytest.mark.django_db
def test_flow_2windows(
    api_client,
    time_window,
    time_window_2,
    detection,
    network_flow_tcp,
    network_flow_icmp,
):
    # Flow/window matching is computed for both windows at request time.
    response = api_client.get(f"/api/flows/{network_flow_tcp.id}/windows/")
    
    assert response.status_code == 200
    
    data = response.json()

    assert data["count"] == 2

    # newest first
    result_tcp_window = data["results"][1]

    assert result_tcp_window["start_timestamp_us"] == "2026-11-23T09:00:00Z"
    assert result_tcp_window["duration_us"] == "00:01:00"
    assert result_tcp_window["type"] == "SO1DE1"

    result_tcp_window2 = data["results"][0]

    assert result_tcp_window2["start_timestamp_us"] == "2026-11-23T08:59:30Z"
    assert result_tcp_window2["duration_us"] == "00:01:00"
    assert result_tcp_window2["type"] == "GLOBAL"


@pytest.mark.django_db
def test_flow_window_matching_uses_detection_ips(
    api_client,
    time_window,
    detection,
    network_flow_tcp,
):
    mismatched_flow = NetworkFlow.objects.create(
        start_timestamp_us=network_flow_tcp.start_timestamp_us,
        duration_us=network_flow_tcp.duration_us,
        source_ip="192.168.1.11",
        destination_ip=network_flow_tcp.destination_ip,
        source_port=network_flow_tcp.source_port,
        destination_port=network_flow_tcp.destination_port,
        protocol=network_flow_tcp.protocol,
        packet_count=network_flow_tcp.packet_count,
        byte_count=network_flow_tcp.byte_count,
        tcp_flags=network_flow_tcp.tcp_flags,
    )

    response = api_client.get(f"/api/windows/{time_window.id}/flows/")

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["id"] == network_flow_tcp.id

    response = api_client.get(f"/api/flows/{mismatched_flow.id}/windows/")

    assert response.status_code == 200
    assert response.json()["count"] == 0
