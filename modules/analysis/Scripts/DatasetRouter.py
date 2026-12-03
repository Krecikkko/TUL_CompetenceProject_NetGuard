"""Per-dataset analysis state (ANALYSIS-001 / GitHub issue #9).

Every independent dataset gets its own FlowProcessor and AlertCrafterLogic, so the window
queues, IP registry, traffic counters, statistics, pattern windows and alert de-duplication of
one dataset are never touched by flows of another. The dataset is taken from the existing
Kafka header ``netguard-dataset-id`` that the importer sets on every FlowEvent.

Messages without the header share one default state, which is exactly the behaviour of the
service before this change (one state for everything).

Lifecycle: the state of a dataset that has received no flow for ``idleTimeoutSeconds`` of
processing (wall-clock) time is dropped; a later flow of that dataset starts a fresh state.
The default state for messages without a dataset id is never dropped.
"""
import time
from typing import Callable, Optional

from AlertCrafter import AlertCrafterLogic
from FlowHandler import FlowProcessor
from WebData import WebRecordData

DATASET_ID_HEADER = "netguard-dataset-id"
DEFAULT_IDLE_TIMEOUT_SECONDS = 15 * 60
EVICTION_CHECK_INTERVAL_SECONDS = 60


def DatasetIdFromHeaders(headers) -> Optional[str]:
    """Dataset id from Kafka message headers (list of (key, bytes) or None); None if absent/empty."""
    for key, value in headers or ():
        if key == DATASET_ID_HEADER and value:
            datasetId = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
            return datasetId or None
    return None


class DatasetAnalysis:
    """Complete, independent analysis state of one dataset."""

    def __init__(self, now: float):
        self.processor = FlowProcessor()
        self.alertCrafter = AlertCrafterLogic()
        self.processor.SetAlertCrafter(self.alertCrafter)
        self.lastSeen = now


class DatasetRouter:
    def __init__(self, idleTimeoutSeconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS,
                 clock: Callable[[], float] = time.monotonic):
        self.idleTimeoutSeconds = idleTimeoutSeconds
        self.clock = clock
        self.datasets: dict[Optional[str], DatasetAnalysis] = {}
        self.lastEvictionCheck = clock()

    def ClassifyFlow(self, datasetId: Optional[str], flow: WebRecordData) -> list:
        """Classify one flow in its dataset's state and return the alerts it produced."""
        now = self.clock()
        state = self.datasets.get(datasetId)
        if state is None:
            state = self.datasets[datasetId] = DatasetAnalysis(now)
            print(f"Analysis state created for dataset {datasetId!r} ({len(self.datasets)} active)", flush=True)
        state.lastSeen = now
        state.processor.ClassifyFlow(flow)
        alerts = state.alertCrafter.alertQueue.copy()
        state.alertCrafter.alertQueue.clear()
        return alerts

    def EvictIdle(self) -> list:
        """Drop the state of datasets idle for longer than the timeout; returns the dropped ids."""
        now = self.clock()
        if now - self.lastEvictionCheck < min(EVICTION_CHECK_INTERVAL_SECONDS, self.idleTimeoutSeconds):
            return []
        self.lastEvictionCheck = now
        idle = [d for d, s in self.datasets.items()
                if d is not None and now - s.lastSeen > self.idleTimeoutSeconds]
        for datasetId in idle:
            del self.datasets[datasetId]
            print(f"Analysis state dropped for idle dataset {datasetId!r} ({len(self.datasets)} active)", flush=True)
        return idle
