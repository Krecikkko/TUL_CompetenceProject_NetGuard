"""Window boundaries (F05, TC-006), mandatory features (F03, TC-004), rule-based Abnormal Connection Pattern (F06),
brute-force counting and FlowEvent validation (TC-031, TC-037). Deterministic, no Kafka.

Run from this folder: python -m unittest WindowFeatureTests
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase, main
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))

from AlertCrafter import AlertCrafterLogic
from Config import Config
from FlowHandler import FlowProcessor
from WebData import WebRecordData
import Decoder

T0 = datetime(2026, 2, 1, tzinfo=timezone.utc)
SYN, ACK, FIN, PSH = 2, 16, 1, 8


def at(seconds):
    return (T0 + timedelta(seconds=seconds)).isoformat(timespec="microseconds").replace("+00:00", "Z")


def udp(t, src, dport, dst="10.20.0.9", nbytes=200, packets=2):
    return WebRecordData(start_time=at(t), duration_ms=0.0, src_ip=src, src_port=5000, dst_ip=dst, dst_port=dport,
                         protocol="UDP", packets=packets, bytes=nbytes, tcp_flags=None)


def tcp(t, src, sport, dst, dport, flags, duration_ms=10.0, nbytes=300):
    return WebRecordData(start_time=at(t), duration_ms=duration_ms, src_ip=src, src_port=sport, dst_ip=dst,
                         dst_port=dport, protocol="TCP", packets=3, bytes=nbytes, tcp_flags=flags)


class Harness(TestCase):
    def setUp(self):
        self.saved = {k: getattr(Config, k) for k in ("serviceIp", "BruteConnectionsTresh", "PortConnectedTresh")}
        self.addCleanup(lambda: [setattr(Config, k, v) for k, v in self.saved.items()])
        self.fp, self.ac = FlowProcessor(), AlertCrafterLogic()
        self.fp.SetAlertCrafter(self.ac)

    def run_flows(self, flows):
        for f in flows:
            self.fp.ClassifyFlow(f)
        out, self.ac.alertQueue = self.ac.alertQueue, []
        return out


class WindowBoundaryTests(Harness):
    """A window covers [start, start + W]; a later flow closes it before it is counted."""

    def probe(self, n, span, src="10.77.6.1"):
        return [udp(i * span / (n - 1), src, 1000 + i) for i in range(n)]

    def windows(self, alerts):
        return sorted({a.duration_seconds for a in alerts if a.type == "PORT_SCAN"})

    def test_boundaries_of_each_window(self):
        a, b, e = (t + 1 for t in Config.PortConnectedTresh)
        cases = [(a, 1.0, [1]), (a, 1.001, []), (b, 10.0, [10]), (b, 10.01, []), (e, 60.0, [60]), (e, 60.06, []),
                 (a - 1, 0.5, []), (e, 0.9, [1, 10, 60])]
        for n, span, want in cases:
            with self.subTest(ports=n, span=span):
                self.setUp()
                self.assertEqual(self.windows(self.run_flows(self.probe(n, span))), want)

    def test_reported_window_contains_the_triggering_flows(self):
        n = Config.PortConnectedTresh[0] + 1
        alerts = [x for x in self.run_flows([udp(-5, "10.9.9.9", 1)] + self.probe(n, 0.5)) if x.duration_seconds == 1]
        self.assertTrue(alerts)
        start = datetime.fromisoformat(alerts[0].window_start.replace("Z", "+00:00"))
        self.assertEqual(start, T0)   # the window opened by the probe's first flow, not the previous or next one

    def test_window_statistics_exclude_the_closing_flow(self):
        self.run_flows([udp(i * 0.1, "10.1.1.1", 53) for i in range(5)])
        self.assertEqual(self.fp.flowData.flowPatternData.AvgPacketAmount[0], 5)
        self.run_flows([udp(1.5, "10.1.1.1", 53)])
        self.assertEqual(self.fp.flowData.flowPatternData.AvgPacketAmountStats[0].mem[-1], 5)
        self.assertEqual(self.fp.flowData.flowPatternData.AvgPacketAmount[0], 1)


class FeatureTests(Harness):
    def test_mandatory_features_in_the_evidence(self):
        Config.PortConnectedTresh = [3, 1000, 1000]
        flows = [udp(0.1 * i, "10.77.4.1", 2000 + i, dst=f"10.20.0.{i % 2 + 1}", nbytes=100, packets=2) for i in range(4)]
        alert = [a for a in self.run_flows(flows) if a.duration_seconds == 1][0]
        f = {x.name: x.value for x in alert.features}
        self.assertEqual(alert.features[0].name, "Ports Scanned")
        self.assertEqual(f["Ports Scanned"], 4)
        self.assertEqual(f["Unique destination ports"], 4)
        self.assertEqual(f["Unique destination addresses"], 2)
        self.assertEqual(f["Connections in window"], 4)
        self.assertEqual(f["New connections per second"], 4.0)
        self.assertEqual(f["Packets per second"], 8.0)
        self.assertEqual(f["Bytes per second"], 400.0)
        json.dumps([x.__dict__ for x in alert.features])   # numeric, serialisable

    def test_new_connections_count_tcp_syn_only(self):
        Config.serviceIp = "10.0.0.1"
        self.run_flows([tcp(0, "10.0.0.5", 40000, "10.0.0.1", 80, SYN | ACK | PSH),
                        tcp(0.1, "10.0.0.5", 40000, "10.0.0.1", 80, ACK | PSH)])
        p = self.fp.flowData.IPRegistry["10.0.0.5"]
        self.assertEqual((p.Connections[0], p.NewConnections[0], len(p.DstAddresses[0])), (2, 1, 1))


class BruteForceTests(Harness):
    SERVICE, CLIENT = "10.30.0.1", "10.30.0.50"

    def attempts(self, n, duration_ms, rate=20.0):
        out = []
        for i in range(n):
            t = i / rate
            out += [tcp(t, self.CLIENT, 40000 + i, self.SERVICE, 22, SYN | ACK | PSH | FIN, duration_ms),
                    tcp(t + 0.001, self.SERVICE, 22, self.CLIENT, 40000 + i, SYN | ACK | PSH | FIN, duration_ms)]
        return out

    def test_short_closed_connections_are_detected_for_the_client(self):
        Config.serviceIp = self.SERVICE
        alerts = [a for a in self.run_flows(self.attempts(Config.BruteConnectionsTresh[0] + 1, 50)) if a.type == "BRUTE_FORCE_LIKE"]
        self.assertTrue(alerts)
        self.assertEqual({(a.src_ip, a.dst_ip, a.method) for a in alerts}, {(self.CLIENT, self.SERVICE, "RULE")})

    def test_held_open_connections_are_not_brute_force(self):
        Config.serviceIp = self.SERVICE
        flows = self.attempts(Config.BruteConnectionsTresh[0] + 1, Config.BruteMaxConnectionMs + 1000)
        self.assertFalse([a for a in self.run_flows(flows) if a.type == "BRUTE_FORCE_LIKE"])


class AbnormalRuleTests(Harness):
    def baseline(self, seconds, per_second=8):
        return [udp(s + k / per_second, f"10.5.0.{k % 20 + 1}", 443, dst="10.5.1.1") for s in range(seconds) for k in range(per_second)]

    def test_surge_against_baseline_raises_rule_alert(self):
        flows = self.baseline(40)
        flows += [udp(40 + k / 100, f"10.6.0.{k % 200 + 1}", 443, dst="10.5.1.1") for k in range(100)]   # 100 flows in 1 s
        alerts = self.run_flows(flows)
        rule = [a for a in alerts if a.type == "ABNORMAL_CONNECTION_PATTERN" and a.method == "RULE"]
        self.assertTrue(rule)
        self.assertEqual(rule[0].rule_id, "Abnormal_Connection_Heavy_Traffic")
        names = {f.name for f in rule[0].features}
        self.assertIn("Baseline mean flows per window", names)
        # the reported window contains the flow that raised the alert, which belongs to the surge
        start = datetime.fromisoformat(rule[0].window_start.replace("Z", "+00:00"))
        trigger = datetime.fromisoformat(rule[0].trigger_flow.start_time.replace("Z", "+00:00"))
        self.assertTrue(start <= trigger <= start + timedelta(seconds=1))
        self.assertGreaterEqual(trigger, T0 + timedelta(seconds=40))

    def test_steady_baseline_raises_no_rule_alert(self):
        alerts = self.run_flows(self.baseline(60))
        self.assertFalse([a for a in alerts if a.type == "ABNORMAL_CONNECTION_PATTERN" and a.method == "RULE"])

    def test_no_rule_alert_without_baseline(self):
        alerts = self.run_flows([udp(k / 100, f"10.6.0.{k % 200 + 1}", 443) for k in range(100)])
        self.assertFalse([a for a in alerts if a.type == "ABNORMAL_CONNECTION_PATTERN"])


class Msg:
    def __init__(self, raw): self.raw = raw
    def value(self): return self.raw


class DecoderTests(TestCase):
    VALID = {"start_time": "2026-01-10T12:00:00.000001Z", "duration_ms": 1.5, "src_ip": "10.0.0.1", "src_port": 1234,
             "dst_ip": "2001:db8::1", "dst_port": 443, "protocol": "TCP", "packets": 3, "bytes": 180, "tcp_flags": 18}

    def decode(self, value):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        return Decoder.decode_message(Msg(raw))

    def test_valid_flow(self):
        self.assertEqual(self.decode(self.VALID).dst_port, 443)
        self.assertIsNone(self.decode(dict(self.VALID, protocol="UDP", tcp_flags=None, src_port=None)).src_port)

    def test_invalid_flows_raise_invalid_flow(self):
        cases = {
            "not JSON": b"{broken",
            "not UTF-8": b"\xff\xfe",
            "JSON array": [1, 2],
            "missing field": {k: v for k, v in self.VALID.items() if k != "protocol"},
            "extra field": dict(self.VALID, extra=1),
            "packets as text": dict(self.VALID, packets="3"),
            "invalid IP": dict(self.VALID, src_ip="999.1.1.1"),
            "invalid timestamp": dict(self.VALID, start_time="broken"),
            "timestamp without zone": dict(self.VALID, start_time="2026-01-10T12:00:00"),
            "port too large": dict(self.VALID, src_port=70000),
            "port negative": dict(self.VALID, dst_port=-1),
            "unknown protocol": dict(self.VALID, protocol="XYZ"),
            "flags on UDP": dict(self.VALID, protocol="UDP"),
            "negative duration": dict(self.VALID, duration_ms=-1),
            "boolean bytes": dict(self.VALID, bytes=True),
        }
        for name, value in cases.items():
            with self.subTest(name):
                with self.assertRaises(Decoder.InvalidFlow):
                    self.decode(value)


if __name__ == "__main__":
    main()
