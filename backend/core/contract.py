"""Validation of Kafka messages against the shared contracts (contracts/kafka/*.v1.schema.json).

The checks below implement the two schemas field by field (they run for every message, so they avoid the cost of a
full JSON-Schema validation). When a check fails and the schema file is mounted (/contracts), the jsonschema
validator of that schema provides the detailed message as well. Raises ContractError for an invalid message.
"""
import ipaddress
import json
import math
from datetime import datetime
from pathlib import Path


class ContractError(ValueError):
    """The message violates the contract; it can never become valid by retrying."""


FLOW_FIELDS = frozenset(("start_time", "duration_ms", "src_ip", "src_port", "dst_ip", "dst_port", "protocol",
                         "packets", "bytes", "tcp_flags"))
DETECTION_FIELDS = frozenset(("type", "method", "rule_id", "severity", "confidence", "src_ip", "dst_ip", "timestamp",
                              "window_start", "duration_seconds", "features", "explanation"))
PROTOCOLS = frozenset(("TCP", "UDP", "ICMP", "ICMPV6", "OTHER"))
TYPES = frozenset(("PORT_SCAN", "DOS_LIKE", "BRUTE_FORCE_LIKE", "ABNORMAL_CONNECTION_PATTERN"))
METHODS = frozenset(("RULE", "STATISTICAL", "ML"))
SEVERITIES = frozenset(("LOW", "MEDIUM", "HIGH", "CRITICAL"))
SCHEMA_DIR = Path("/contracts/kafka")
_ip_cache: dict = {}
_validators: dict = {}


def _detail(schema_name, event):
    """First jsonschema error for the message (for the log), if the schema is available."""
    try:
        if schema_name not in _validators:
            from jsonschema import Draft202012Validator, FormatChecker
            schema = json.loads((SCHEMA_DIR / schema_name).read_text())
            _validators[schema_name] = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = list(_validators[schema_name].iter_errors(event))
        if errors:
            e = errors[0]
            return f"{'.'.join(map(str, e.absolute_path)) or '$'}: {e.message[:200]}"
    except Exception:  # schema not mounted: the field check's message is enough
        pass
    return None


def _ip(v):
    if type(v) is not str:
        return False
    ok = _ip_cache.get(v)
    if ok is None:
        try:
            ipaddress.ip_address(v)
            ok = True
        except ValueError:
            ok = False
        if len(_ip_cache) > 65536:
            _ip_cache.clear()
        _ip_cache[v] = ok
    return ok


def parse_time(value, field):
    if type(value) is not str:
        raise ContractError(f"{field} must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ContractError(f"{field} is not an RFC 3339 date-time: {value[:40]!r}") from None
    if parsed.tzinfo is None:
        raise ContractError(f"{field} must include a timezone offset: {value[:40]!r}")
    return parsed


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _check_flow(e):
    if type(e) is not dict:
        raise ContractError(f"FlowEvent must be a JSON object, got {type(e).__name__}")
    if e.keys() != FLOW_FIELDS:
        raise ContractError(f"FlowEvent fields: missing {sorted(FLOW_FIELDS - e.keys())}, unexpected {sorted(e.keys() - FLOW_FIELDS)}")
    parse_time(e["start_time"], "start_time")
    if not _number(e["duration_ms"]) or e["duration_ms"] < 0:
        raise ContractError("duration_ms must be a non-negative number")
    for f in ("src_ip", "dst_ip"):
        if not _ip(e[f]):
            raise ContractError(f"{f} is not an IPv4/IPv6 address")
    for f in ("src_port", "dst_port"):
        p = e[f]
        if p is not None and (type(p) is not int or not 0 <= p <= 65535):
            raise ContractError(f"{f} must be null or an integer 0-65535")
    if type(e["protocol"]) is not str or e["protocol"] not in PROTOCOLS:
        raise ContractError(f"protocol must be one of {sorted(PROTOCOLS)}")
    for f in ("packets", "bytes"):
        if type(e[f]) is not int or e[f] < 0:
            raise ContractError(f"{f} must be a non-negative integer")
    fl = e["tcp_flags"]
    if fl is not None and (type(fl) is not int or not 0 <= fl <= 255 or e["protocol"] != "TCP"):
        raise ContractError("tcp_flags must be null, or 0-255 for TCP flows")


def _check_detection(e):
    if type(e) is not dict:
        raise ContractError(f"DetectionEvent must be a JSON object, got {type(e).__name__}")
    if e.keys() != DETECTION_FIELDS:
        raise ContractError(f"DetectionEvent fields: missing {sorted(DETECTION_FIELDS - e.keys())}, unexpected {sorted(e.keys() - DETECTION_FIELDS)}")
    for f, allowed in (("type", TYPES), ("method", METHODS), ("severity", SEVERITIES)):
        if type(e[f]) is not str or e[f] not in allowed:
            raise ContractError(f"{f} must be one of {sorted(allowed)}: {str(e[f])[:40]!r}")
    if type(e["rule_id"]) is not str or not 1 <= len(e["rule_id"]) <= 128:
        raise ContractError("rule_id must be a string of 1-128 characters")
    if not _number(e["confidence"]) or not 0 <= e["confidence"] <= 1:
        raise ContractError(f"confidence must be a number in [0, 1]: {e['confidence']!r}")
    for f in ("src_ip", "dst_ip"):
        if not _ip(e[f]):
            raise ContractError(f"{f} is not an IPv4/IPv6 address")
    parse_time(e["timestamp"], "timestamp")
    parse_time(e["window_start"], "window_start")
    if type(e["duration_seconds"]) is not int or e["duration_seconds"] not in (1, 10, 60):
        raise ContractError("duration_seconds must be 1, 10 or 60")
    feats = e["features"]
    if type(feats) is not list or not feats:
        raise ContractError("features must be a non-empty array")
    for f in feats:
        if type(f) is not dict or f.keys() != {"name", "value"} or type(f["name"]) is not str \
                or not 1 <= len(f["name"]) <= 128 or not _number(f["value"]):
            raise ContractError("every feature must be {name: string, value: number}")
    if type(e["explanation"]) is not str or not 1 <= len(e["explanation"]) <= 4096:
        raise ContractError("explanation must be a string of 1-4096 characters")


def _validate(check, schema_name, event):
    try:
        check(event)
    except ContractError as ex:
        detail = _detail(schema_name, event)
        raise ContractError(f"{ex}" + (f" (schema: {detail})" if detail else "")) from None


def decode(raw):
    """Kafka value bytes -> JSON value; ContractError if it is not UTF-8 JSON."""
    if raw is None:
        raise ContractError("empty message")
    try:
        return json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
    except (UnicodeDecodeError, ValueError) as ex:
        raise ContractError(f"not JSON: {ex}") from None


def validate_flow(event):
    _validate(_check_flow, "flow-event.v1.schema.json", event)


def validate_detection(event):
    _validate(_check_detection, "detection-event.v1.schema.json", event)


def header(message, name):
    """A Kafka header (kafka-python ConsumerRecord) as text, or None."""
    for k, v in getattr(message, "headers", None) or []:
        if k == name and v is not None:
            return v.decode("utf-8", "replace")[:128]
    return None
