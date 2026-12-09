"""Defect reproduction for ANALYSIS-001 / GitHub issue #9. EXPECTED TO FAIL while the defect exists.

Independent datasets must not affect each other's detections. The tests run the real service (main.py)
with Kafka replaced by a fake: they publish flows with the importer's headers and compare the detections
that come out. They do not depend on how the service separates the datasets.

Not part of the normal suite. Run from this folder: python -m unittest DatasetIsolationTests
"""
from collections import Counter
from pathlib import Path
from unittest import TestCase, main, mock
import contextlib, io, json, random, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Scripts"))
with contextlib.redirect_stdout(io.StringIO()):
    import kafkaProducer, kafkaReciever, main as service
from Config import Config

ACK, SYN, FIN, PSH = 16, 2, 1, 8
SCANNER = "192.0.2.66"
# The test data is sized from the configured 1 s port-scan threshold ("more than T ports"), so the tests keep
# reproducing the defect when the threshold changes.
T = Config.PortConnectedTresh[0]


class Message:
    def __init__(self, dataset, flow, offset):
        self._dataset, self._flow, self._offset = dataset, flow, offset

    def error(self): return None
    def topic(self): return "flows.normalized"
    def partition(self): return 0
    def offset(self): return self._offset
    def key(self): return self._flow["src_ip"].encode()
    def value(self): return json.dumps(self._flow).encode()
    def timestamp(self): return (1, 1_700_000_000_000 + self._offset)

    def headers(self):
        return [("netguard-flow-id", f"{self._dataset}-{self._offset}".encode()),
                ("netguard-ingestion-id", f"ing-{self._dataset}".encode()),
                ("netguard-source-type", b"PCAP"), ("netguard-dataset-id", self._dataset.encode())]


def detections(tagged):
    """Run the service over [(dataset, flow), ...]; the published detections without their creation time."""
    messages = iter([Message(ds, f, i) for i, (ds, f) in enumerate(tagged)])
    out = Counter()

    class Consumer:
        def __init__(self, config): pass
        def subscribe(self, topics): pass
        def commit(self, offsets=None, **kwargs): return offsets or []
        def close(self): pass

        def consume(self, num_messages=1, timeout=None):
            batch = []
            for _ in range(num_messages):
                try:
                    batch.append(next(messages))
                except StopIteration:
                    break
            if not batch:
                raise KeyboardInterrupt  # how main.py is stopped
            return batch

    class Producer:
        def __init__(self, config): pass
        def poll(self, timeout=None): pass
        def flush(self, timeout=None): return 0

        def produce(self, topic, value, **kwargs):
            if topic != "detections.created":
                return  # the configuration the service publishes at start (analysis.config)
            d = json.loads(value)
            d.pop("timestamp")
            out[json.dumps(d, sort_keys=True)] += 1

    with mock.patch.object(kafkaReciever, "Consumer", Consumer), \
            mock.patch.object(kafkaProducer, "Producer", Producer), contextlib.redirect_stdout(io.StringIO()):
        service.main()
    return out


def flow(t, src, dst_port, flags=SYN, protocol="TCP", nbytes=60):
    seconds = 30 * 60 + t   # 12:30:00 + t
    return {"start_time": f"2025-01-15T12:{int(seconds) // 60:02d}:{seconds % 60:09.6f}Z", "duration_ms": 0.0,
            "src_ip": src, "src_port": 40000, "dst_ip": Config.serviceIp, "dst_port": dst_port,
            "protocol": protocol, "packets": 1, "bytes": nbytes, "tcp_flags": flags if protocol == "TCP" else None}


def generated_dataset(seed, n=1500, span=60.0):
    """Deterministic traffic from a fixed IP pool (the same for all seeds) with port-scan bursts."""
    rnd = random.Random(seed)
    ips = [f"10.0.0.{i}" for i in range(1, 16)]
    flows = []
    for _ in range(n):
        flags = rnd.choice([SYN, ACK, SYN | ACK, PSH | ACK, FIN | ACK, None])
        flows.append(flow(rnd.uniform(0, span), rnd.choice(ips), rnd.randint(1, 30),
                          flags=flags or 0, protocol="UDP" if flags is None else "TCP",
                          nbytes=rnd.randint(40, 1500)))
    for burst in range(int(span) // 5):
        # spread over 3 sources: per source some bursts above the threshold, some below
        for k in range(rnd.randint(T * 2, T * 4)):
            flows.append(flow(burst * 5 + k * 0.02, rnd.choice(ips[:3]), 1000 + k))  # k ports in < 1 s
    return sorted(flows, key=lambda f: f["start_time"])


def interleave(a, b, seed):
    """Random interleaving that keeps each dataset's own order."""
    rnd, out, i, j = random.Random(seed), [], 0, 0
    while i < len(a) or j < len(b):
        if j >= len(b) or (i < len(a) and rnd.random() < 0.5):
            out.append(("A", a[i])); i += 1
        else:
            out.append(("B", b[j])); j += 1
    return out


class DatasetIsolationTests(TestCase):
    def test_same_scan_in_two_datasets_is_reported_for_both(self):
        scan = [flow(k * 0.01, SCANNER, 2000 + k) for k in range(T + 2)]   # > T ports in 1 s
        alone = detections([("A", f) for f in scan])
        self.assertTrue(any('"PORT_SCAN"' in d for d in alone))
        self.assertEqual(detections(interleave(scan, scan, seed=3)), alone + alone)

    def test_identical_ips_in_different_datasets_do_not_interfere(self):
        n = T * 4 // 5   # each dataset below the 1 s threshold, both together above it
        a = [flow(k * 0.9 / n, SCANNER, 3000 + k) for k in range(n)]
        b = [flow(k * 0.9 / n, SCANNER, 4000 + k) for k in range(n)]
        self.assertEqual(detections(interleave(a, b, seed=4)), Counter())

    def test_isolated_and_combined_results_are_identical(self):
        a, b = generated_dataset(11), generated_dataset(12)
        alone = detections([("A", f) for f in a]) + detections([("B", f) for f in b])
        self.assertTrue(alone, "test data must produce detections")
        for seed in (1, 2, 3):
            with self.subTest(interleaving=seed):
                self.assertTrue(detections(interleave(a, b, seed)) == alone, "detections differ")
        with self.subTest("one after the other"):
            self.assertTrue(detections([("A", f) for f in a] + [("B", f) for f in b]) == alone, "detections differ")


if __name__ == "__main__":
    main()
