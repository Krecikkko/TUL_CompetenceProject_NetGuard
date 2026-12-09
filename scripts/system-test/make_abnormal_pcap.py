#!/usr/bin/env python3
"""SYNTHETIC TEST DATA: deterministic laboratory PCAPs for the PCAP scenarios (scenarios.json).

It only writes a file: it opens no socket, sends nothing and contacts no system. All addresses are from the
benchmarking range 198.18.0.0/15 (RFC 2544), which is never routed. The packets are complete Ethernet/IPv4/TCP frames
with valid checksums, so the real pcap-importer decodes them and builds the flows itself. Event time starts at
2026-01-10 12:00:00 UTC (t = 0). The service is 198.18.0.10 in every kind.

--kind abnormal (default; abnormal-surge.pcap, byte-identical to the Phase 2 file):
  0 - 300 s   baseline: about 4 HTTPS connections per second from 40 clients to the service 198.18.0.10:443
  300 - 310 s surge:    about 40 connections per second with 20 kB responses, from 200 other clients
  310 - 360 s baseline again
  Each client opens at most a few connections per second, so the per-host rules (port scan, DoS, brute force) are
  not the intended trigger; whatever they still report is an observation of the scenario.
--kind normal (normal-baseline.pcap): benign control without any anomaly: 0 - 360 s about 8 HTTPS connections per
  second from 40 clients (Poisson arrivals, 0.2 connections per second and client), complete connections.
--kind brute (brute-force-lab.pcap): the normal baseline for 0 - 120 s, and from 60 s to 90 s one client,
  198.19.66.6, makes 10 login attempts per second to 198.18.0.10:22: each attempt is a short TCP connection (about
  40 ms) with a small request and a small rejection answer, closed by the service. 300 attempts in total.

Usage: make_abnormal_pcap.py [--kind abnormal|normal|brute] <output.pcap>   the same file, byte for byte, every run
"""
import random
import struct
import sys
from pathlib import Path

T0 = 1768046400          # 2026-01-10T12:00:00Z
SERVICE, PORT = "198.18.0.10", 443
BASELINE = [f"198.18.1.{i}" for i in range(1, 41)]
SURGE = [f"198.19.2.{i}" for i in range(1, 201)]
SURGE_START, SURGE_END, END = 300.0, 310.0, 360.0
FIN, SYN, PSH, ACK = 1, 2, 8, 16
MSS = 1460


def checksum(data):
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack(f"!{len(data) // 2}H", data))
    s = (s >> 16) + (s & 0xFFFF)
    return ~(s + (s >> 16)) & 0xFFFF


def ip(a):
    return bytes(int(x) for x in a.split("."))


def frame(src, sport, dst, dport, seq, ack, flags, payload=b""):
    tcp = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 5 << 4, flags, 65535, 0, 0) + payload
    pseudo = ip(src) + ip(dst) + struct.pack("!BBH", 0, 6, len(tcp))
    tcp = tcp[:16] + struct.pack("!H", checksum(pseudo + tcp)) + tcp[18:]
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), 0, 0x4000, 64, 6, 0, ip(src), ip(dst))
    hdr = hdr[:10] + struct.pack("!H", checksum(hdr)) + hdr[12:]
    return b"\x02\0\0\0\0\x02" + b"\x02\0\0\0\0\x01" + b"\x08\x00" + hdr + tcp


def connection(t, client, cport, request, response, port=PORT, server_closes=False, think=0.0):
    """Packets (time, frame) of one complete TCP connection client -> service. server_closes: the service sends the
    first FIN (a rejected login); think: seconds the service needs before it answers."""
    c, s, rtt = 1000, 5000, 0.002
    out = [(t, frame(client, cport, SERVICE, port, c, 0, SYN)),
           (t + rtt / 2, frame(SERVICE, port, client, cport, s, c + 1, SYN | ACK)),
           (t + rtt, frame(client, cport, SERVICE, port, c + 1, s + 1, ACK)),
           (t + rtt + 0.0001, frame(client, cport, SERVICE, port, c + 1, s + 1, PSH | ACK, b"q" * request))]
    c += 1 + request
    s += 1
    at = t + rtt * 1.5 + think
    for i in range(0, response, MSS):
        chunk = min(MSS, response - i)
        out.append((at, frame(SERVICE, port, client, cport, s, c, ACK | (PSH if i + chunk >= response else 0), b"r" * chunk)))
        s += chunk
        at += 0.0002
    if server_closes:
        out += [(at + 0.001, frame(SERVICE, port, client, cport, s, c, FIN | ACK)),
                (at + 0.0015, frame(client, cport, SERVICE, port, c, s + 1, FIN | ACK)),
                (at + 0.002, frame(SERVICE, port, client, cport, s + 1, c + 1, ACK))]
        return out
    out += [(at + 0.001, frame(client, cport, SERVICE, port, c, s, FIN | ACK)),
            (at + 0.0015, frame(SERVICE, port, client, cport, s, c + 1, FIN | ACK)),
            (at + 0.002, frame(client, cport, SERVICE, port, c + 1, s + 1, ACK))]
    return out


def packets(seed=20260110):
    r, out, t = random.Random(seed), [], 0.0
    while t < END:  # baseline: Poisson arrivals, 4 per second
        if not SURGE_START <= t < SURGE_END:
            out += connection(t, r.choice(BASELINE), r.randint(32768, 60999), r.randint(200, 400), r.randint(800, 2400))
        t += r.expovariate(4.0)
    t = SURGE_START
    while t < SURGE_END:  # surge: 40 per second, larger responses
        out += connection(t, r.choice(SURGE), r.randint(32768, 60999), r.randint(200, 400), r.randint(18000, 22000))
        t += r.expovariate(40.0)
    return sorted(out, key=lambda p: p[0])


ATTACKER, LOGIN_PORT = "198.19.66.6", 22


def baseline(r, end, rate=8.0):
    """Benign HTTPS connections, Poisson arrivals at `rate` per second, from the 40 baseline clients."""
    out, t = [], 0.0
    while t < end:
        out += connection(t, r.choice(BASELINE), r.randint(32768, 60999), r.randint(200, 400), r.randint(800, 2400))
        t += r.expovariate(rate)
    return out


def normal_packets(seed=20260111):
    r = random.Random(seed)
    return sorted(baseline(r, END), key=lambda p: p[0])


def brute_packets(seed=20260112, start=60.0, seconds=30.0, rate=10.0):
    r = random.Random(seed)
    out = baseline(r, 120.0)
    for i in range(int(seconds * rate)):  # one rejected login attempt every 100 ms
        out += connection(start + i / rate, ATTACKER, 40000 + i, r.randint(280, 320), r.randint(60, 90),
                          port=LOGIN_PORT, server_closes=True, think=0.03)
    return sorted(out, key=lambda p: p[0])


KINDS = {"abnormal": packets, "normal": normal_packets, "brute": brute_packets}


def write(path, kind="abnormal"):
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))  # pcap, microseconds, Ethernet
        for t, data in KINDS[kind]():
            us = round(t * 1e6)
            f.write(struct.pack("<IIII", T0 + us // 1_000_000, us % 1_000_000, len(data), len(data)) + data)


if __name__ == "__main__":
    argv = sys.argv[1:]
    kind = "abnormal"
    if len(argv) == 3 and argv[0] == "--kind" and argv[1] in KINDS:
        kind, argv = argv[1], argv[2:]
    if len(argv) != 1:
        sys.exit(__doc__)
    Path(argv[0]).parent.mkdir(parents=True, exist_ok=True)
    write(argv[0], kind)
    print(argv[0])
