"""Defect reproduction for ANALYSIS-002 / GitHub issue #10. EXPECTED TO FAIL while the defect exists.

An IPRegistry profile must not be removed while flows in the analysis windows still use it, and a valid flow
must not raise an exception. How the lifetime of a profile is tracked is up to the analysis module.

Not part of the normal suite. Run from this folder: python -m unittest ProfileLifecycleTests
"""
from pathlib import Path
from unittest import TestCase, main
import contextlib, io, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Scripts"))
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
from AlertCrafter import AlertCrafterLogic
from WebData import WebRecordData
from Config import Config

ACK, SYN, FIN, PSH = 16, 2, 1, 8
CLIENT, OTHER = "192.0.2.10", "198.51.100.7"

# Recorded input that raised KeyError: '172.16.133.14' at FlowHandler.py:61 (NFR03 run
# 2026-12-02, dataset nfr03-b, consumption flow #10559). These are the flows of that host up to
# the failing one, as published to Kafka; they are already in start_time order.
RECORDED_FAILING_INPUT = [
    {"start_time": "2013-02-26T22:05:22.122206Z", "duration_ms": 0.0, "src_ip": "172.16.133.14", "src_port": 62973,
     "dst_ip": "157.56.238.6", "dst_port": 443, "protocol": "TCP", "packets": 1, "bytes": 40, "tcp_flags": 16},
    {"start_time": "2013-02-26T22:06:21.944739Z", "duration_ms": 0.0, "src_ip": "157.56.238.6", "src_port": 443,
     "dst_ip": "172.16.133.14", "dst_port": 62973, "protocol": "TCP", "packets": 1, "bytes": 85, "tcp_flags": 24},
    {"start_time": "2013-02-26T22:06:22.147969Z", "duration_ms": 0.0, "src_ip": "172.16.133.14", "src_port": 62973,
     "dst_ip": "157.56.238.6", "dst_port": 443, "protocol": "TCP", "packets": 1, "bytes": 40, "tcp_flags": 16},
]


def flow(second, src=CLIENT, dst=None, flags=ACK, protocol="TCP", dst_port=443, nbytes=100):
    return WebRecordData(start_time=f"2025-01-15T12:{int(second) // 60:02d}:{second % 60:06.3f}Z", duration_ms=0.0,
                         src_ip=src, src_port=50000, dst_ip=dst or Config.serviceIp, dst_port=dst_port,
                         protocol=protocol, packets=1, bytes=nbytes,
                         tcp_flags=flags if protocol == "TCP" else None)


def profile_ip(f):
    """Key of the profile a flow is accounted to (same rule as FlowProcessor.UpdateDetection)."""
    return f.src_ip if f.src_ip != Config.serviceIp else f.dst_ip


class ProfileLifecycleTests(TestCase):
    def setUp(self):
        self.fp = FlowProcessor()
        self.fp.SetAlertCrafter(AlertCrafterLogic())

    def classify(self, f):
        self.fp.ClassifyFlow(f)
        self.assert_consistent()

    def assert_consistent(self):
        """Exactly the hosts with flows in a window have a profile, and no counter is negative
        (a recreated profile receiving -1 updates would go negative)."""
        used = {profile_ip(f) for queue in self.fp.flowData.flowQueues for f in queue}
        self.assertEqual(used, set(self.fp.flowData.IPRegistry), "registry != IPs referenced by window flows")
        for ip, profile in self.fp.flowData.IPRegistry.items():
            for name in ("AccesedPortsAmount", "SynPackets", "AckPackets", "OpenConnection", "ClosedConnection", "PSHAmount"):
                self.assertTrue(all(v >= 0 for v in getattr(profile, name)), f"{ip} {name}={getattr(profile, name)}")
        pattern = self.fp.flowData.flowPatternData
        for i, queue in enumerate(self.fp.flowData.flowQueues):
            self.assertEqual(pattern.AvgPacketAmount[i], len(queue))
            self.assertEqual(pattern.TotalPacketSize[i], sum(f.bytes for f in queue))

    def test_ack_only_flows_do_not_delete_profile_early(self):
        self.classify(flow(0))
        self.classify(flow(61))   # flow(0) leaves every window, including 60 s, during this call
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)

    def test_profile_kept_while_active_flows_use_it(self):
        self.classify(flow(0))
        self.classify(flow(30))
        self.classify(flow(61))   # flow(0) expired, flow(30) and flow(61) still in the 60 s window
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)
        self.classify(flow(85, src=OTHER))   # flow(30) still in the 60 s window
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)

    def test_service_originated_flows_reference_destination_profile(self):
        self.classify(flow(0, flags=SYN))
        self.classify(flow(30, src=Config.serviceIp, dst=CLIENT, flags=ACK))
        self.classify(flow(61, src=OTHER))   # client's own flow expired, service's flow to client not
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)
        self.classify(flow(91, src=OTHER))
        self.assertNotIn(CLIENT, self.fp.flowData.IPRegistry)

    def test_expired_unused_profiles_are_removed(self):
        for s, flags in ((0, SYN), (0.5, ACK), (1, SYN | ACK), (2, PSH | ACK), (3, FIN)):
            self.classify(flow(s, flags=flags, dst_port=443 + int(s)))
        self.classify(flow(4, protocol="UDP", dst_port=53))
        self.classify(flow(5, src=Config.serviceIp, dst=CLIENT, flags=FIN))
        self.assertIn(CLIENT, self.fp.flowData.IPRegistry)
        self.classify(flow(200, src=OTHER))
        self.assertNotIn(CLIENT, self.fp.flowData.IPRegistry)
        self.assertEqual(list(self.fp.flowData.IPRegistry), [OTHER])

    def test_counters_consistent_for_mixed_flows(self):
        # windowed counters for the client equal a recount of the flows still in each window
        seq = [flow(s, flags=f, dst_port=p) for s, f, p in
               ((0, SYN, 80), (0.2, ACK, 80), (0.4, PSH | ACK, 80), (5, SYN, 81), (5.1, ACK, 81),
                (12, ACK, 81), (40, FIN, 82), (55, ACK, 82), (62, ACK, 83), (75, PSH, 84))]
        for f in seq:
            self.classify(f)
        profile = self.fp.flowData.IPRegistry[CLIENT]
        for i, queue in enumerate(self.fp.flowData.flowQueues):
            mine = [f for f in queue if f.src_ip == CLIENT]
            self.assertEqual(profile.PSHAmount[i], sum(1 for f in mine if f.tcp_flags & PSH))
            self.assertEqual(profile.AckPackets[i], sum(1 for f in mine if f.tcp_flags & ACK))
            self.assertEqual(profile.SynPackets[i], sum(1 for f in mine if f.tcp_flags & SYN))

    def test_recorded_failing_input_no_keyerror(self):
        for e in RECORDED_FAILING_INPUT:
            self.classify(WebRecordData(**e))
        self.assertIn("172.16.133.14", self.fp.flowData.IPRegistry)

    def test_recorded_input_sorted_and_consumption_orders(self):
        orders = {
            "consumption": RECORDED_FAILING_INPUT,
            "sorted": sorted(RECORDED_FAILING_INPUT, key=lambda e: e["start_time"]),
            # late flow: the 60 s-old ACK arrives after the others
            "late": [RECORDED_FAILING_INPUT[1], RECORDED_FAILING_INPUT[2], RECORDED_FAILING_INPUT[0]],
        }
        for name, seq in orders.items():
            with self.subTest(order=name):
                self.setUp()
                for e in seq:
                    self.classify(WebRecordData(**e))


if __name__ == "__main__":
    main()
