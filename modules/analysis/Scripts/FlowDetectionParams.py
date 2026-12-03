from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
import numpy as np
from multiset import Multiset
from StatisticsList import ZScore
from StatisticsListBehaviour import ZScoreBehaviour

@dataclass
class FlowDetectionData:
    PortList: list[Multiset] = field(default_factory=lambda: [Multiset() for _ in range(3)])
    AccesedPortsAmount: list[int] = field(default_factory=lambda: [0,0,0])
    SynPackets: list[int] = field(default_factory=lambda: [0,0,0])
    AckPackets: list[int] = field(default_factory=lambda: [0,0,0])
    OpenConnection: list[int] = field(default_factory=lambda: [0,0,0])
    ClosedConnection: list[int] = field(default_factory=lambda: [0,0,0])
    PSHAmount: list[int] = field(default_factory=lambda: [0,0,0])
    # Number of window-queue entries (summed over all windows) whose flow is accounted to this
    # profile. The profile must not be removed while this is > 0 (ANALYSIS-002).
    ActiveFlowRefs: int = 0

@dataclass
class FlowPatternData:
    TotalPacketSize: list[int] = field(default_factory=lambda: [0,0,0])
    AvgPacketAmount: list[int] = field(default_factory=lambda: [0,0,0])
    TotalPacketSizeStats: list[ZScoreBehaviour] = field(default_factory=lambda: [ZScoreBehaviour() for _ in range(3)])
    AvgPacketAmountStats: list[ZScoreBehaviour] = field(default_factory=lambda: [ZScoreBehaviour() for _ in range(3)])
    PortStats: list[ZScore] = field(default_factory=lambda: [ZScore() for _ in range(3)])
    DoSslow: list[ZScore] = field(default_factory=lambda: [ZScore() for _ in range(3)])
    DoSHulk: list[ZScore] = field(default_factory=lambda: [ZScore() for _ in range(3)])
    Brute: list[ZScore] = field(default_factory=lambda: [ZScore() for _ in range(3)])

@dataclass
class MarkToCheck:
    PortScan:bool = False
    DoSslow:bool = False
    DoSHulk:bool = False
    Brute:bool = False

class Flags(Enum):
    FIN = 1
    SYN = 2
    RST = 4
    PSH = 8
    ACK = 16
    URG = 32
    ECE = 64
    CWR = 128
    NS = 256