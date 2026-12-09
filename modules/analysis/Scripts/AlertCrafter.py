from AlertData import *
from enum import Enum
from WebData import *
from AlertParams import *
from Config import *
from time import time
from TimeUtils import TimeUtils
from kafkaProducer import AlertProducer
from datetime import *

class SimplifiedAlertManager:
    """Alert deduplication of one window length: one alert per (host, method, severity, type) and window instance.
    FlowProcessor.RollWindows clears it whenever the window closes."""
    def __init__(self):
        self.resources:set[tuple[str,str,str,AlertTypes]] = set()

    def add(self, srcIp: str,method:str, severity: str, alertType: AlertTypes) -> bool:
        key = (srcIp,method,severity,alertType)
        if(key in self.resources):
               return True
        self.resources.add(key)
        return False

    def cleanup(self):
        self.resources.clear()

class AlertCrafterLogic:
    producer:AlertProducer
    simplifiedAlertList:List[SimplifiedAlertManager]
    alertQueue: list[AlertData]

    def __init__(self):
        self.simplifiedAlertList = [SimplifiedAlertManager() for _ in Config.TimeWindows]
        self.alertQueue = []

    def CraftAlert(self,method:str,severity:str,confidence:float,flow:WebRecordData,windowType:int,patternWindowEnd:datetime,alertType:AlertTypes,featureParam:int | str | float,
                   src:str|None=None,dst:str|None=None,dedupKey:str|None=None,features:list|None=None):
        """src / dst: the detected host and its target (default: the flow's addresses). dedupKey: deduplication host
        (default src; "*" for window-level detections). features: evidence added after the primary feature, or a
        callable returning it (evaluated only when the alert is not a duplicate)."""
        src = src or flow.src_ip
        dst = dst or flow.dst_ip
        if(self.simplifiedAlertList[windowType].add(dedupKey or src,method,severity,alertType)):
                return
        alertData:AlertData = AlertData()
        alertData.type = AlertTypes(alertType.value - alertType.value%10).name
        # Integration boundary (DetectionEvent v1, contracts/kafka/detection-event.v1.schema.json):
        # method is the upper-case enum RULE | STATISTICAL | ML, and timestamp /
        # window_start are RFC 3339 UTC strings ("...Z"). Values are unchanged.
        alertData.method = method.upper()
        alertData.rule_id = alertType.name
        alertData.severity = severity
        alertData.confidence = confidence
        alertData.src_ip = src
        alertData.dst_ip = dst
        alertData.timestamp = TimeUtils.to_string(datetime.now(timezone.utc))
        alertData.window_start = TimeUtils.to_string(TimeUtils.add(patternWindowEnd,-Config.TimeWindows[windowType],0))
        alertData.duration_seconds = Config.TimeWindows[windowType]
        alertData.trigger_flow = flow
        if(alertType == AlertTypes.PORT_SCAN):
            alertData.features.append(DetectionFeature("Ports Scanned", featureParam))
            alertData.explanation = f"Host {src} contacted {featureParam} different ports within {alertData.duration_seconds} s (threshold {Config.PortConnectedTresh[windowType]}), potentially in an attempt to find vulnerabilities"
        if(alertType == AlertTypes.DoS_Slowloris):
                    alertData.features.append(DetectionFeature("Maintained open connections", featureParam))
                    alertData.explanation = f"Host {src} kept {featureParam} connections to {dst} open within {alertData.duration_seconds} s (threshold {Config.UnclosedConnectionsTresh[windowType]}), potentially denying service"
        if(alertType == AlertTypes.DoS_Hulk):
                    alertData.features.append(DetectionFeature("PSH requests amount", featureParam))
                    alertData.explanation = f"Host {src} sent {featureParam} requests (PSH) within {alertData.duration_seconds} s (threshold {Config.PSHRequestsSent[windowType]}), potentially overloading the server"
        if(alertType == AlertTypes.BRUTE_FORCE_LIKE):
                    alertData.features.append(DetectionFeature("Failed connections amount", featureParam))
                    alertData.explanation = f"Host {src} made {featureParam} short connections to one service port of {dst} that the service closed, within {alertData.duration_seconds} s (threshold {Config.BruteConnectionsTresh[windowType]}), suggesting repeated access-credential attempts"
        if(alertType == AlertTypes.Abnormal_Connection_Big_Payloads):
                    alertData.features.append(DetectionFeature("Average payload size", featureParam))
                    alertData.explanation = f"Bytes transferred in the {alertData.duration_seconds} s window ({featureParam}) deviate strongly from the baseline of earlier windows; example flow {src} -> {dst}"
        if(alertType == AlertTypes.Abnormal_Connection_Heavy_Traffic):
                    alertData.features.append(DetectionFeature("Average traffic amount", featureParam))
                    alertData.explanation = f"Number of flows in the {alertData.duration_seconds} s window ({featureParam}) deviates strongly from the baseline of earlier windows; example flow {src} -> {dst}"
        if(method.upper() == "STATISTICAL"):
                    alertData.explanation += " (statistical: z-score above the configured limit)"
        alertData.features.extend((features() if callable(features) else features) or [])
        self.alertQueue.append(alertData)
        return
