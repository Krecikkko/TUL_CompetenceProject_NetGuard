#!/usr/bin/env python3
"""Throughput benchmark of the flow-dataset import path (NFR01: 5,000 flows/s).

Writes the same dataset shape as scripts/system-test/importer_capacity.py
(5 minutes of event time at 5,000 flows/s, default 1.5 million flows), then
imports it once and prints flows/s. Without --kafka the publisher uses a
producer that discards messages, which isolates the importer's own CPU cost.

Usage: bench_dataset.py [--flows N] [--kafka HOST:PORT] [--kafka-key MODE] [--topic T] [--workers N]
                        [--keep FILE]
"""
from __future__ import annotations

import argparse
import random
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from netguard_ingest.config import IngestionConfig  # noqa: E402
from netguard_ingest.kafka_sink import KafkaFlowPublisher  # noqa: E402
from netguard_ingest.pipeline import ingest_flow_dataset  # noqa: E402

SERVICE = "127.1.1.1"


class DiscardProducer:
    def produce(self, topic, key=None, value=None, headers=None, on_delivery=None, partition=None):
        if on_delivery is not None:
            on_delivery(None, None)

    def poll(self, timeout=0):
        return 0

    def flush(self, timeout=None):
        return 0


def write_dataset(path: Path, total: int) -> None:
    r, base = random.Random(7), datetime(2026, 4, 1, tzinfo=timezone.utc)
    with open(path, "w") as f:
        n = 0
        while n < total:
            t = (base + timedelta(seconds=n / 5000)).isoformat(timespec="microseconds").replace("+00:00", "Z")

            def put(src, sport, dst, dport, proto, packets, size, flags):
                f.write('{"start_time":"%s","duration_ms":0,"src_ip":"%s","src_port":%d,"dst_ip":"%s",'
                        '"dst_port":%d,"protocol":"%s","packets":%d,"bytes":%d,"tcp_flags":%s}\n'
                        % (t, src, sport, dst, dport, proto, packets, size, flags))
            if n % 5000 < 12 and n % 5000 % 2 == 0:
                for port in range(12):
                    put(f"172.16.{n // 5000 // 250}.{n // 5000 % 250 + 1}", 5000, SERVICE, 1000 + port,
                        "UDP", 1, 60, "null")
                n += 12
                continue
            c = r.randrange(5000)
            client = f"10.{10 + c // 2500}.{c % 2500 // 250}.{c % 250 + 1}"
            put(client, 32768 + n % 28000, SERVICE, 443, "TCP", 6, 1800, 27)
            put(SERVICE, 443, client, 32768 + n % 28000, "TCP", 9, 9000, 27)
            n += 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--flows", type=int, default=1_500_000)
    ap.add_argument("--kafka")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--kafka-key", default="dataset")
    ap.add_argument("--topic", default="flows.normalized")
    ap.add_argument("--keep", type=Path, help="reuse/keep the dataset at this path")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = args.keep or Path(tmp) / "bench.jsonl"
        if not path.exists():
            write_dataset(path, args.flows)
        config = IngestionConfig(output_root=Path(tmp) / "out", kafka_key=args.kafka_key)
        if args.workers is not None:
            config.workers = args.workers
        publisher = (KafkaFlowPublisher(args.kafka, args.topic, key_mode=args.kafka_key) if args.kafka
                     else KafkaFlowPublisher("discard", producer=DiscardProducer()))
        t0 = time.perf_counter()
        result = ingest_flow_dataset(path, config, publisher)
        wall = time.perf_counter() - t0
        n = result.report["flows"]["normalized"]
        print(f"status={result.status} flows={n} wall_s={wall:.1f} flows_per_s={n / wall:.0f} "
              f"kafka_delivered={result.report['kafka'].get('delivered')}")
        return 0 if result.status == "COMPLETED" and n == args.flows else 1


if __name__ == "__main__":
    sys.exit(main())
