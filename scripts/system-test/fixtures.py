#!/usr/bin/env python3
"""Deterministic, offline test data for the NetGuard system test campaign (DS-01 ... DS-07).

This is a fixture generator, NOT the traffic simulator required by F14: it writes files that
are imported by the normal pcap-importer and it never sends a packet. All addresses are
private/reserved laboratory addresses.

Usage: fixtures.py <output-dir>          writes the datasets and <output-dir>/manifest.json

Ground truth comes from the scenario definitions in this file (who does what, when), never
from detector output. Every record carries a `scenario_label`; the importer keeps it in
provenance only, it is never published to the detector.

Traffic model: the importer extracts unidirectional flows, so one connection is written as two
records, client->server and server->client, each with the OR of the TCP flags it would carry.
"""
import hashlib
import json
import random
import struct
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

T0 = datetime(2026, 1, 10, 12, 0, 0, tzinfo=timezone.utc)
FIN, SYN, RST, PSH, ACK = 1, 2, 4, 8, 16
# Config.serviceIp: the only address the analysis module treats as "the monitored service".
CONFIGURED_SERVICE = "127.1.1.1"
OTHER_SERVICE = "10.20.0.5"
BLOCK_S = 120           # evaluation unit, see docs/testing/TEST_DATA_MANIFEST.md
SCENARIOS = ("PORT_SCAN", "DOS_LIKE", "BRUTE_FORCE_LIKE", "ABNORMAL_CONNECTION_PATTERN")


def ts(seconds):
    return (T0 + timedelta(seconds=seconds)).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Traffic:
    def __init__(self, seed, server=CONFIGURED_SERVICE):
        self.r = random.Random(seed)
        self.server = server
        self.rows = []

    def flow(self, t, dur, src, sport, dst, dport, packets, size, flags, label, proto="TCP"):
        dur = 0 if packets == 1 else dur  # the importer rejects single-packet flows with a duration
        self.rows.append({"start_time": ts(t), "duration_ms": round(dur * 1000, 3), "src_ip": src,
                          "src_port": sport, "dst_ip": dst, "dst_port": dport, "protocol": proto,
                          "packets": packets, "bytes": size, "tcp_flags": flags, "scenario_label": label})

    def port(self):
        return self.r.randint(32768, 60999)

    def conn(self, t, client, dport, dur, label, up=2000, down=20000, server=None, reply=SYN | ACK | PSH | FIN,
             flags=SYN | ACK | PSH | FIN):
        """One TCP connection: request flow and (unless reply is None) response flow."""
        server, sport = server or self.server, self.port()
        least = lambda f: 1 if f in (SYN, RST | ACK) else 4  # packets needed to carry these flags
        self.flow(t, dur, client, sport, server, dport, max(least(flags), up // 700), up, flags, label)
        if reply is not None:
            self.flow(t + 0.0005, max(0.0, dur - 0.0005), server, dport, client, sport,
                      max(least(reply), down // 1200), down, reply, label)

    # ---------------------------------------------------------------- normal background
    def normal(self, start, seconds, clients=20, label="NORMAL"):
        """Office-like browsing: a client loads a page every ~8 s, using 1-6 parallel connections
        (six per host is the usual browser limit), plus DNS lookups."""
        for c in range(clients):
            ip, t = f"10.10.0.{10 + c}", start + self.r.uniform(0, 8)
            while t < start + seconds - 2:
                self.flow(t, 0.004, ip, self.port(), "10.10.0.2", 53, 1, 70, None, label, "UDP")
                for _ in range(self.r.randint(1, 6)):
                    self.conn(t + self.r.uniform(0.01, 0.3), ip, self.r.choice((443, 443, 443, 80)),
                              self.r.uniform(0.05, 1.2), label, self.r.randint(600, 4000), self.r.randint(2000, 90000))
                t += self.r.expovariate(1 / 8)

    # ---------------------------------------------------------------- anomalies (each < 60 s)
    def port_scan(self, t, attacker, ports, rate, label="PORT_SCAN"):
        for i, p in enumerate(self.r.sample(range(1, 10000), ports)):
            self.conn(t + i / rate, attacker, p, 0.0008, label, 60, 60, reply=RST | ACK, flags=SYN)

    def http_flood(self, t, attacker, rate, seconds, label="DOS_LIKE"):
        for i in range(int(rate * seconds)):
            self.conn(t + i / rate, attacker, 80, self.r.uniform(0.005, 0.05), label, 900, 1500)

    def slow_connections(self, t, attacker, count, label="DOS_LIKE"):
        """Connections opened quickly, held for 40 s, never closed by either side."""
        for i in range(count):
            self.conn(t + i * 0.01, attacker, 80, 40, label, 1200, 400, reply=SYN | ACK, flags=SYN | ACK)

    def syn_flood(self, t, attacker, rate, seconds, label="DOS_LIKE"):
        for i in range(int(rate * seconds)):
            self.conn(t + i / rate, attacker, 80, 0, label, 60, 0, reply=None, flags=SYN)

    def distributed_flood(self, t, sources, rate, seconds, label="DOS_LIKE"):
        """Same total volume as http_flood, spread over many sources: the target sees the flood."""
        for i in range(int(rate * seconds)):
            self.conn(t + i / rate, f"10.66.{i % sources // 250}.{i % sources % 250 + 1}", 80, 0.02, label, 900, 1500)

    def brute_force(self, t, attacker, rate, seconds, label="BRUTE_FORCE_LIKE"):
        """Repeated short connections to one login service, closed by the server each time."""
        for i in range(int(rate * seconds)):
            self.conn(t + i / rate, attacker, 22, 0.08, label, 1500, 1800, reply=SYN | ACK | PSH | FIN)

    def surge(self, t, factor, seconds, label="ABNORMAL_CONNECTION_PATTERN"):
        """The usual clients suddenly open `factor` times the usual number of connections
        (baseline is about 9 connections/s over 20 clients)."""
        for i in range(int(9 * factor * seconds)):
            self.conn(t + i / (9 * factor), f"10.10.0.{10 + i % 20}", 443, 0.1, label, 1500, 9000)

    def fan_out(self, t, host, destinations, seconds, label="ABNORMAL_CONNECTION_PATTERN"):
        """One host that normally talks to two servers contacts many internal hosts."""
        for i in range(destinations):
            self.conn(t + i * seconds / destinations, host, 445, 0.1, label, 900, 900, server=f"10.40.{i // 250}.{i % 250 + 1}")

    def transfer(self, t, host, gigabytes, seconds, label="ABNORMAL_CONNECTION_PATTERN"):
        n = int(gigabytes * 20)
        for i in range(n):
            self.conn(t + i * seconds / n, host, 443, 0.5, label, 50_000_000, 4000)

    def sorted_rows(self):
        return sorted(self.rows, key=lambda r: (r["start_time"], r["src_ip"], r["src_port"] or 0))


def scenario_dataset(seed, build, server=CONFIGURED_SERVICE):
    """60 s normal lead-in, the anomaly at t=65 s, normal traffic up to t=180 s."""
    t = Traffic(seed, server)
    t.normal(0, 180)
    if build:
        build(t)
    return t.sorted_rows()


def evaluation_dataset(seed, server):
    """80 minutes in 40 blocks of 120 s: 16 blocks hold one anomaly each (4 per type, different
    shapes), 24 are normal. The anomaly starts 5 s into its block and ends within 60 s, so every
    analysis window is empty again before the next block. Block order is shuffled by the seed."""
    t = Traffic(seed, server)
    t.normal(0, 40 * BLOCK_S)
    r = t.r
    atk = lambda: f"10.66.200.{r.randint(1, 250)}"
    episodes = [
        ("PORT_SCAN", "fast scan", lambda s, a: t.port_scan(s, a, 1000, r.uniform(80, 200))),
        ("PORT_SCAN", "medium scan", lambda s, a: t.port_scan(s, a, 300, r.uniform(10, 20))),
        ("PORT_SCAN", "slow scan", lambda s, a: t.port_scan(s, a, 100, r.uniform(2, 3))),
        ("PORT_SCAN", "fast scan", lambda s, a: t.port_scan(s, a, 500, r.uniform(80, 200))),
        ("DOS_LIKE", "HTTP flood, one source", lambda s, a: t.http_flood(s, a, r.randint(400, 800), 10)),
        ("DOS_LIKE", "held-open connections", lambda s, a: t.slow_connections(s, a, r.randint(350, 600))),
        ("DOS_LIKE", "SYN flood, one source", lambda s, a: t.syn_flood(s, a, r.randint(400, 800), 10)),
        ("DOS_LIKE", "HTTP flood, 200 sources", lambda s, a: t.distributed_flood(s, 200, r.randint(400, 800), 10)),
        ("BRUTE_FORCE_LIKE", "fast attempts", lambda s, a: t.brute_force(s, a, r.uniform(8, 15), 30)),
        ("BRUTE_FORCE_LIKE", "fast attempts", lambda s, a: t.brute_force(s, a, r.uniform(8, 15), 30)),
        ("BRUTE_FORCE_LIKE", "medium attempts", lambda s, a: t.brute_force(s, a, r.uniform(3, 5), 40)),
        ("BRUTE_FORCE_LIKE", "slow attempts", lambda s, a: t.brute_force(s, a, r.uniform(1.5, 2), 50)),
        ("ABNORMAL_CONNECTION_PATTERN", "20x connection surge", lambda s, a: t.surge(s, 20, 30)),
        ("ABNORMAL_CONNECTION_PATTERN", "5x connection surge", lambda s, a: t.surge(s, 5, 40)),
        ("ABNORMAL_CONNECTION_PATTERN", "internal fan-out", lambda s, a: t.fan_out(s, a, 400, 40)),
        ("ABNORMAL_CONNECTION_PATTERN", "3 GB upload", lambda s, a: t.transfer(s, a, 3, 30)),
    ]
    # first four blocks stay normal so both methods can build a baseline
    slots = sorted(r.sample(range(4, 40), len(episodes)))
    r.shuffle(episodes)
    labels = [{"block": b, "label": "NORMAL", "shape": None, "attacker": None} for b in range(40)]
    for slot, (label, shape, build) in zip(slots, episodes):
        attacker = atk()
        build(slot * BLOCK_S + 5, attacker)
        labels[slot] = {"block": slot, "label": label, "shape": shape,
                        "attacker": attacker if label != "ABNORMAL_CONNECTION_PATTERN" and "200 sources" not in shape
                        else None}
    return t.sorted_rows(), labels


def write_pcap(path):
    """Seven hand-built packets whose flows are known exactly (TC-003 reference)."""
    def ip4(a): return bytes(int(x) for x in a.split("."))
    def tcp(src, sp, dst, dp, flags, payload=b""):
        seg = struct.pack("!HHIIBBHHH", sp, dp, 1, 1, 5 << 4, flags, 1024, 0, 0) + payload
        return ipv4(src, dst, 6, seg)
    def udp(src, sp, dst, dp, payload): return ipv4(src, dst, 17, struct.pack("!HHHH", sp, dp, 8 + len(payload), 0) + payload)
    def ipv4(src, dst, proto, seg):
        return (b"\x02" * 12 + b"\x08\x00" + struct.pack("!BBHHHBBH", 0x45, 0, 20 + len(seg), 1, 0, 64, proto, 0)
                + ip4(src) + ip4(dst) + seg)
    c, s, base = "10.10.0.10", "10.20.0.5", int(T0.timestamp())
    pk = [(0, tcp(c, 40000, s, 443, SYN)), (1000, tcp(s, 443, c, 40000, SYN | ACK)), (2000, tcp(c, 40000, s, 443, ACK)),
          (5000, tcp(c, 40000, s, 443, PSH | ACK, b"x" * 100)), (250000, tcp(c, 40000, s, 443, FIN | ACK)),
          (300000, udp(c, 40001, "10.10.0.2", 53, b"q" * 30)),
          (400000, ipv4(c, s, 1, b"\x08\x00\x00\x00\x00\x01\x00\x01" + b"p" * 24))]
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for us, data in pk:
            f.write(struct.pack("<IIII", base, us, len(data), len(data)) + data)


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":")) + "\n")


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    entries = []

    def add(ds, name, rows, seed, label, expected, role="functional", server=CONFIGURED_SERVICE, **extra):
        write_jsonl(out / f"{name}.jsonl", rows)
        entries.append({"id": ds, "file": f"{name}.jsonl", "format": "jsonl (netguard-native profile)", "seed": seed,
                        "records": len(rows), "label": label, "expected_type": expected, "role": role,
                        "monitored_service": server, **extra})

    atk = "10.66.200.7"
    interval = [ts(65), ts(125)]
    spec = {  # name -> (dataset id, label, builder)
        "port-scan": ("DS-02", "PORT_SCAN", lambda t: t.port_scan(65, atk, 500, 50)),
        "dos-http-flood": ("DS-03", "DOS_LIKE", lambda t: t.http_flood(65, atk, 600, 10)),
        "dos-held-open": ("DS-03", "DOS_LIKE", lambda t: t.slow_connections(65, atk, 500)),
        "dos-syn-flood": ("DS-03", "DOS_LIKE", lambda t: t.syn_flood(65, atk, 600, 10)),
        "dos-distributed": ("DS-03", "DOS_LIKE", lambda t: t.distributed_flood(65, 200, 600, 10)),
        "brute-force": ("DS-04", "BRUTE_FORCE_LIKE", lambda t: t.brute_force(65, atk, 10, 30)),
        "abnormal-surge": ("DS-05", "ABNORMAL_CONNECTION_PATTERN", lambda t: t.surge(65, 20, 30)),
        "abnormal-transfer": ("DS-05", "ABNORMAL_CONNECTION_PATTERN", lambda t: t.transfer(65, atk, 3, 30)),
        "abnormal-fan-out": ("DS-05", "ABNORMAL_CONNECTION_PATTERN", lambda t: t.fan_out(65, atk, 400, 40)),
    }
    for suffix, server in (("", CONFIGURED_SERVICE), ("-other-service", OTHER_SERVICE)):
        add("DS-01", f"normal{suffix}", scenario_dataset(101, None, server), 101, "NORMAL", None, server=server)
        for i, (name, (ds, label, build)) in enumerate(spec.items()):
            src = None if name in ("dos-distributed", "abnormal-surge") else atk
            add(ds, name + suffix, scenario_dataset(200 + i, build, server), 200 + i, label, label, server=server,
                affected_source=src, affected_destination=None if name == "abnormal-fan-out" else server,
                anomaly_interval=interval)
    for role, seed in (("calibration", 4101), ("evaluation", 9203)):
        for suffix, server in (("", CONFIGURED_SERVICE), ("-other-service", OTHER_SERVICE)):
            rows, labels = evaluation_dataset(seed, server)
            add("DS-QE", f"quality-{role}{suffix}", rows, seed, "MIXED", None, role, server, blocks=labels, block_seconds=BLOCK_S)

    # DS-06: malformed and temporal edge data
    good = scenario_dataset(301, None)[:20]
    write_jsonl(out / "ds06-mixed-valid-invalid.jsonl", good[:10])
    with open(out / "ds06-mixed-valid-invalid.jsonl", "a", encoding="utf-8") as f:
        f.write("{not json\n")
        for key, value in (("src_ip", "999.1.1.1"), ("dst_port", 70000), ("duration_ms", -1), ("start_time", "yesterday"),
                           ("bytes", "many"), ("protocol", "TCPX")):
            f.write(json.dumps({**good[0], key: value}) + "\n")
        f.write(json.dumps({k: v for k, v in good[0].items() if k != "dst_ip"}) + "\n")
    optional = [{k: v for k, v in r.items() if k != "tcp_flags"} for r in good[10:13]]
    write_jsonl(out / "ds06-missing-tcp-flags.jsonl", optional)
    (out / "ds06-empty.jsonl").write_text("")
    (out / "ds06-corrupt.pcap").write_bytes(b"this is not a capture file" * 20)
    (out / "ds06-unsupported.xlsx").write_bytes(b"PK\x03\x04" + b"\0" * 64)
    (out / "ds06-bad-header.csv").write_text("when,who\n1,2\n")
    cols = list(good[0])
    (out / "ds06-valid.csv").write_text("\n".join([",".join(cols)] + [",".join("" if r[c] is None else str(r[c]) for c in cols)
                                                                   for r in good]) + "\n")
    write_pcap(out / "known-packets.pcap")
    data = (out / "known-packets.pcap").read_bytes()
    (out / "ds06-truncated.pcap").write_bytes(data[:-20])
    for name, label in (("ds06-mixed-valid-invalid.jsonl", "10 valid + 8 invalid records"), ("ds06-missing-tcp-flags.jsonl", "optional field absent"),
                        ("ds06-empty.jsonl", "empty input"), ("ds06-corrupt.pcap", "not a capture"), ("ds06-unsupported.xlsx", "unsupported format"),
                        ("ds06-bad-header.csv", "required columns missing"), ("ds06-valid.csv", "20 valid records"),
                        ("ds06-truncated.pcap", "last packet cut"), ("known-packets.pcap", "7 packets, 4 known flows")):
        entries.append({"id": "DS-06", "file": name, "label": label, "role": "functional"})
    for e in entries:
        e["sha256"] = hashlib.sha256((out / e["file"]).read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps(
        {"generator": "scripts/system-test/fixtures.py", "origin": "synthetic, written by the generator; no captured traffic",
         "authorization": "project-owned laboratory data, free to use", "event_time_base": ts(0), "datasets": entries}, indent=1) + "\n")
    print(f"{len(entries)} datasets in {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
