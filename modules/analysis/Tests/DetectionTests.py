from pathlib import Path
from unittest import TestCase, main
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
from FlowHandler import *
from WebData import WebRecordData
from Config import Config
class TestBasicTests(TestCase):
    clientIP = "192.0.2.10"
    webDataSyn: WebRecordData = WebRecordData(
        start_time="2025-01-15T12:34:56.789Z",
        duration_ms=1250.5,
        src_ip=clientIP,
        src_port=54321,
        dst_ip=Config.serviceIp,
        dst_port=443,
        protocol="TCP",
        packets=12,
        bytes=2048,
        tcp_flags=2,
    )
    webDataAck: WebRecordData = WebRecordData(
        start_time="2025-01-15T12:34:56.789Z",
        duration_ms=1250.5,
        src_ip=clientIP,
        src_port=54321,
        dst_ip=Config.serviceIp,
        dst_port=443,
        protocol="TCP",
        packets=0,
        bytes=0,
        tcp_flags=16,
    )
    webDataUDP: WebRecordData = WebRecordData(
            start_time="2025-01-15T12:34:56.789Z",
            duration_ms=1250.5,
            src_ip=clientIP,
            src_port=54321,
            dst_ip=Config.serviceIp,
            dst_port=443,
            protocol="UDP",
            packets=12,
            bytes=2048,
            tcp_flags=2,
        )
    webDataNull: WebRecordData = WebRecordData(
                start_time="2025-01-15T12:34:56.789Z",
                duration_ms=1250.5,
                src_ip=clientIP,
                src_port=54321,
                dst_ip=Config.serviceIp,
                dst_port=400,
                protocol="TCP",
                packets=12,
                bytes=2048,
                tcp_flags=None,
            )
    webDataFinClient: WebRecordData = WebRecordData(
                    start_time="2025-01-15T12:34:56.789Z",
                    duration_ms=1250.5,
                    src_ip=clientIP,
                    src_port=54321,
                    dst_ip=Config.serviceIp,
                    dst_port=400,
                    protocol="TCP",
                    packets=12,
                    bytes=2048,
                    tcp_flags=1,
                )
    webDataFinService: WebRecordData = WebRecordData(
                        start_time="2025-01-15T12:34:56.789Z",
                        duration_ms=1250.5,
                        src_ip=Config.serviceIp,
                        src_port=54321,
                        dst_ip=clientIP,
                        dst_port=400,
                        protocol="TCP",
                        packets=12,
                        bytes=2048,
                        tcp_flags=1,
                    )
    webDataPsh: WebRecordData = WebRecordData(
                        start_time="2025-01-15T12:34:56.789Z",
                        duration_ms=1250.5,
                        src_ip=clientIP,
                        src_port=54321,
                        dst_ip=Config.serviceIp,
                        dst_port=400,
                        protocol="TCP",
                        packets=12,
                        bytes=2048,
                        tcp_flags=8,
                    )
    webData1s: WebRecordData = WebRecordData(
                        start_time="2025-01-15T12:34:58.789Z",
                        duration_ms=1250.5,
                        src_ip=clientIP,
                        src_port=54321,
                        dst_ip=Config.serviceIp,
                        dst_port=400,
                        protocol="TCP",
                        packets=12,
                        bytes=2048,
                        tcp_flags=8,
                    )
    webData60s: WebRecordData = WebRecordData(
                            start_time="2025-01-15T12:36:00.789Z",
                            duration_ms=1250.5,
                            src_ip=clientIP,
                            src_port=54321,
                            dst_ip=Config.serviceIp,
                            dst_port=400,
                            protocol="TCP",
                            packets=12,
                            bytes=2048,
                            tcp_flags=8,
                        )
    webData10s: WebRecordData = WebRecordData(
                            start_time="2025-01-15T12:35:20.789Z",
                            duration_ms=1250.5,
                            src_ip=clientIP,
                            src_port=54321,
                            dst_ip=Config.serviceIp,
                            dst_port=400,
                            protocol="TCP",
                            packets=12,
                            bytes=2048,
                            tcp_flags=8,
                        )
    def setUp(self):
        self.flowHandler = FlowProcessor()

    def test_detection(self):
        self.flowHandler.ClassifyFlow(self.webDataSyn)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],0)
        self.flowHandler.ClassifyFlow(self.webDataAck)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],1)
        self.flowHandler.ClassifyFlow(self.webDataUDP)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][443],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],1)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],1)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],1)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],1)
        self.flowHandler.ClassifyFlow(self.webDataNull)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][443],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][400],1)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],1)
        self.flowHandler.ClassifyFlow(self.webDataFinClient)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][443],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][400],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],1)
        self.flowHandler.ClassifyFlow(self.webDataFinService)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].OpenConnection[0],1)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.Brute][0],1)
        self.flowHandler.ClassifyFlow(self.webDataPsh)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.DoSHulk][0],1)
        self.assertEqual(self.flowHandler.flowData.flowPatternData.AvgPacketAmount[0],7)
        self.assertEqual(self.flowHandler.flowData.flowPatternData.TotalPacketSize[0],6*2048)
        self.flowHandler.ClassifyFlow(self.webData1s)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][443],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[0][400],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],2)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],2)
        self.flowHandler.ClassifyFlow(self.webData10s)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[1][443],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[1][400],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],2)
        self.flowHandler.ClassifyFlow(self.webData60s)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[2][443],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].PortList[2][400],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][0],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][1],0)
        self.assertEqual(self.flowHandler.flowData.IPRegistry["192.0.2.10"].DetectionValues[RuleDetectionTypes.PortScan][2],0)

    def test_brute_force_tracks_rejections_per_client_and_server_port(self):
        client = "192.0.2.10"
        other_client = "192.0.2.11"

        def rejection(dst_ip, server_port):
            return WebRecordData(
                start_time=self.webDataSyn.start_time,
                duration_ms=0,
                src_ip=Config.serviceIp,
                src_port=server_port,
                dst_ip=dst_ip,
                dst_port=54321,
                protocol="TCP",
                packets=1,
                bytes=60,
                tcp_flags=1,
            )

        self.flowHandler.ClassifyFlow(rejection(client, 443))
        self.flowHandler.ClassifyFlow(rejection(client, 443))
        self.flowHandler.ClassifyFlow(rejection(client, 22))
        self.flowHandler.ClassifyFlow(rejection(other_client, 443))

        client_profile = self.flowHandler.flowData.IPRegistry[client]
        other_profile = self.flowHandler.flowData.IPRegistry[other_client]
        self.assertEqual(client_profile.DetectionValues[RuleDetectionTypes.Brute], [2, 2, 2])
        self.assertEqual(other_profile.DetectionValues[RuleDetectionTypes.Brute], [1, 1, 1])
        self.assertEqual(client_profile.RejectedPortsList[0][443], 2)
        self.assertEqual(client_profile.RejectedPortsList[0][22], 1)

    def test_rejected_port_counters_remain_window_scoped_after_rollover(self):
        client = "192.0.2.10"

        def rejection(timestamp):
            return WebRecordData(
                start_time=timestamp,
                duration_ms=0,
                src_ip=Config.serviceIp,
                src_port=443,
                dst_ip=client,
                dst_port=54321,
                protocol="TCP",
                packets=1,
                bytes=60,
                tcp_flags=1,
            )

        self.flowHandler.ClassifyFlow(rejection("2025-01-15T12:34:56.789Z"))
        self.flowHandler.ClassifyFlow(WebRecordData(
            start_time="2025-01-15T12:34:58.789Z",
            duration_ms=0,
            src_ip=client,
            src_port=50000,
            dst_ip=Config.serviceIp,
            dst_port=80,
            protocol="UDP",
            packets=1,
            bytes=60,
            tcp_flags=None,
        ))

        profile = self.flowHandler.flowData.IPRegistry[client]
        self.assertEqual(len(profile.RejectedPortsList), len(Config.TimeWindows))
        self.assertEqual(profile.RejectedPortsList[0][443], 0)
        self.assertEqual(profile.RejectedPortsList[1][443], 1)
        self.assertEqual(profile.RejectedPortsList[2][443], 1)




if __name__ == '__main__':
    main()