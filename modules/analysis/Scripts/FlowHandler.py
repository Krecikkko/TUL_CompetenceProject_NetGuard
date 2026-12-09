from WebData import *
from FlowMemory import *
from Config import *
from TimeUtils import *
from AlertCrafter import *
from dataclasses import field
from datetime import datetime

class FlowProcessor:
    """Detection state of one dataset. Windows: see Config (tumbling, event time, [start, start + W])."""
    flowFlags: list[Flags] = []
    markToCheck:dict[RuleDetectionTypes,bool] = field(default_factory=dict)
    flowData = FlowData()
    alertCrafter:AlertCrafterLogic
    def __init__(self) -> None:
        self.flowFlags = []
        self.markToCheck = {rule: False for rule in RuleDetectionTypes}
        self.flowData = FlowData()
        # last flow of each open window: the closed window's statistical detection is attributed to it
        self.lastFlow: list[WebRecordData | None] = [None, None, None]
        pass
    def SetAlertCrafter(self,alertCrafter:AlertCrafterLogic):
        self.alertCrafter = alertCrafter

    def ClientOf(self, flow:WebRecordData) -> str:
        """The host a flow is accounted to: the client, i.e. the endpoint that is not the monitored service."""
        return flow.src_ip if flow.src_ip != Config.serviceIp else flow.dst_ip

    def ClassifyFlow(self,flow:WebRecordData):
        currentFlowTime = TimeUtils.parse(flow.start_time)
        # 1. close every window this flow lies outside of, before the flow is counted (TC-006)
        self.RollWindows(currentFlowTime)
        for i in range(0,3):
            self.flowData.flowPatternData.AvgPacketAmount[i] += 1
            self.flowData.flowPatternData.TotalPackets[i] += flow.packets
            self.lastFlow[i] = flow
        self.markToCheck = {rule: False for rule in RuleDetectionTypes}
        markToCheck = self.markToCheck
        # 2. count the flow
        self.UpdateDetection(flow,1) #processing 1 flow

        client = self.ClientOf(flow)
        flowIpProfile: FlowDetectionData = self.flowData.IPRegistry[client]
        # The detected host is the client; the other endpoint is the target.
        target = flow.dst_ip if flow.src_ip == client else flow.src_ip

        # 3. rule-based detection per host (and per-host statistics if enabled)
        for rule in RuleDetectionTypes:
            if(markToCheck[rule]):
                for i in range(0,3):
                    self.DetectAttack(rule,flowIpProfile.DetectionValues[rule][i],self.flowData.flowPatternData.RuleBehaviours[rule][i],flow,i,client,target,flowIpProfile)
        # 4. rule-based Abnormal Connection Pattern: absolute ceiling or a multiple of the baseline profile.
        # shouldSendPatternAlerts[i] becomes True when window i has closed once (warm-up).
        pattern = self.flowData.flowPatternData
        for i in range(0,3):
            if(self.flowData.shouldSendPatternAlerts[i] == True):
                flows, size = pattern.AvgPacketAmount[i], pattern.TotalPacketSize[i]
                baseFlows, baseSize = pattern.AvgPacketAmountStats[i], pattern.TotalPacketSizeStats[i]
                hasBaseline = baseFlows.n > Config.MinimumDataForStatistical
                meanFlows, meanSize = baseFlows.CalcMean(), baseSize.CalcMean()
                multi = 0.0
                if(flows > Config.AvgFlowPerS[i]):
                    multi = flows/Config.AvgFlowPerS[i]
                if(hasBaseline and meanFlows > 0 and flows >= Config.AbnormalMinFlows[i] and flows > Config.AbnormalBaselineRatio*meanFlows):
                    multi = max(multi, flows/(Config.AbnormalBaselineRatio*meanFlows))
                if(multi > 0):
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    self.alertCrafter.CraftAlert("RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Heavy_Traffic,flows,
                        src=client,dst=target,dedupKey="*",features=lambda: self.PatternFeatures(i, meanFlows, meanSize))
                # volume: absolute ceiling only (bytes per window vary too much between windows for a ratio rule)
                if(size > Config.AvgPacketSize[i] and flows > Config.MinimumDataForStatistical):
                    multi = size/Config.AvgPacketSize[i]
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    self.alertCrafter.CraftAlert("RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Big_Payloads,size,
                        src=client,dst=target,dedupKey="*",features=lambda: self.PatternFeatures(i, meanFlows, meanSize))
        return

    def PatternFeatures(self, i:int, meanFlows:float, meanSize:float) -> list:
        p, w = self.flowData.flowPatternData, Config.TimeWindows[i]
        return [DetectionFeature("Flows in window", p.AvgPacketAmount[i]),
                DetectionFeature("Bytes in window", p.TotalPacketSize[i]),
                DetectionFeature("Packets per second", round(p.TotalPackets[i]/w, 3)),
                DetectionFeature("Bytes per second", round(p.TotalPacketSize[i]/w, 3)),
                DetectionFeature("Baseline mean flows per window", round(meanFlows, 3)),
                DetectionFeature("Baseline mean bytes per window", round(meanSize, 3))]

    def HostFeatures(self, profile:FlowDetectionData, i:int) -> list:
        """Mandatory traffic features (F03) of the detected host in window i."""
        w = Config.TimeWindows[i]
        return [DetectionFeature("Packets per second", round(profile.Packets[i]/w, 3)),
                DetectionFeature("Bytes per second", round(profile.Bytes[i]/w, 3)),
                DetectionFeature("Connections in window", profile.Connections[i]),
                DetectionFeature("Unique destination ports", len(profile.PortList[i].distinct_elements())),
                DetectionFeature("Unique destination addresses", len(profile.DstAddresses[i])),
                DetectionFeature("New connections per second", round(profile.NewConnections[i]/w, 3))]

    def RollWindows(self, currentFlowTime:datetime):
        """Open the first windows, or close every window that ended before currentFlowTime and open the next one
        at currentFlowTime. Closing evaluates the window-level statistics (STATISTICAL Abnormal Connection
        Pattern) for the closed window and resets its counters and alert deduplication."""
        for i in range(0,3):
                if(self.flowData.patternWindowEnd[i] == datetime.min):
                    self.flowData.patternWindowEnd[i] = TimeUtils.add(currentFlowTime,Config.TimeWindows[i])
                elif(TimeUtils.is_older(self.flowData.patternWindowEnd[i],currentFlowTime)):
                    closedEnd = self.flowData.patternWindowEnd[i]
                    closedFlow = self.lastFlow[i]
                    self.flowData.patternWindowEnd[i] = TimeUtils.add(currentFlowTime,Config.TimeWindows[i])
                    self.flowData.shouldSendPatternAlerts[i] = True
                    if(hasattr(self, "alertCrafter")):
                        self.alertCrafter.simplifiedAlertList[i].cleanup()
                    pattern = self.flowData.flowPatternData
                    #Statistical Detection
                    #Statistical for abnormal
                    if(closedFlow is not None):
                        client = self.ClientOf(closedFlow)
                        target = closedFlow.dst_ip if closedFlow.src_ip == client else closedFlow.src_ip
                        if(pattern.AvgPacketAmountStats[i].n> Config.MinimumDataForStatistical):
                            score = pattern.AvgPacketAmountStats[i].CalcZScore(pattern.AvgPacketAmount[i])
                            if(score > 3*1):
                                multi = score /2.5
                                confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                                self.alertCrafter.CraftAlert("STATISTICAL",self.JudgeSeverity(multi),confidence,closedFlow,i,closedEnd,AlertTypes.Abnormal_Connection_Heavy_Traffic,pattern.AvgPacketAmount[i],
                                    src=client,dst=target,dedupKey="*",features=self.PatternFeatures(i, pattern.AvgPacketAmountStats[i].CalcMean(), pattern.TotalPacketSizeStats[i].CalcMean())
                                        + [DetectionFeature("Z-score", round(score, 3))])
                        if(pattern.TotalPacketSizeStats[i].n > Config.MinimumDataForStatistical):
                            score = pattern.TotalPacketSizeStats[i].CalcZScore(pattern.TotalPacketSize[i])
                            if(score > 3*1):
                                multi = score /2.5
                                confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                                self.alertCrafter.CraftAlert("STATISTICAL",self.JudgeSeverity(multi),confidence,closedFlow,i,closedEnd,AlertTypes.Abnormal_Connection_Big_Payloads,pattern.TotalPacketSize[i],
                                    src=client,dst=target,dedupKey="*",features=self.PatternFeatures(i, pattern.AvgPacketAmountStats[i].CalcMean(), pattern.TotalPacketSizeStats[i].CalcMean())
                                        + [DetectionFeature("Z-score", round(score, 3))])
                    if(pattern.AvgPacketAmount[i]):
                        pattern.AvgPacketAmountStats[i].Add(pattern.AvgPacketAmount[i])
                        pattern.TotalPacketSizeStats[i].Add(pattern.TotalPacketSize[i])
                    if(pattern.AvgPacketAmountStats[i].n > Config.MaximumDataForStatistical):
                        pattern.AvgPacketAmountStats[i].Low()
                    if(pattern.TotalPacketSizeStats[i].n > Config.MaximumDataForStatistical):
                        pattern.TotalPacketSizeStats[i].Low()
                    #Clean Detection Data
                    for IP in list(self.flowData.IPRegistry):
                        checkedData:FlowDetectionData = self.flowData.IPRegistry[IP]
                        shouldPop:bool = False
                        if(i == 2):
                            # nothing of this host in the closed 60 s window: drop the profile (bounded memory)
                            shouldPop = checkedData.Connections[2] == 0 and checkedData.ClosedConnection[2] == 0 \
                                and all(checkedData.DetectionValues[rule][2] == 0 for rule in RuleDetectionTypes)
                            if(shouldPop):
                                self.flowData.IPRegistry.pop(IP)
                        if(not shouldPop):
                            for rule in RuleDetectionTypes:
                                checkedData.DetectionValues[rule][i] = 0
                            checkedData.OpenConnection[i] = 0
                            checkedData.SynPackets[i] = 0
                            checkedData.AckPackets[i] = 0
                            checkedData.ClosedConnection[i] = 0
                            checkedData.RejectedPortsList[i].clear()
                            checkedData.PortList[i].clear()
                            checkedData.DstAddresses[i].clear()
                            checkedData.Connections[i] = 0
                            checkedData.NewConnections[i] = 0
                            checkedData.Packets[i] = 0
                            checkedData.Bytes[i] = 0
                    pattern.AvgPacketAmount[i] = 0
                    pattern.TotalPacketSize[i] = 0
                    pattern.TotalPackets[i] = 0
                    self.lastFlow[i] = None
                    if(Config.PerHostStatistical):
                        for rule in RuleDetectionTypes:
                            pattern.RuleBehaviours[rule][i].Add(pattern.RuleMeans[rule][i].CalcMean())
                            pattern.RuleMeans[rule][i] = ZScore()
                            if(pattern.RuleBehaviours[rule][i].Size() > Config.MaximumDataForStatistical):
                                pattern.RuleBehaviours[rule][i].Low()

    def DetectAttack(self,rule:RuleDetectionTypes,value:int,behaviourData:ZScoreBehaviour,flow:WebRecordData,i:int,src:str|None=None,dst:str|None=None,profile:FlowDetectionData|None=None):
            # thresholds are read on every call (tests and TC-035 change Config at run time)
            if rule is RuleDetectionTypes.PortScan:
                threshold, alertType = Config.PortConnectedTresh, AlertTypes.PORT_SCAN
            elif rule is RuleDetectionTypes.DoSSlow:
                threshold, alertType = Config.UnclosedConnectionsTresh, AlertTypes.DoS_Slowloris
            elif rule is RuleDetectionTypes.DoSHulk:
                threshold, alertType = Config.PSHRequestsSent, AlertTypes.DoS_Hulk
            else:
                threshold, alertType = Config.BruteConnectionsTresh, AlertTypes.BRUTE_FORCE_LIKE
            # evidence features are computed only for an alert (this runs for every flow, rule and window)
            features = lambda: self.HostFeatures(profile, i) if profile is not None else []
            if value > threshold[i]:
                multi = value / threshold[i]
                confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                self.alertCrafter.CraftAlert("RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],alertType,value,
                    src=src,dst=dst,features=features)
            if(Config.PerHostStatistical and self.flowData.shouldSendPatternAlerts[i] == True and behaviourData.n > Config.MinimumDataForStatistical):
                score = behaviourData.CalcZScore(value)
                if(score > 2.5):
                    multi = score /2.5
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    self.alertCrafter.CraftAlert("STATISTICAL",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],alertType,value,
                        src=src,dst=dst,features=lambda: features() + [DetectionFeature("Z-score", round(score, 3))])

    def RuleMean(self, rule:RuleDetectionTypes, i:int, value:int):
        if(Config.PerHostStatistical):
            self.flowData.flowPatternData.RuleMeans[rule][i].Add(value)

    def UpdateDetection(self, flow:WebRecordData,window:int): # 1 1 or -1, window 0-2 when 1 -1
        b:int
        e:int
        b = 0
        e = 3
        for i in range(b,e):
            self.flowData.flowPatternData.TotalPacketSize[i] += flow.bytes * 1
        self.flowFlags = []
        if(flow.protocol == "TCP" and flow.tcp_flags is not None):
            self.FlagExtractor(flow.tcp_flags)
        #print(flow.src_ip + " " + Config.serviceIp)
        if(flow.src_ip != Config.serviceIp): #check if the packet is from service or client - here client
            if( flow.src_ip in self.flowData.IPRegistry.keys() ) == False:
                flowDetectionData = FlowDetectionData()
                self.flowData.IPRegistry[flow.src_ip] = flowDetectionData
            else:
                flowDetectionData = self.flowData.IPRegistry[flow.src_ip]
            # F03 features of the initiating host
            isNew = flow.protocol != "TCP" or Flags.SYN in self.flowFlags
            for i in range(b,e):
                flowDetectionData.Connections[i] += 1
                flowDetectionData.Packets[i] += flow.packets
                flowDetectionData.Bytes[i] += flow.bytes
                flowDetectionData.DstAddresses[i].add(flow.dst_ip)
                if(isNew):
                    flowDetectionData.NewConnections[i] += 1
            if(flow.protocol == "UDP"):
                    self.ModifyAccesedPorts(flow,flowDetectionData,window)
            if(flow.protocol == "TCP"):
                    if Flags.SYN in self.flowFlags or Flags.FIN in self.flowFlags or len(self.flowFlags) == 0:
                        self.ModifyAccesedPorts(flow,flowDetectionData,window)
                    if Flags.ACK in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.AckPackets[i] += 1;
                            if(min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i]) != flowDetectionData.OpenConnection[i]):
                                flowDetectionData.OpenConnection[i] = min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i])
                                connnectionsAmount = flowDetectionData.OpenConnection[i] - flowDetectionData.ClosedConnection[i]
                                if(connnectionsAmount>0):
                                    flowDetectionData.DetectionValues[RuleDetectionTypes.DoSSlow][i] = connnectionsAmount
                                    self.RuleMean(RuleDetectionTypes.DoSSlow, i, connnectionsAmount)
                                self.markToCheck[RuleDetectionTypes.DoSSlow] = True
                    if Flags.SYN in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.SynPackets[i] += 1
                            if(min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i]) != flowDetectionData.OpenConnection[i]):
                                flowDetectionData.OpenConnection[i] = min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i])
                                connnectionsAmount = flowDetectionData.OpenConnection[i] - flowDetectionData.ClosedConnection[i]
                                if(connnectionsAmount>0):
                                    flowDetectionData.DetectionValues[RuleDetectionTypes.DoSSlow][i] = connnectionsAmount
                                    self.RuleMean(RuleDetectionTypes.DoSSlow, i, connnectionsAmount)
                                self.markToCheck[RuleDetectionTypes.DoSSlow] = True

                    if Flags.PSH in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.DetectionValues[RuleDetectionTypes.DoSHulk][i] += 1
                            self.RuleMean(RuleDetectionTypes.DoSHulk, i, flowDetectionData.DetectionValues[RuleDetectionTypes.DoSHulk][i])
                        self.markToCheck[RuleDetectionTypes.DoSHulk] = True
        else:  #packet is from service
            #print("Service Packet")
            if( flow.dst_ip in self.flowData.IPRegistry.keys() ) == False:
                flowDetectionData = FlowDetectionData()
                self.flowData.IPRegistry[flow.dst_ip] = flowDetectionData
            else:
                flowDetectionData = self.flowData.IPRegistry[flow.dst_ip]
            if(flow.protocol == "TCP"):
                if Flags.FIN in self.flowFlags or Flags.RST in self.flowFlags: # check if connection was terminated by server
                    for i in range(b,e):
                        flowDetectionData.ClosedConnection[i] += 1
                        if(flowDetectionData.ClosedConnection[i] <= flowDetectionData.OpenConnection[i] and Config.PerHostStatistical):
                            self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Low(flowDetectionData.OpenConnection[i] - flowDetectionData.ClosedConnection[i])
                    # Brute force counts short connections closed by the service, per service port. A long service
                    # flow is a held-open connection (Slowloris, keep-alive), not a rejected attempt.
                    if(flow.duration_ms <= Config.BruteMaxConnectionMs):
                        for i in range(b,e):
                            ports = flowDetectionData.RejectedPortsList[i]
                            ports[flow.src_port] += 1
                            if(ports[flow.src_port] > flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i]):
                                flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i] = ports[flow.src_port]
                                self.RuleMean(RuleDetectionTypes.Brute, i, flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i])
                        self.markToCheck[RuleDetectionTypes.Brute] = True
        return

    def FlagExtractor(self,flagInt:int):
        flags = flagInt or 0  # null for non-TCP flows (FlowEvent v1)
        div = 256
        while(flags > 0):
            if(flags>=div):
                self.flowFlags.append(Flags(div))
                flags-=div
            div = div//2

    def ModifyAccesedPorts(self,flow:WebRecordData,flowDetectionData:FlowDetectionData,table:int):
        #adds accesed ports to memory
        self.markToCheck[RuleDetectionTypes.PortScan] = True
        for i in range(0,3):
                ports = flowDetectionData.PortList[i]
                ports.add(flow.dst_port)
                portCount = len(ports.distinct_elements())
                if(portCount > flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i]):
                    flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i] = portCount
                    self.RuleMean(RuleDetectionTypes.PortScan, i, flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i])

    def JudgeSeverity(self,multi:float) -> str:
        #Used once, but could be transscribed to an enum
        if(multi>Config.SeverityMulti[2]):
            return "CRITICAL"
        if(multi>Config.SeverityMulti[1]):
            return "HIGH"
        if(multi>Config.SeverityMulti[0]):
            return "MEDIUM"
        else:
            return "LOW"
    def normalize(self,x: float, a: float, b: float) -> float:
        if a == b:
            raise ValueError("Range cannot be zero")
        return max(0.0, min(1.0, (x - a) / (b - a)))
