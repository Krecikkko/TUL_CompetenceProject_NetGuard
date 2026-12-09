"""Regression tests for ANALYSIS-002 / GitHub issue #10 (KeyError on a removed IPRegistry profile).

Kept from the former known_defects/ProfileLifecycleTests.py. Its other tests checked the sliding-window design of
that time (profiles removed when their last flow leaves a window queue, counters PSHAmount / AccesedPortsAmount)
and no longer apply to the current tumbling windows. What remains valid: valid flows never raise, in any arrival
order, and a flow sent by the service is accounted to the client's profile.

Run from this folder: python -m unittest ProfileRegressionTests
"""
from pathlib import Path
from unittest import TestCase, main
import contextlib, io, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
from AlertCrafter import AlertCrafterLogic
from WebData import WebRecordData
from Config import Config

ACK, SYN, FIN = 16, 2, 1
CLIENT = "192.0.2.10"

# Recorded input that raised KeyError: '172.16.133.14' (NFR03 run 2026-12-02, dataset nfr03-b, consumption flow
# #10559): the flows of that host up to the failing one, as published to Kafka.
RECORDED_FAILING_INPUT = [
    {"start_time": "2013-02-26T22:05:22.122206Z", "duration_ms": 0.0, "src_ip": "172.16.133.14", "src_port": 62973,
     "dst_ip": "157.56.238.6", "dst_port": 443, "protocol": "TCP", "packets": 1, "bytes": 40, "tcp_flags": 16},
    {"start_time": "2013-02-26T22:06:21.944739Z", "duration_ms": 0.0, "src_ip": "157.56.238.6", "src_port": 443,
     "dst_ip": "172.16.133.14", "dst_port": 62973, "protocol": "TCP", "packets": 1, "bytes": 85, "tcp_flags": 24},
    {"start_time": "2013-02-26T22:06:22.147969Z", "duration_ms": 0.0, "src_ip": "172.16.133.14", "src_port": 62973,
     "dst_ip": "157.56.238.6", "dst_port": 443, "protocol": "TCP", "packets": 1, "bytes": 40, "tcp_flags": 16},
]


def flow(second, src=CLIENT, dst=None, flags=ACK):
    return WebRecordData(start_time=f"2025-01-15T12:{int(second) // 60:02d}:{second % 60:06.3f}Z", duration_ms=0.0,
                         src_ip=src, src_port=50000, dst_ip=dst or Config.serviceIp, dst_port=443,
                         protocol="TCP", packets=1, bytes=100, tcp_flags=flags)


class ProfileRegressionTests(TestCase):
    def setUp(self):
        self.fp = FlowProcessor()
        self.fp.SetAlertCrafter(AlertCrafterLogic())

    def test_recorded_failing_input_in_every_order(self):
        orders = {
            "consumption": RECORDED_FAILING_INPUT,
            "sorted": sorted(RECORDED_FAILING_INPUT, key=lambda e: e["start_time"]),
            "late": [RECORDED_FAILING_INPUT[1], RECORDED_FAILING_INPUT[2], RECORDED_FAILING_INPUT[0]],
        }
        for name, seq in orders.items():
            with self.subTest(order=name):
                self.setUp()
                for e in seq:
                    self.fp.ClassifyFlow(WebRecordData(**e))   # must not raise

    def test_ack_only_flows_across_window_expiry(self):
        # each flow arrives after the previous 60 s window has closed, which removes idle profiles
        for s in (0, 61, 122, 183):
            self.fp.ClassifyFlow(flow(s))   # must not raise
        self.fp.ClassifyFlow(flow(184, flags=SYN))
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)

    def test_service_originated_flow_uses_client_profile(self):
        self.fp.ClassifyFlow(flow(0, flags=SYN))
        self.fp.ClassifyFlow(flow(0.5, src=Config.serviceIp, dst=CLIENT, flags=FIN | ACK))
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)
        self.assertNotIn(Config.serviceIp, self.fp.flowData.IPRegistry)


if __name__ == "__main__":
    main()
