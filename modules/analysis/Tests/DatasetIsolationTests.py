"""Regression tests for ANALYSIS-001 / GitHub issue #9: independent datasets (Kafka header
netguard-dataset-id) must have independent analysis state."""
from pathlib import Path
from unittest import TestCase, main
from dataclasses import asdict
import contextlib, io, json, pickle, random, sys
from enum import Enum
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
with contextlib.redirect_stdout(io.StringIO()):
    from FlowHandler import FlowProcessor
    from DatasetRouter import DatasetRouter, DatasetIdFromHeaders, DATASET_ID_HEADER
    from kafkaReciever import FlowReceiver
from AlertCrafter import AlertCrafterLogic
from WebData import WebRecordData
from Config import Config

ACK, SYN, FIN, PSH = 16, 2, 1, 8
SCANNER = "192.0.2.66"


def flow(t, src, dst_port, flags=SYN, protocol="TCP", nbytes=60):
    seconds = 30 * 60 + t   # 12:30:00 + t
    return WebRecordData(start_time=f"2025-01-15T12:{int(seconds) // 60:02d}:{seconds % 60:09.6f}Z",
                         duration_ms=0.0, src_ip=src, src_port=40000, dst_ip=Config.serviceIp,
                         dst_port=dst_port, protocol=protocol, packets=1, bytes=nbytes,
                         tcp_flags=flags if protocol == "TCP" else None)


def generated_dataset(seed, n=1500, span=60.0):
    """Deterministic traffic from a fixed IP pool (shared by all seeds, so datasets have
    identical addresses), with port-scan bursts and some out-of-order flows."""
    rnd = random.Random(seed)
    ips = [f"10.0.0.{i}" for i in range(1, 16)]
    flows = []
    for _ in range(n):
        flags = rnd.choice([SYN, ACK, SYN | ACK, PSH | ACK, FIN | ACK, None])
        flows.append(flow(rnd.uniform(0, span), rnd.choice(ips), rnd.randint(1, 30),
                          flags=flags or 0, protocol="UDP" if flags is None else "TCP",
                          nbytes=rnd.randint(40, 1500)))
    for burst in range(int(span) // 5):
        for k in range(rnd.randint(8, 16)):
            flows.append(flow(burst * 5 + k * 0.02, rnd.choice(ips[:3]), 1000 + k))
    flows.sort(key=lambda f: f.start_time)
    for i in range(0, len(flows) - 1, 7):   # local disorder inside the dataset
        flows[i], flows[i + 1] = flows[i + 1], flows[i]
    return flows


def normalise(alert):
    d = asdict(alert)
    d.pop("timestamp")   # creation wall-clock time
    return json.dumps(d, sort_keys=True)


def run_router(router, tagged):
    out = []
    with contextlib.redirect_stdout(io.StringIO()):
        for ds, f in tagged:
            out += [(ds, normalise(a)) for a in router.ClassifyFlow(ds, f)]
    return out


def run_legacy_shared(tagged):
    """Pre-fix behaviour: one FlowProcessor/AlertCrafterLogic for every message."""
    fp, ac = FlowProcessor(), AlertCrafterLogic()
    fp.SetAlertCrafter(ac)
    out = []
    for ds, f in tagged:
        fp.ClassifyFlow(f)
        out += [(ds, normalise(a)) for a in ac.alertQueue]
        ac.alertQueue.clear()
    return out


def interleave(a, b, seed):
    """Random interleaving that keeps each dataset's own order."""
    rnd, out, i, j = random.Random(seed), [], 0, 0
    while i < len(a) or j < len(b):
        if j >= len(b) or (i < len(a) and rnd.random() < 0.5):
            out.append(("A", a[i])); i += 1
        else:
            out.append(("B", b[j])); j += 1
    return out


def mutable_objects(root):
    """ids of all mutable objects reachable from root (constants such as classes, enum members
    and immutable values excluded)."""
    seen, stack, found = set(), [root], set()
    while stack:
        o = stack.pop()
        if id(o) in seen or isinstance(o, (str, bytes, int, float, bool, type(None), type, Enum)):
            continue
        seen.add(id(o))
        if not isinstance(o, (tuple, frozenset)) and o.__class__.__name__ != "datetime":
            found.add(id(o))
        if isinstance(o, dict):
            stack += list(o.keys()) + list(o.values())
        elif isinstance(o, (list, set, frozenset, tuple)) or o.__class__.__name__ in ("deque", "Multiset"):
            stack += list(o)
        if hasattr(o, "__dict__") and not callable(o):
            # effective attributes: instance ones and class-level ones not overridden per instance
            names = set(vars(o)) | {n for n, v in vars(type(o)).items()
                                    if not n.startswith("__") and not callable(v)
                                    and not isinstance(v, (staticmethod, classmethod, property))}
            stack += [getattr(o, n) for n in names]
    return found


class DatasetIsolationTests(TestCase):
    def setUp(self):
        self.router = DatasetRouter()

    def state(self, ds):
        return self.router.datasets[ds]

    def test_each_dataset_has_its_own_state(self):
        run_router(self.router, [("A", flow(0, SCANNER, 1)), ("B", flow(0, SCANNER, 2))])
        a, b = self.state("A"), self.state("B")
        self.assertIsNot(a.processor, b.processor)
        self.assertIsNot(a.alertCrafter, b.alertCrafter)
        self.assertIs(a.processor.alertCrafter, a.alertCrafter)
        self.assertIs(b.processor.alertCrafter, b.alertCrafter)
        shared = mutable_objects((a.processor, a.alertCrafter)) & mutable_objects((b.processor, b.alertCrafter))
        self.assertEqual(shared, set(), "mutable analysis state shared between datasets")

    def test_flows_of_one_dataset_do_not_modify_another(self):
        run_router(self.router, [("B", f) for f in generated_dataset(2, n=200)])
        b = self.state("B")
        before = pickle.dumps((b.processor.flowData, b.alertCrafter.simplifiedAlertList, b.alertCrafter.alertQueue))
        run_router(self.router, [("A", f) for f in generated_dataset(1, n=400)])
        after = pickle.dumps((b.processor.flowData, b.alertCrafter.simplifiedAlertList, b.alertCrafter.alertQueue))
        self.assertEqual(before, after)

    def test_alert_deduplication_is_per_dataset(self):
        scan = [flow(k * 0.01, SCANNER, 2000 + k) for k in range(12)]   # > 10 ports in 1 s
        alone = run_router(DatasetRouter(), [("A", f) for f in scan])
        self.assertTrue(any('"PORT_SCAN"' in a for _, a in alone))
        both = run_router(self.router, interleave(scan, scan, seed=3))
        self.assertEqual([a for d, a in both if d == "A"], [a for _, a in alone])
        self.assertEqual([a for d, a in both if d == "B"], [a for _, a in alone])
        # the old shared de-duplication suppressed dataset B's identical alerts
        legacy = run_legacy_shared(interleave(scan, scan, seed=3))
        self.assertLess(len(legacy), len(both))

    def test_identical_ips_in_different_datasets_do_not_interfere(self):
        a = [flow(k * 0.05, SCANNER, 3000 + k) for k in range(8)]   # 8 ports each, below the
        b = [flow(k * 0.05, SCANNER, 4000 + k) for k in range(8)]   # 1 s threshold of 10
        tagged = interleave(a, b, seed=4)
        self.assertEqual(run_router(self.router, tagged), [])
        self.assertEqual(len(self.state("A").processor.flowData.IPRegistry[SCANNER].PortList[0].distinct_elements()), 8)
        # shared state merged the scanner's ports (16 > 10) into a false PORT_SCAN
        self.assertTrue(any('"PORT_SCAN"' in x for _, x in run_legacy_shared(tagged)))

    def test_isolated_and_interleaved_results_are_identical(self):
        a, b = generated_dataset(11), generated_dataset(12)
        alone_a = [x for _, x in run_router(DatasetRouter(), [("A", f) for f in a])]
        alone_b = [x for _, x in run_router(DatasetRouter(), [("B", f) for f in b])]
        self.assertTrue(alone_a and alone_b, "test data must produce detections")
        for seed in (1, 2, 3):
            with self.subTest(interleaving=seed):
                both = run_router(DatasetRouter(), interleave(a, b, seed))
                self.assertEqual([x for d, x in both if d == "A"], alone_a)
                self.assertEqual([x for d, x in both if d == "B"], alone_b)
        sequential = run_router(DatasetRouter(), [("A", f) for f in a] + [("B", f) for f in b])
        self.assertEqual([x for d, x in sequential if d == "B"], alone_b)
        legacy = run_legacy_shared(interleave(a, b, 1))
        self.assertNotEqual(sorted(x for _, x in legacy), sorted(alone_a + alone_b))

    def test_single_dataset_matches_previous_single_state_processing(self):
        flows = generated_dataset(21)
        routed = run_router(self.router, [("only", f) for f in flows])
        self.assertTrue(routed)
        self.assertEqual([x for _, x in routed], [x for _, x in run_legacy_shared([("only", f) for f in flows])])

    def test_dataset_id_from_headers(self):
        self.assertIsNone(DatasetIdFromHeaders(None))
        self.assertIsNone(DatasetIdFromHeaders([]))
        self.assertIsNone(DatasetIdFromHeaders([("netguard-flow-id", b"x")]))
        self.assertIsNone(DatasetIdFromHeaders([(DATASET_ID_HEADER, b"")]))
        self.assertEqual(DatasetIdFromHeaders([("netguard-flow-id", b"x"), (DATASET_ID_HEADER, b"nfr03-a")]), "nfr03-a")

    def test_messages_without_dataset_id_share_the_default_state(self):
        # compatibility: header-less messages behave exactly as before (one common state)
        a = [flow(k * 0.05, SCANNER, 3000 + k) for k in range(8)]
        b = [flow(k * 0.05, SCANNER, 4000 + k) for k in range(8)]
        tagged = [(None, f) for _, f in interleave(a, b, seed=4)]
        self.assertEqual(run_router(self.router, tagged), run_legacy_shared(tagged))
        run_router(self.router, [("nfr03-a", flow(0, SCANNER, 1))])
        self.assertEqual(set(self.router.datasets), {None, "nfr03-a"})
        self.assertEqual(set(self.state("nfr03-a").processor.flowData.IPRegistry[SCANNER].PortList[0].distinct_elements()), {1})
        self.assertEqual(set(self.state(None).processor.flowData.IPRegistry[SCANNER].PortList[0].distinct_elements()),
                         set(range(3000, 3008)) | set(range(4000, 4008)))

    def test_receiver_passes_header_dataset_id(self):
        class Msg:
            def __init__(self, headers): self._h = headers
            def error(self): return None
            def value(self): return json.dumps(asdict(flow(0, SCANNER, 1))).encode()
            def headers(self): return self._h
        class Consumer:
            def __init__(self, msgs): self.msgs = msgs
            def poll(self, timeout): return self.msgs.pop(0)
            def commit(self, message): pass
        receiver = FlowReceiver.__new__(FlowReceiver)
        receiver.consumer = Consumer([Msg([(DATASET_ID_HEADER, b"ds-1")]), Msg(None), Msg([(DATASET_ID_HEADER, b"ds-2")])])
        ds, f = receiver.receive_with_dataset()
        self.assertEqual((ds, f.src_ip), ("ds-1", SCANNER))
        self.assertEqual(receiver.receive_with_dataset()[0], None)
        self.assertEqual(receiver.receive().src_ip, SCANNER)   # previous API still returns the flow


class DatasetLifecycleTests(TestCase):
    def setUp(self):
        self.now = 0.0
        self.router = DatasetRouter(idleTimeoutSeconds=600, clock=lambda: self.now)

    def classify(self, ds, t=0.0):
        with contextlib.redirect_stdout(io.StringIO()):
            self.router.ClassifyFlow(ds, flow(t, SCANNER, 1))

    def test_idle_dataset_state_is_dropped(self):
        self.classify("old"); self.classify(None)
        self.now = 500; self.classify("active")
        self.now = 700
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.router.EvictIdle(), ["old"])
        self.assertEqual(set(self.router.datasets), {None, "active"})

    def test_active_dataset_is_never_dropped(self):
        for minute in range(1, 120):
            self.now = minute * 60
            self.classify("active", t=minute)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.router.EvictIdle(), [])
        self.assertIn("active", self.router.datasets)

    def test_default_state_is_never_dropped(self):
        self.classify(None)
        self.now = 10 ** 6
        with contextlib.redirect_stdout(io.StringIO()):
            self.router.EvictIdle()
        self.assertIn(None, self.router.datasets)

    def test_dataset_returning_after_eviction_starts_fresh(self):
        self.classify("ds")
        first = self.router.datasets["ds"]
        self.now = 1000
        with contextlib.redirect_stdout(io.StringIO()):
            self.router.EvictIdle()
        self.classify("ds", t=1)
        self.assertIsNot(self.router.datasets["ds"], first)
        self.assertEqual(len(self.router.datasets["ds"].processor.flowData.flowQueues[0]), 1)


if __name__ == "__main__":
    main()
