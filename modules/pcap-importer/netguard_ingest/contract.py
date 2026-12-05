"""FlowEvent v1 contract check against the repository's shared JSON Schema
(``contracts/kafka/flow-event.v1.schema.json``), the designated output
interface of the ingestion tier (topic ``flows.normalized``).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_RELATIVE_PATH = Path("contracts") / "kafka" / "flow-event.v1.schema.json"
_log = logging.getLogger(__name__)

_FIELDS = ("start_time", "duration_ms", "src_ip", "src_port", "dst_ip", "dst_port", "protocol", "packets",
           "bytes", "tcp_flags")
_PORT = {"type": ["integer", "null"], "minimum": 0, "maximum": 65535}
_IP = {"type": "string", "oneOf": [{"format": "ipv4"}, {"format": "ipv6"}]}
_PROTOCOLS = frozenset({"TCP", "UDP", "ICMP", "ICMPV6", "OTHER"})
# The exact schema the fast path implements; any other schema uses jsonschema only.
_FAST_PATH_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": list(_FIELDS),
    "properties": {
        "start_time": {"type": "string", "format": "date-time"},
        "duration_ms": {"type": "number", "minimum": 0},
        "src_ip": _IP, "src_port": _PORT, "dst_ip": _IP, "dst_port": _PORT,
        "protocol": {"type": "string", "enum": sorted(_PROTOCOLS, key=["TCP", "UDP", "ICMP", "ICMPV6", "OTHER"].index)},
        "packets": {"type": "integer", "minimum": 0},
        "bytes": {"type": "integer", "minimum": 0},
        "tcp_flags": {"type": ["integer", "null"], "minimum": 0, "maximum": 255},
    },
}
_FAST_KEYS = frozenset(_FIELDS)
_IP_CACHE_LIMIT = 1 << 16


def _without_descriptions(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_descriptions(v) for k, v in value.items() if k != "description"}
    if isinstance(value, list):
        return [_without_descriptions(v) for v in value]
    return value


class ContractUnavailable(RuntimeError):
    """The shared schema file could not be located or loaded."""


def locate_schema(contracts_dir: Path | None = None) -> Path:
    """Find ``flow-event.v1.schema.json``.

    ``contracts_dir`` may point at the ``contracts/kafka`` directory. Otherwise
    the parents of this package are searched for the monorepo ``contracts/``.
    """
    if contracts_dir is not None:
        candidate = Path(contracts_dir) / "flow-event.v1.schema.json"
        if candidate.is_file():
            return candidate
        raise ContractUnavailable(f"FlowEvent schema not found in {contracts_dir}")
    for parent in Path(__file__).resolve().parents:
        candidate = parent / SCHEMA_RELATIVE_PATH
        if candidate.is_file():
            return candidate
    raise ContractUnavailable(
        "contracts/kafka/flow-event.v1.schema.json not found; set NETGUARD_INGEST_CONTRACTS_DIR")


class FlowEventContract:
    """Validates FlowEvent dictionaries with JSON Schema Draft 2020-12 including
    ``format`` assertions (date-time, ipv4, ipv6)."""

    def __init__(self, contracts_dir: Path | None = None) -> None:
        self.schema_path = locate_schema(contracts_dir)
        try:
            schema = json.loads(self.schema_path.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
        except (OSError, ValueError) as exc:
            raise ContractUnavailable(f"cannot load {self.schema_path}: {exc}") from exc
        checker = FormatChecker()
        missing = {"date-time", "ipv4", "ipv6"} - set(checker.checkers)
        if missing:
            raise ContractUnavailable(
                f"jsonschema format checkers unavailable for {sorted(missing)}; install 'jsonschema[format]'")
        self._validator = Draft202012Validator(schema, format_checker=checker)
        self._checker = checker
        self._ip_ok: dict[str, bool] = {}
        shape = {k: schema.get(k) for k in ("type", "additionalProperties", "required", "properties")}
        self.fast_path = _without_descriptions(shape) == _FAST_PATH_SCHEMA

    def _valid_ip(self, value: Any) -> bool:
        if type(value) is not str:
            return False
        ok = self._ip_ok.get(value)
        if ok is None:
            # oneOf: exactly one of the two formats must hold.
            ok = self._checker.conforms(value, "ipv4") != self._checker.conforms(value, "ipv6")
            if len(self._ip_ok) >= _IP_CACHE_LIMIT:
                self._ip_ok.clear()
            self._ip_ok[value] = ok
        return ok

    def _conforms(self, e: Any) -> bool:
        """Sufficient condition for validity, equivalent to the schema for the
        values the importer produces. ``False`` means "run full validation"."""
        if type(e) is not dict or len(e) != len(_FIELDS) or e.keys() != _FAST_KEYS:
            return False
        start = e["start_time"]
        duration = e["duration_ms"]
        if type(start) is not str or not self._checker.conforms(start, "date-time"):
            return False
        if type(duration) not in (int, float) or not 0 <= duration < float("inf"):
            return False
        if not self._valid_ip(e["src_ip"]) or not self._valid_ip(e["dst_ip"]):
            return False
        for name in ("src_port", "dst_port"):
            port = e[name]
            if port is not None and (type(port) is not int or not 0 <= port <= 65535):
                return False
        protocol, flags = e["protocol"], e["tcp_flags"]
        if type(protocol) is not str or protocol not in _PROTOCOLS:
            return False
        for name in ("packets", "bytes"):
            if type(e[name]) is not int or e[name] < 0:
                return False
        if flags is not None and (type(flags) is not int or not 0 <= flags <= 255 or protocol != "TCP"):
            return False
        return True

    def errors(self, event: dict[str, Any]) -> list[str]:
        """Return human-readable violations (empty when valid)."""
        if self.fast_path and self._conforms(event):
            return []
        messages = []
        for error in self._validator.iter_errors(event):
            path = ".".join(str(p) for p in error.absolute_path) or "$"
            messages.append(f"{path}: {error.message}")
        # Semantic rule from examples/kafka/common.py that JSON Schema cannot express.
        if event.get("protocol") != "TCP" and event.get("tcp_flags") is not None:
            messages.append("tcp_flags: must be null/omitted for non-TCP flows")
        return messages
