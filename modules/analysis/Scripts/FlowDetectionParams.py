from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
import numpy as np
from multiset import Multiset
from StatisticsList import ZScore
from StatisticsListBehaviour import ZScoreBehaviour
from collections import Counter

class RuleDetectionTypes(Enum):
    PortScan = 1
    DoSSlow = 2
    DoSHulk = 3
    Brute = 4

@dataclass
class FlowDetectionData:
    PortList: list[Multiset] = field(default_factory=lambda: [Multiset() for _ in range(3)])
    #AccesedPortsAmount: list[int] = field(default_factory=lambda: [0,0,0])
    SynPackets: list[int] = field(default_factory=lambda: [0,0,0])
    AckPackets: list[int] = field(default_factory=lambda: [0,0,0])
    OpenConnection: list[int] = field(default_factory=lambda: [0,0,0])
    RejectedPortsList: list[Counter] = field(default_factory=lambda: [Counter() for _ in range(3)])
    ClosedConnection: list[int] = field(default_factory=lambda: [0,0,0])
    #PSHAmount: list[int] = field(default_factory=lambda: [0,0,0])
    DetectionValues: dict[RuleDetectionTypes,list[int]] = field(default_factory=lambda: {RuleDetectionTypes.PortScan:[0,0,0],
                                                                                          RuleDetectionTypes.DoSSlow:[0,0,0],
                                                                                            RuleDetectionTypes.DoSHulk:[0,0,0],
                                                                                            RuleDetectionTypes.Brute:[0,0,0]})

@dataclass
class FlowPatternData:
    TotalPacketSize: list[int] = field(default_factory=lambda: [0,0,0])
    AvgPacketAmount: list[int] = field(default_factory=lambda: [0,0,0])
    TotalPacketSizeStats: list[ZScoreBehaviour] = field(default_factory=lambda: [ZScoreBehaviour() for _ in range(3)])
    AvgPacketAmountStats: list[ZScoreBehaviour] = field(default_factory=lambda: [ZScoreBehaviour() for _ in range(3)])
    RuleMeans: dict[RuleDetectionTypes,list[ZScore]] = field(default_factory=lambda: {RuleDetectionTypes.PortScan:[ZScore() for _ in range(3)],
                                                                                          RuleDetectionTypes.DoSSlow:[ZScore() for _ in range(3)],
                                                                                            RuleDetectionTypes.DoSHulk:[ZScore() for _ in range(3)],
                                                                                            RuleDetectionTypes.Brute:[ZScore() for _ in range(3)]})
    RuleBehaviours: dict[RuleDetectionTypes,list[ZScoreBehaviour]] = field(default_factory=lambda: {RuleDetectionTypes.PortScan:[ZScoreBehaviour() for _ in range(3)],
                                                                                            RuleDetectionTypes.DoSSlow:[ZScoreBehaviour() for _ in range(3)],
                                                                                            RuleDetectionTypes.DoSHulk:[ZScoreBehaviour() for _ in range(3)],
                                                                                            RuleDetectionTypes.Brute:[ZScoreBehaviour() for _ in range(3)]})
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