from WebData import *
from FlowMemory import *
from Config import *
from TimeUtils import *
from AlertCrafter import *
from dataclasses import field
from datetime import datetime

class FlowProcessor:
    print ("ReceivedFlow")
    flowFlags: list[Flags] = []
    markToCheck:dict[RuleDetectionTypes,bool] = field(default_factory=dict)
    flowData = FlowData()
    alertCrafter:AlertCrafterLogic
    def __init__(self) -> None:
        self.flowFlags = []
        self.markToCheck = {rule: False for rule in RuleDetectionTypes}
        self.flowData = FlowData()
        pass
    def SetAlertCrafter(self,alertCrafter:AlertCrafterLogic):
        self.alertCrafter = alertCrafter
    def ClassifyFlow(self,flow:WebRecordData):
        currentFlowTime = TimeUtils.parse(flow.start_time)
        for i in range(3):
            if (
                self.flowData.shouldSendPatternAlerts[i]
                and self.flowData.patternWindowEnd[i] != datetime.min
                and TimeUtils.is_older(self.flowData.patternWindowEnd[i], currentFlowTime)
                and hasattr(self, "alertCrafter")
            ):
                self.alertCrafter.simplifiedAlertList[i].cleanup()
        for i in range(0,3):
            self.flowData.flowQueues[i].append(flow) # adding to the window queues
            self.flowData.flowPatternData.AvgPacketAmount[i] += 1
        self.markToCheck = {rule: False for rule in RuleDetectionTypes}
        markToCheck = self.markToCheck
        self.UpdateDetection(flow,1,0) #processing incoming flow

        flowIpProfile: FlowDetectionData 
        if(flow.src_ip != Config.serviceIp):
            flowIpProfile = self.flowData.IPRegistry[flow.src_ip] 
        else:
            flowIpProfile = self.flowData.IPRegistry[flow.dst_ip] 
        

        #detection
        #all except patterns
        for rule in RuleDetectionTypes:
            if(markToCheck[rule]):
                for i in range(0,3):
                    self.DetectAttack(rule,flowIpProfile.DetectionValues[rule][i],self.flowData.flowPatternData.RuleBehaviours[rule][i],flow,i)
        #patterns
        for i in range(0,3):
            if(self.flowData.shouldSendPatternAlerts[i] == True):
                if(self.flowData.flowPatternData.AvgPacketAmount[i] > Config.AvgFlowPerS[i]):
                    multi = self.flowData.flowPatternData.AvgPacketAmount[i]/Config.AvgFlowPerS[i]
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    AlertCrafterLogic.CraftAlert(self.alertCrafter,"RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Heavy_Traffic,self.flowData.flowPatternData.AvgPacketAmount[i])
                if(self.flowData.flowPatternData.TotalPacketSize[i] > Config.AvgPacketSize[i] and self.flowData.flowPatternData.AvgPacketAmount[i] > Config.MinimumDataForStatistical):
                    multi = self.flowData.flowPatternData.TotalPacketSize[i]/Config.AvgPacketSize[i]
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    AlertCrafterLogic.CraftAlert(self.alertCrafter,"RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Big_Payloads,self.flowData.flowPatternData.TotalPacketSize[i])
        #Update pattern Window
        for i in range(0,3):
                if(self.flowData.patternWindowEnd[i] == datetime.min):
                    self.flowData.patternWindowEnd[i] = TimeUtils.add(currentFlowTime,Config.TimeWindows[i])
                elif(TimeUtils.is_older(self.flowData.patternWindowEnd[i],currentFlowTime)):
                    self.flowData.patternWindowEnd[i] = TimeUtils.add(currentFlowTime,Config.TimeWindows[i])
                    self.alertCrafter.simplifiedAlertList[i].cleanup()
                    #Statistical Detection
                    #Statistical for abnormal
                    if(self.flowData.flowPatternData.AvgPacketAmountStats[i].n> Config.MinimumDataForStatistical):
                        score = self.flowData.flowPatternData.AvgPacketAmountStats[i].CalcZScore(self.flowData.flowPatternData.AvgPacketAmount[i])
                        if(score > 2.5*1):
                            multi = score - 2.5
                            confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                            AlertCrafterLogic.CraftAlert(self.alertCrafter,"STATISTICAL",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Heavy_Traffic,self.flowData.flowPatternData.AvgPacketAmount[i])
                    self.flowData.flowPatternData.AvgPacketAmountStats[i].Add(self.flowData.flowPatternData.AvgPacketAmount[i])
                    if(self.flowData.flowPatternData.AvgPacketAmountStats[i].n > Config.MaximumDataForStatistical):
                        self.flowData.flowPatternData.AvgPacketAmountStats[i].Low()
                    if(self.flowData.flowPatternData.TotalPacketSizeStats[i].n > Config.MinimumDataForStatistical):
                        score = self.flowData.flowPatternData.TotalPacketSizeStats[i].CalcZScore(self.flowData.flowPatternData.TotalPacketSize[i])
                        if(score > 2.5*1):
                            multi = score - 2.5
                            confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                            AlertCrafterLogic.CraftAlert(self.alertCrafter,"STATISTICAL",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],AlertTypes.Abnormal_Connection_Big_Payloads,self.flowData.flowPatternData.TotalPacketSize[i])
                    self.flowData.flowPatternData.TotalPacketSizeStats[i].Add(self.flowData.flowPatternData.TotalPacketSize[i])
                    if(self.flowData.flowPatternData.TotalPacketSizeStats[i].n > Config.MaximumDataForStatistical):
                        self.flowData.flowPatternData.TotalPacketSizeStats[i].Low()
                    #Clean Detection Data
                    #We coould save a bit with even more static windows, but for now it is acceptable
                    for IP in list(self.flowData.IPRegistry):
                        checkedData:FlowDetectionData = self.flowData.IPRegistry[IP]
                        shouldPop:bool = False
                        if(i == 2):
                            shouldPop = True
                            for rule in RuleDetectionTypes:
                                if(checkedData.DetectionValues[rule][2] != 0):
                                    shouldPop = False
                                    break
                            if(shouldPop):
                                self.flowData.IPRegistry.pop(IP)
                        if(not shouldPop):
                            for rule in RuleDetectionTypes:
                                checkedData.DetectionValues[rule][i] = 0
                            checkedData.OpenConnection[i] = 0
                            checkedData.SynPackets[i] = 0
                            checkedData.AckPackets[i] = 0
                            checkedData.PortList[i].clear()
                    self.flowData.flowPatternData.AvgPacketAmount[i] = 0
                    self.flowData.flowPatternData.TotalPacketSize[i] = 0
                    for rule in RuleDetectionTypes:
                        self.flowData.flowPatternData.RuleBehaviours[rule][i].Add(self.flowData.flowPatternData.RuleMeans[rule][i].CalcMean())
                        self.flowData.flowPatternData.RuleMeans[rule][i] = ZScore()
                        if(self.flowData.flowPatternData.RuleBehaviours[rule][i].Size() > Config.MaximumDataForStatistical):
                            self.flowData.flowPatternData.RuleBehaviours[rule][i].Low()



                        
                    

        return

    def DetectAttack(self,rule:RuleDetectionTypes,value:int,behaviourData:ZScoreBehaviour,flow:WebRecordData,i:int):
            thresholds = {
                RuleDetectionTypes.PortScan: (Config.PortConnectedTresh, AlertTypes.PORT_SCAN),
                RuleDetectionTypes.DoSSlow: (Config.UnclosedConnectionsTresh, AlertTypes.DoS_Slowloris),
                RuleDetectionTypes.DoSHulk: (Config.PSHRequestsSent, AlertTypes.DoS_Hulk),
                RuleDetectionTypes.Brute: (Config.BruteConnectionsTresh, AlertTypes.BRUTE_FORCE_LIKE),
            }
            threshold, alertType = thresholds[rule]
            if value > threshold[i]:
                multi = value / threshold[i]
                confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                AlertCrafterLogic.CraftAlert(self.alertCrafter,"RULE",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],alertType,value)
            if(self.flowData.shouldSendPatternAlerts[i] == True and behaviourData.n > Config.MinimumDataForStatistical):
                score = behaviourData.CalcZScore(value)
                if(score > 2.5):
                    multi = score - 2.5
                    confidence = self.normalize(multi,1, Config.SeverityMulti[2])
                    AlertCrafterLogic.CraftAlert(self.alertCrafter,"STATISTICAL",self.JudgeSeverity(multi),confidence,flow,i,self.flowData.patternWindowEnd[i],alertType,value)

    def UpdateDetection(self, flow:WebRecordData,incoming:int,window:int): # incoming 1 or -1, window 0-2 when incoming -1
        b:int
        e:int
        if(incoming == 1):
            b = 0
            e = 3
        else:
            b = window
            e = window + 1
        for i in range(b,e):
            self.flowData.flowPatternData.TotalPacketSize[i] += flow.bytes * incoming
        self.flowFlags = []
        if(flow.protocol == "TCP" and flow.tcp_flags is not None):
            self.FlagExtractor(flow.tcp_flags)
        if(flow.src_ip != Config.serviceIp): #check if the packet is from service or client - here client
            if( flow.src_ip in self.flowData.IPRegistry.keys() ) == False:
                flowDetectionData = FlowDetectionData()
                self.flowData.IPRegistry[flow.src_ip] = flowDetectionData
            else:
                flowDetectionData = self.flowData.IPRegistry[flow.src_ip]
            if(flow.protocol == "UDP"):
                    self.ModifyAccesedPorts(flow,flowDetectionData,window,incoming)
            if(flow.protocol == "TCP"):
                    if Flags.SYN in self.flowFlags or Flags.FIN in self.flowFlags or len(self.flowFlags) == 0:
                        self.ModifyAccesedPorts(flow,flowDetectionData,window,incoming)
                    if Flags.ACK in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.AckPackets[i] += incoming;
                            if(min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i]) != flowDetectionData.OpenConnection[i]):
                                flowDetectionData.OpenConnection[i] = min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i])
                                connnectionsAmount = flowDetectionData.OpenConnection[i] - flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i]
                                flowDetectionData.DetectionValues[RuleDetectionTypes.DoSSlow][i] = connnectionsAmount
                                if(incoming == 1 and connnectionsAmount > 0):
                                    self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Add(connnectionsAmount)
                                elif(incoming == -1 and connnectionsAmount >= 0):
                                    self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Low(connnectionsAmount)
                                self.markToCheck[RuleDetectionTypes.DoSSlow] = True
                    if Flags.SYN in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.SynPackets[i] += incoming
                            if(min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i]) != flowDetectionData.OpenConnection[i]):
                                flowDetectionData.OpenConnection[i] = min(flowDetectionData.AckPackets[i],flowDetectionData.SynPackets[i])
                                connnectionsAmount = flowDetectionData.OpenConnection[i] - flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i]
                                flowDetectionData.DetectionValues[RuleDetectionTypes.DoSSlow][i] = connnectionsAmount
                                if(incoming == 1 and connnectionsAmount > 0):
                                    self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Add(connnectionsAmount)
                                elif(incoming == -1 and connnectionsAmount >= 0):
                                    self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Low(connnectionsAmount)
                                self.markToCheck[RuleDetectionTypes.DoSSlow] = True

                    if Flags.PSH in self.flowFlags:
                        for i in range(b,e):
                            flowDetectionData.DetectionValues[RuleDetectionTypes.DoSHulk][i] += incoming
                            if(incoming == 1):
                                self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSHulk][i].Add(flowDetectionData.DetectionValues[RuleDetectionTypes.DoSHulk][i])
                            else:
                                self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSHulk][i].Low(flowDetectionData.DetectionValues[RuleDetectionTypes.DoSHulk][i])
                        self.markToCheck[RuleDetectionTypes.DoSHulk] = True
        else:  #packet is from service
            if( flow.dst_ip in self.flowData.IPRegistry.keys() ) == False:
                flowDetectionData = FlowDetectionData()
                self.flowData.IPRegistry[flow.dst_ip] = flowDetectionData
            else:
                flowDetectionData = self.flowData.IPRegistry[flow.dst_ip]
            if(flow.protocol == "TCP"):
                if Flags.FIN in self.flowFlags or Flags.RST in self.flowFlags: # check if connection was terminated by server
                    for i in range(b,e):
                        flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i] += incoming
                        if(incoming == 1):
                            if(flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i] <= flowDetectionData.OpenConnection[i]):
                                self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Low(flowDetectionData.OpenConnection[i] - flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i])
                            self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.Brute][i].Add(flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i])
                        else:
                            if(flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i] < flowDetectionData.OpenConnection[i]):
                                self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.DoSSlow][i].Add(flowDetectionData.OpenConnection[i] - flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i])
                            self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.Brute][i].Low(flowDetectionData.DetectionValues[RuleDetectionTypes.Brute][i])
                    self.markToCheck[RuleDetectionTypes.Brute] = True
        return

    def FlagExtractor(self,flagInt:int):
        flags = flagInt or 0  # null for non-TCP flows (FlowEvent v1)
        div = 256
        while(flags > 0):
            if(flags>=div):
                self.flowFlags.append(Flags(div))
                flags-=div
            div = div/2

    def ModifyAccesedPorts(self,flow:WebRecordData,flowDetectionData:FlowDetectionData,table:int,incoming:int):
        #adds accesed ports to memory
        self.markToCheck[RuleDetectionTypes.PortScan] = True
        if(incoming == 1):
            for i in range(0,3):
                    ports = flowDetectionData.PortList[i]
                    ports.add(flow.dst_port)
                    portCount = len(set(ports))
                    if(portCount > flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i]):
                        flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i] = portCount
                        self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.PortScan][i].Add(flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][i])

        else:
            ports = flowDetectionData.PortList[table]
            ports.remove(flow.dst_port,1)
            portCount = len(set(ports))
            if(portCount < flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][table]):
                flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][table] = portCount
                self.flowData.flowPatternData.RuleMeans[RuleDetectionTypes.PortScan][table].Low(flowDetectionData.DetectionValues[RuleDetectionTypes.PortScan][table])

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

        
            
    