"""FlowEvent v1 decoding with validation (contracts/kafka/flow-event.v1.schema.json).

decode_message raises InvalidFlow for any message that does not satisfy the contract, so the service can log and
skip it instead of crashing on it (TC-031, TC-037). The checks mirror the schema: exactly the ten contract fields,
their JSON types, RFC 3339 start_time with a time zone, IPv4/IPv6 addresses, ports 0-65535, the protocol enum,
non-negative counters and tcp_flags 0-255 (null for non-TCP flows).
"""
import ipaddress
import json
import math
from datetime import datetime

import WebData

FIELDS = ("start_time", "duration_ms", "src_ip", "src_port", "dst_ip", "dst_port", "protocol", "packets", "bytes",
          "tcp_flags")
_KEYS = frozenset(FIELDS)
PROTOCOLS = frozenset({"TCP", "UDP", "ICMP", "ICMPV6", "OTHER"})
_ip_cache: dict[str, bool] = {}


class InvalidFlow(ValueError):
    """The message is not a valid FlowEvent v1."""


def _valid_ip(value) -> bool:
    if type(value) is not str:
        return False
    ok = _ip_cache.get(value)
    if ok is None:
        try:
            ipaddress.ip_address(value)
            ok = True
        except ValueError:
            ok = False
        if len(_ip_cache) > 65536:
            _ip_cache.clear()
        _ip_cache[value] = ok
    return ok


def validate(e) -> None:
    if type(e) is not dict:
        raise InvalidFlow(f"FlowEvent must be a JSON object, got {type(e).__name__}")
    if e.keys() != _KEYS:
        missing, extra = sorted(_KEYS - e.keys()), sorted(e.keys() - _KEYS)
        raise InvalidFlow(f"FlowEvent fields: missing {missing}, unexpected {extra}")
    start = e["start_time"]
    if type(start) is not str:
        raise InvalidFlow("start_time must be a string")
    try:
        parsed = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError:
        raise InvalidFlow(f"start_time is not an RFC 3339 date-time: {start[:40]!r}") from None
    if parsed.tzinfo is None:
        raise InvalidFlow(f"start_time has no time zone: {start[:40]!r}")
    d = e["duration_ms"]
    if type(d) not in (int, float) or not (0 <= d < math.inf):
        raise InvalidFlow(f"duration_ms must be a non-negative number: {d!r}")
    for name in ("src_ip", "dst_ip"):
        if not _valid_ip(e[name]):
            raise InvalidFlow(f"{name} is not an IPv4/IPv6 address: {str(e[name])[:60]!r}")
    for name in ("src_port", "dst_port"):
        p = e[name]
        if p is not None and (type(p) is not int or not 0 <= p <= 65535):
            raise InvalidFlow(f"{name} must be null or an integer 0-65535: {p!r}")
    if type(e["protocol"]) is not str or e["protocol"] not in PROTOCOLS:
        raise InvalidFlow(f"protocol must be one of {sorted(PROTOCOLS)}: {str(e['protocol'])[:20]!r}")
    for name in ("packets", "bytes"):
        if type(e[name]) is not int or e[name] < 0:
            raise InvalidFlow(f"{name} must be a non-negative integer: {e[name]!r}")
    f = e["tcp_flags"]
    if f is not None and (type(f) is not int or not 0 <= f <= 255 or e["protocol"] != "TCP"):
        raise InvalidFlow(f"tcp_flags must be null, or 0-255 for TCP flows: {f!r}")


def decode_message(msg) -> WebData.WebRecordData:
    raw = msg.value()
    if raw is None:
        raise InvalidFlow("empty message")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as ex:
        raise InvalidFlow(f"not JSON: {ex}") from None
    validate(data)
    return WebData.WebRecordData(**data)
