import numpy as np


class Config:
    TimeWindows = [1,10,60]
    PortConnectedTresh = [50,200,400]
    UnclosedConnectionsTresh = [25,100,300]
    PSHRequestsSent = [100,500,3000]
    BruteConnectionsTresh = [10,20,60]
    AvgPacketSize = [1000000,10000000,10000000]
    AvgFlowPerS = [2500,20000,100000]
    SeverityMulti = [1.33,1.66,2]
    MinimumDataForStatistical = 20
    MaximumDataForStatistical = 2000
    LowDataSampleStatModifier = 1.2
    serviceIp = "192.168.132.2"