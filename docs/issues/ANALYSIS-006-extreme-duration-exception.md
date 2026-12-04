# ANALYSIS-006: A flow with an extreme duration stops the analysis service

| | |
|---|---|
| GitHub issue | [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33) |
| Component | `modules/analysis` |
| Status | **Open**, nothing implemented. Found during ANALYSIS-003 |

## Problem

The analysis module adds `duration_ms` to `start_time`. If the result is later than the year 9999, Python raises
an `OverflowError`. For a flow from 2026, this takes a duration of about 2.5 × 10¹⁴ ms.

Such a flow is valid under the contract, because `flow-event.v1.schema.json` sets no maximum for `duration_ms`.
The importer also accepts and publishes it.

## Reproduction

One flow from 2026, passed directly to `FlowProcessor.ClassifyFlow`:

| `duration_ms` | Result |
|---|---|
| 2 × 10¹⁴ | processed |
| 2.6 × 10¹⁴ | `OverflowError: date value out of range` |
| 10¹⁸ | `OverflowError: Python int too large to convert to C int` |

A `start_time` that is not a time, for example `"broken"`, ends the service in the same way with a `ValueError`. Such a message breaks the contract.

## Affected code

- `modules/analysis/Scripts/FlowHandler.py:40`: the calculation that fails.
- `modules/analysis/Scripts/main.py`: only `KeyboardInterrupt` is caught, so the service ends.

## Impact

One such flow ends the analysis process. Since the final system test, `compose.yaml` restarts it, so detection continues,
but the analysis state is lost.
Real traffic is very unlikely to contain such a duration. A faulty or manipulated dataset could.
