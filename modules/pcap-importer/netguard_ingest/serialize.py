"""Final check and serialisation of one normalised flow, shared by every
pipeline and by the parallel dataset workers."""
from __future__ import annotations

import json
from typing import Any

from .contract import FlowEventContract
from .errors import ErrorCode, RejectRecord, ValidationIssue
from .model import NormalizedFlow
from .validation import validate_flow


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def check_and_serialize(flow: NormalizedFlow, provenance: dict[str, Any], location: dict[str, Any],
                        contract: FlowEventContract | None) -> tuple[RejectRecord | None, str, str]:
    """Cross-field validation, FlowEvent v1 contract check and JSON serialisation.

    Returns ``(reject, event_line, provenance_line)``; on rejection both lines are empty.
    """
    try:
        validate_flow(flow)
    except ValidationIssue as issue:
        return (RejectRecord(issue.code, issue.message, location, issue.field, issue.value,
                             details={"flow_id": flow.flow_id}), "", "")
    event = flow.to_flow_event()
    if contract is not None:
        errors = contract.errors(event)
        if errors:
            return (RejectRecord(ErrorCode.CONTRACT_VIOLATION, "FlowEvent v1 contract violated", location,
                                 details={"flow_id": flow.flow_id, "errors": errors}), "", "")
    # Fields outside the slim FlowEvent contract are kept in provenance.
    provenance = {**provenance, "dataset_id": flow.dataset_id, "scenario_label": flow.scenario_label}
    return None, dumps(event), dumps(provenance)
