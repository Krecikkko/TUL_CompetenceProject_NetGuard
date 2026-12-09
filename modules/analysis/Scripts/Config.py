import os

import numpy as np


class Config:
    # Window convention (F05): tumbling event-time windows of 1 s, 10 s and 60 s. A window starts at the event time
    # of the first flow that does not fit the previous one and covers [start, start + W] (end inclusive). A flow later
    # than the end first closes the window (window-level statistics are evaluated, counters reset) and then opens
    # the next one, so it never counts towards a window it is outside of.
    TimeWindows = [1,10,60]
    PortConnectedTresh = [20,40,80]
    UnclosedConnectionsTresh = [25,100,300]
    PSHRequestsSent = [100,500,3000]
    # Brute force: more than N short connections of one client to one service port that the service closed (FIN/RST)
    # within the window. 1 s: more than 12, above two page loads of a browser with 6 parallel connections each;
    # 10 s: more than 2.5 attempts per second sustained; 60 s: more than 1 per second.
    BruteConnectionsTresh = [12,25,60]
    # A service-side flow that lasts longer than this is a held-open connection (e.g. Slowloris, keep-alive), not a
    # rejected login attempt, and is not counted by the brute-force rule.
    BruteMaxConnectionMs = 5000
    # Absolute ceilings of bytes per 1 / 10 / 60 s window (rule-based Abnormal Connection Pattern, "big payloads"):
    # 50 MB/s (about 400 Mbit/s) of bulk transfer, scaled to the window length. Ordinary traffic stays far below; the
    # earlier values (1 MB / 10 MB / 10 MB) were below normal office browsing (about 1 MB/s).
    AvgPacketSize = [50000000,500000000,3000000000]
    AvgFlowPerS = [2500,20000,100000]
    # Rule-based Abnormal Connection Pattern (F06), relative to the baseline connection profile: more than
    # AbnormalBaselineRatio times the mean number of flows of the earlier windows of the same length, and at least
    # AbnormalMinFlows flows in the window. Needs a baseline of more than MinimumDataForStatistical closed windows.
    # (AvgFlowPerS / AvgPacketSize remain absolute ceilings for flows / bytes per window.)
    AbnormalBaselineRatio = 3.0
    AbnormalMinFlows = [50,200,1000]
    SeverityMulti = [1.33,1.66,2]
    MinimumDataForStatistical = 20
    MaximumDataForStatistical = 2000
    LowDataSampleStatModifier = 1.2
    # Per-host z-score checks of the four rule features (STATISTICAL PORT_SCAN / DOS_LIKE / BRUTE_FORCE_LIKE).
    # They compare one host with the history of the mean over all hosts and flag ordinary busy hosts; off by default.
    # The window-level statistical method (Abnormal Connection Pattern, z-score > 3) is always on.
    PerHostStatistical = os.getenv("NETGUARD_PER_HOST_STATISTICAL", "0") == "1"
    # State of a dataset (netguard-dataset-id) that received no flow for this many wall-clock seconds is dropped.
    DatasetIdleSeconds = int(os.getenv("NETGUARD_DATASET_IDLE_SECONDS", "900"))
    # Address of the monitored service. NETGUARD_SERVICE_IP overrides it for one deployment (test scenarios).
    serviceIp = os.getenv("NETGUARD_SERVICE_IP", "184.0.48.150")

    @staticmethod
    def active() -> dict:
        """The detector configuration in effect (published to the backend, F10)."""
        names = ("TimeWindows", "PortConnectedTresh", "UnclosedConnectionsTresh", "PSHRequestsSent",
                 "BruteConnectionsTresh", "BruteMaxConnectionMs", "AvgPacketSize", "AvgFlowPerS",
                 "AbnormalBaselineRatio", "AbnormalMinFlows", "SeverityMulti",
                 "MinimumDataForStatistical", "MaximumDataForStatistical", "PerHostStatistical",
                 "DatasetIdleSeconds", "serviceIp")
        return {n: getattr(Config, n) for n in names}
