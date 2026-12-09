#!/usr/bin/env python3
"""Split one capture into N disjoint parts for N concurrent importers (NFR03), without changing any packet.

Every packet goes to exactly one part. Packet bytes and timestamps are copied unchanged, so each part keeps the
original relative time. The part is chosen by the connection: a hash of the unordered pair of (address, port)
endpoints plus the IP protocol. The importer builds unidirectional flows from the 5-tuple, so both directions of a
connection, and therefore every flow, stay complete in one part. Hashing the connection instead of the host pair
also spreads one busy client (a DoS source, a scanner) over all parts. Packets without TCP/UDP ports (ICMP,
fragments) use the address pair; non-IP frames are distributed round robin (the importer rejects them anyway).

Usage: split_pcap.py <capture> <out-dir> [--parts 2]     writes <out-dir>/<stem>.part<k>of<N>.pcap and prints a summary
"""
import argparse
import hashlib
import json
import socket
import sys
from pathlib import Path

import dpkt

LINK = {dpkt.pcap.DLT_EN10MB: dpkt.ethernet.Ethernet, dpkt.pcap.DLT_LINUX_SLL: dpkt.sll.SLL}


def ip_layer(linktype, buf):
    try:
        if linktype in LINK:
            data = LINK[linktype](buf).data
        elif linktype in (dpkt.pcap.DLT_RAW, 101, 228, 229):
            data = dpkt.ip.IP(buf) if buf[0] >> 4 == 4 else dpkt.ip6.IP6(buf)
        else:
            return None
    except (dpkt.UnpackError, IndexError, ValueError):
        return None
    return data if isinstance(data, (dpkt.ip.IP, dpkt.ip6.IP6)) else None


def connection_key(ip):
    proto = ip.p if isinstance(ip, dpkt.ip.IP) else ip.nxt
    fragment = isinstance(ip, dpkt.ip.IP) and (ip.mf or ip.offset)
    l4 = ip.data
    if not fragment and isinstance(l4, (dpkt.tcp.TCP, dpkt.udp.UDP)):
        a, b = (ip.src, l4.sport), (ip.dst, l4.dport)
    else:
        a, b = (ip.src, 0), (ip.dst, 0)
    return repr((proto, *sorted((a, b)))).encode()


def split(capture, out_dir, parts):
    capture, out_dir = Path(capture), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(capture, "rb") as f:
        reader = dpkt.pcap.UniversalReader(f)
        linktype = reader.datalink()
        nano = isinstance(reader, dpkt.pcap.Reader) and getattr(reader, "_divisor", 1e6) == 1e9
        paths = [out_dir / f"{capture.stem}.part{k + 1}of{parts}.pcap" for k in range(parts)]
        handles = [open(p, "wb") for p in paths]
        writers = [dpkt.pcap.Writer(h, snaplen=262144, linktype=linktype, nano=nano) for h in handles]
        stats = [{"file": str(p), "packets": 0, "connections": set()} for p in paths]
        rr = 0
        for ts, buf in reader:
            ip = ip_layer(linktype, buf)
            if ip is None:
                k, rr = rr % parts, rr + 1
                key = None
            else:
                key = connection_key(ip)
                k = int.from_bytes(hashlib.sha256(key).digest()[:8], "big") % parts
            writers[k].writepkt(buf, ts=ts)
            stats[k]["packets"] += 1
            if key:
                stats[k]["connections"].add(key)
        for h in handles:
            h.close()
    for s in stats:
        s["connections"] = len(s["connections"])
    return stats


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("capture")
    a.add_argument("out_dir")
    a.add_argument("--parts", type=int, default=2)
    args = a.parse_args()
    if not Path(args.capture).is_file():
        sys.exit(f"missing capture: {args.capture}")
    print(json.dumps(split(args.capture, args.out_dir, args.parts), indent=1))
