# ANALYSIS-005: The reported window of a detection can differ from the evaluated window

| | |
|---|---|
| GitHub issue | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17) |
| Component | `modules/analysis` |
| Status | **Open**, nothing implemented. Found during ANALYSIS-003 |

## Problem

A detection reports a time window (`window_start`, `duration_seconds`). It is calculated from the **start** of
the flow that triggered the detection. The flows that are counted are selected by their **end** time.

For a window of length W and a triggering flow that runs from `start` to `end`:

| | From | To |
|---|---|---|
| Reported window | `start - W` | `start` |
| Evaluated window | `end - W` | `end` |

If the flow is longer than W, the reported window ends before the evaluated one begins.

## Evidence

| Dataset | Detections triggered by a flow longer than W |
|---|---|
| `bigFlows-part1` | 948 of 2,857 |
| `bigFlows-part2` | 1,122 of 2,989 |

Source: [`window-and-content-verification.txt`](../evidence/analysis-003-2026-12-03/window-and-content-verification.txt).

## Affected code

- `modules/analysis/Scripts/AlertCrafter.py:53`: calculates `window_start` from `flow.start_time`.
- `modules/analysis/Scripts/FlowHandler.py:40-47`: removes flows from the windows by end time.

## Impact

Looking up the flows of a detection by its reported window can return the wrong flows. Which detections are
raised is not affected.
