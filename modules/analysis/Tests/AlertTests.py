from datetime import timedelta
from math import sqrt
from pathlib import Path
from unittest import TestCase, main
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))

from AlertCrafter import AlertCrafterLogic
from AlertParams import AlertTypes
from Config import Config
from FlowDetectionParams import FlowDetectionData, RuleDetectionTypes
from FlowHandler import FlowProcessor
from StatisticsListBehaviour import ZScoreBehaviour
from TimeUtils import TimeUtils
from WebData import WebRecordData


class TestAlertGeneration(TestCase):
    client_ip = "192.0.2.10"

    def setUp(self):
        config_fields = (
            "TimeWindows",
            "PortConnectedTresh",
            "UnclosedConnectionsTresh",
            "PSHRequestsSent",
            "BruteConnectionsTresh",
            "AvgPacketSize",
            "AvgFlowPerS",
            "SeverityMulti",
            "MinimumDataForStatistical",
            "MaximumDataForStatistical",
            "LowDataSampleStatModifier",
            "PerHostStatistical",
        )
        self.original_config = {name: getattr(Config, name) for name in config_fields}
        self.addCleanup(self._restore_config)

        Config.TimeWindows = [1, 10, 60]
        Config.PortConnectedTresh = [1000] * 3
        Config.UnclosedConnectionsTresh = [1000] * 3
        Config.PSHRequestsSent = [1000] * 3
        Config.BruteConnectionsTresh = [1000] * 3
        Config.AvgPacketSize = [10000] * 3
        Config.AvgFlowPerS = [1000] * 3
        Config.SeverityMulti = [1, 1.5, 2]
        Config.MinimumDataForStatistical = 10
        Config.MaximumDataForStatistical = 2000
        Config.LowDataSampleStatModifier = 1.2
        Config.PerHostStatistical = False
        self._new_harness()

    def _restore_config(self):
        for name, value in self.original_config.items():
            setattr(Config, name, value)

    def _new_harness(self):
        self.flow_processor = FlowProcessor()
        self.alert_crafter = AlertCrafterLogic()
        self.alert_crafter.alertQueue = []
        self.flow_processor.SetAlertCrafter(self.alert_crafter)

    def _flow(self, protocol="TCP", tcp_flags: int | None = 16, byte_count=100,
              src_ip=None, dst_port=443):
        if src_ip is None:
            src_ip = self.client_ip
        dst_ip = Config.serviceIp if src_ip != Config.serviceIp else self.client_ip
        return WebRecordData(
            start_time="2025-01-15T12:34:56.789Z",
            duration_ms=0,
            src_ip=src_ip,
            src_port=54321,
            dst_ip=dst_ip,
            dst_port=dst_port,
            protocol=protocol,
            packets=1,
            bytes=byte_count,
            tcp_flags=tcp_flags,
        )

    def _assert_alert(self, alert, flow, window, method, rule_id, alert_type,
                      feature_name, feature_value, severity, confidence,
                      window_start=None, src=None, dst=None):
        """src / dst default to the flow's addresses; window_start defaults to the flow's start time (the flow
        opened the window)."""
        self.assertEqual(alert.method, method.upper())
        self.assertEqual(alert.rule_id, rule_id)
        self.assertEqual(alert.type, alert_type)
        self.assertEqual(alert.severity, severity)
        self.assertAlmostEqual(alert.confidence, confidence)
        self.assertEqual(alert.src_ip, src or flow.src_ip)
        self.assertEqual(alert.dst_ip, dst or flow.dst_ip)
        self.assertEqual(alert.duration_seconds, window)
        expected_start = window_start or TimeUtils.parse(flow.start_time)
        self.assertEqual(alert.window_start, TimeUtils.to_string(expected_start))
        self.assertTrue(alert.timestamp)
        # the primary feature first, then further measured evidence (F03, F09): all numeric
        self.assertEqual(alert.features[0].name, feature_name)
        self.assertEqual(alert.features[0].value, feature_value)
        for feature in alert.features:
            self.assertIsInstance(feature.value, (int, float))
        self.assertTrue(alert.explanation)

    def _assert_rule_alerts(self, flow, rule_id, alert_type, feature_name, feature_value, src=None, dst=None):
        alerts = self.alert_crafter.alertQueue
        self.assertEqual(len(alerts), len(Config.TimeWindows))
        for alert, window in zip(alerts, Config.TimeWindows):
            with self.subTest(window=window):
                self._assert_alert(
                    alert, flow, window, "RULE", rule_id, alert_type,
                    feature_name, feature_value, "HIGH", 1.0, src=src, dst=dst,
                )

    def _assert_statistical_alert(self, flow, window, rule_id, alert_type,
                                  feature_name, feature_value, baseline, window_index,
                                  score_floor=2.5, window_start=None, src=None, dst=None):
        alerts = self.alert_crafter.alertQueue
        self.assertEqual(len(alerts), 1)
        mean = sum(baseline) / len(baseline)
        variance = sum((value - mean) ** 2 for value in baseline) / (len(baseline) - 1)
        score = (feature_value - mean) / sqrt(variance)
        self.assertGreater(score, score_floor)
        multi = score / 2.5
        if multi > Config.SeverityMulti[2]:
            severity = "CRITICAL"
        elif multi > Config.SeverityMulti[1]:
            severity = "HIGH"
        elif multi > Config.SeverityMulti[0]:
            severity = "MEDIUM"
        else:
            severity = "LOW"
        confidence = max(
            0.0,
            min(1.0, (multi - Config.SeverityMulti[0]) /
                (Config.SeverityMulti[2] - 1)),
        )
        self._assert_alert(
            alerts[0], flow, window, "STATISTICAL", rule_id, alert_type,
            feature_name, feature_value, severity, confidence,
            window_start=window_start, src=src, dst=dst,
        )

    def _seed_behavior(self, behavior, values):
        for value in values:
            behavior.Add(value)

    def _prepare_pattern_window_ends(self, flow):
        flow_time = TimeUtils.parse(flow.start_time)
        self.flow_processor.flowData.patternWindowEnd = [
            TimeUtils.add(flow_time, window)
            for window in Config.TimeWindows
        ]

    def _seed_rule_mean_for_increment(self, rule, index, current_value):
        mean = self.flow_processor.flowData.flowPatternData.RuleMeans[rule][index]
        previous_value = current_value - 1
        mean.counts[previous_value] = 1
        mean.n = 1
        mean.total_sum = previous_value
        mean.sum_sq = previous_value * previous_value

    def _seed_detection_behaviour(self, rule, values, index):
        self._seed_behavior(
            self.flow_processor.flowData.flowPatternData.RuleBehaviours[rule][index],
            values,
        )

    def test_rule_port_scan_each_window(self):
        Config.PortConnectedTresh = [1] * 3
        flow = self._flow(tcp_flags=2)

        self.flow_processor.ClassifyFlow(flow)
        flow = self._flow(tcp_flags=2,dst_port=102)
        self.flow_processor.ClassifyFlow(flow)

        self._assert_rule_alerts(
            flow, "PORT_SCAN", "PORT_SCAN", "Ports Scanned", 2,
        )

    def test_rule_slowloris_each_window(self):
        Config.UnclosedConnectionsTresh = [1] * 3
        flow = self._flow(tcp_flags=2)
        ack_flow = self._flow(tcp_flags=16)

        for _ in range(2):
            self.flow_processor.ClassifyFlow(ack_flow)
            self.flow_processor.ClassifyFlow(flow)

        profile = self.flow_processor.flowData.IPRegistry[self.client_ip]
        self.assertEqual(profile.SynPackets, [2] * 3)
        self.assertEqual(profile.AckPackets, [2] * 3)
        self.assertEqual(profile.OpenConnection, [2] * 3)

        self._assert_rule_alerts(
            flow, "DoS_Slowloris", "DOS_LIKE", "Maintained open connections", 2,
        )

    def test_static_pattern_cycle_resets_expired_window_data(self):
        self.flow_processor.ClassifyFlow(self._flow(tcp_flags=16))
        self.flow_processor.ClassifyFlow(self._flow(tcp_flags=2))

        later_flow = self._flow(protocol="UDP", tcp_flags=None)
        later_flow.start_time = TimeUtils.add(
            TimeUtils.parse(later_flow.start_time), seconds=2,
        ).isoformat()
        self.flow_processor.ClassifyFlow(later_flow)

        profile = self.flow_processor.flowData.IPRegistry[self.client_ip]
        self.assertEqual(profile.SynPackets, [0, 1, 1])
        self.assertEqual(profile.AckPackets, [0, 1, 1])
        self.assertEqual(profile.OpenConnection, [0, 1, 1])
        self.assertEqual(profile.DetectionValues[RuleDetectionTypes.DoSSlow], [0, 1, 1])

    def test_rule_hulk_each_window(self):
        Config.PSHRequestsSent = [1] * 3
        flow = self._flow(tcp_flags=8)

        self.flow_processor.ClassifyFlow(flow)
        self.flow_processor.ClassifyFlow(flow)
        self._assert_rule_alerts(
            flow, "DoS_Hulk", "DOS_LIKE", "PSH requests amount", 2,
        )

    def test_rule_brute_force_each_window(self):
        Config.BruteConnectionsTresh = [1,1,1]
        #profile = FlowDetectionData()
        #self.flow_processor.flowData.IPRegistry[self.client_ip] = profile
        flow = self._flow(tcp_flags=1, src_ip=Config.serviceIp)

        self.flow_processor.ClassifyFlow(flow)
        self.flow_processor.ClassifyFlow(flow)

        # the service sent the closing flow; the detected host is the client, the target the service
        self._assert_rule_alerts(
            flow, "BRUTE_FORCE_LIKE", "BRUTE_FORCE_LIKE", "Failed connections amount", 2,
            src=self.client_ip, dst=Config.serviceIp,
        )

    def test_rule_heavy_traffic_each_window(self):
        Config.AvgFlowPerS = [1] * 3
        self.flow_processor.flowData.shouldSendPatternAlerts = [True] * 3
        flow = self._flow()

        self.flow_processor.ClassifyFlow(flow)
        self.flow_processor.ClassifyFlow(flow)

        self._assert_rule_alerts(
            flow, "Abnormal_Connection_Heavy_Traffic", "ABNORMAL_CONNECTION_PATTERN",
            "Average traffic amount", 2,
        )

    def test_rule_big_payloads_each_window(self):
        Config.AvgPacketSize = [550] * 3
        self.flow_processor.flowData.shouldSendPatternAlerts = [True] * 3
        flow = self._flow(byte_count=100)

        for _ in range(Config.MinimumDataForStatistical + 1):
            self.flow_processor.ClassifyFlow(flow)

        self._assert_rule_alerts(
            flow, "Abnormal_Connection_Big_Payloads", "ABNORMAL_CONNECTION_PATTERN",
            "Average payload size", 100 * (Config.MinimumDataForStatistical + 1),
        )

    def test_zscore_port_scan_each_window(self):
        Config.PerHostStatistical = True   # the optional per-host z-score method
        Config.PortConnectedTresh = [1000] * 3

        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                profile = FlowDetectionData()
                for index in range(3):
                    for port in range(2000, 2020):
                        profile.PortList[index].add(port)
                    profile.DetectionValues[RuleDetectionTypes.PortScan][index] = 20
                    self._seed_detection_behaviour(
                        RuleDetectionTypes.PortScan, [1] * 20 + [10], index,
                    )
                self.flow_processor.flowData.IPRegistry[self.client_ip] = profile
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                flow = self._flow(protocol="UDP", tcp_flags=None, dst_port=2000)
                self._prepare_pattern_window_ends(flow)

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "PORT_SCAN", "PORT_SCAN", "Ports Scanned", 20,
                    [1] * 20 + [10], window_index,
                )

    def test_zscore_slowloris_each_window(self):
        Config.PerHostStatistical = True   # the optional per-host z-score method
        Config.UnclosedConnectionsTresh = [1000] * 3

        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                profile = FlowDetectionData()
                for index in range(3):
                    profile.SynPackets[index] = 5
                    profile.AckPackets[index] = 5
                    profile.OpenConnection[index] = 5
                    profile.DetectionValues[RuleDetectionTypes.DoSSlow][index] = 5
                    self._seed_rule_mean_for_increment(RuleDetectionTypes.DoSSlow, index, 6)
                    self._seed_detection_behaviour(
                        RuleDetectionTypes.DoSSlow, [1] * 20 + [5], index,
                    )
                self.flow_processor.flowData.IPRegistry[self.client_ip] = profile
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                flow = self._flow(tcp_flags=18)
                self._prepare_pattern_window_ends(flow)

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "DoS_Slowloris", "DOS_LIKE",
                    "Maintained open connections", 6,
                    [1] * 20 + [5], window_index,
                )

    def test_zscore_hulk_each_window(self):
        Config.PerHostStatistical = True   # the optional per-host z-score method
        Config.PSHRequestsSent = [1000] * 3

        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                profile = FlowDetectionData()
                for index in range(3):
                    profile.DetectionValues[RuleDetectionTypes.DoSHulk][index] = 10
                    self._seed_rule_mean_for_increment(RuleDetectionTypes.DoSHulk, index, 11)
                    self._seed_detection_behaviour(
                        RuleDetectionTypes.DoSHulk, [1] * 20 + [10], index,
                    )
                self.flow_processor.flowData.IPRegistry[self.client_ip] = profile
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                flow = self._flow(tcp_flags=8)
                self._prepare_pattern_window_ends(flow)

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "DoS_Hulk", "DOS_LIKE", "PSH requests amount", 11,
                    [1] * 20 + [10], window_index,
                )

    def test_zscore_brute_force_each_window(self):
        Config.PerHostStatistical = True   # the optional per-host z-score method
        Config.BruteConnectionsTresh = [1000] * 3

        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                profile = FlowDetectionData()
                for index in range(3):
                    profile.DetectionValues[RuleDetectionTypes.Brute][index] = 10
                    profile.RejectedPortsList[index][54321] = 10
                    self._seed_rule_mean_for_increment(RuleDetectionTypes.Brute, index, 11)
                    self._seed_detection_behaviour(
                        RuleDetectionTypes.Brute, [1] * 20 + [10], index,
                    )
                self.flow_processor.flowData.IPRegistry[self.client_ip] = profile
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                flow = self._flow(tcp_flags=1, src_ip=Config.serviceIp)
                self._prepare_pattern_window_ends(flow)

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "BRUTE_FORCE_LIKE", "BRUTE_FORCE_LIKE",
                    "Failed connections amount", 11, [1] * 20 + [10], window_index,
                    src=self.client_ip, dst=Config.serviceIp,
                )

    def test_zscore_packet_amount_each_window(self):
        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                flow = self._flow(byte_count=1)
                pattern = self.flow_processor.flowData.flowPatternData
                pattern.AvgPacketAmount[window_index] = Config.MinimumDataForStatistical + 1
                self._seed_behavior(
                    pattern.AvgPacketAmountStats[window_index],
                    [1] * 20 + [2],
                )
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                self.flow_processor.flowData.patternWindowEnd[window_index] = (
                    TimeUtils.parse(flow.start_time) - timedelta(seconds=1)
                )
                # content of the closed window (its last flow); the new flow lies outside it
                self.flow_processor.lastFlow[window_index] = flow

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "Abnormal_Connection_Heavy_Traffic",
                    "ABNORMAL_CONNECTION_PATTERN", "Average traffic amount",
                    Config.MinimumDataForStatistical + 1, [1] * 20 + [2],
                    window_index, score_floor=3,
                    window_start=TimeUtils.parse(flow.start_time) - timedelta(seconds=1 + window),
                )

    def test_zscore_packet_size_each_window(self):
        for window_index, window in enumerate(Config.TimeWindows):
            with self.subTest(window=window):
                self._new_harness()
                flow = self._flow(byte_count=100)
                pattern = self.flow_processor.flowData.flowPatternData
                pattern.TotalPacketSize[window_index] = 1100
                self._seed_behavior(
                    pattern.TotalPacketSizeStats[window_index],
                    [100] * 20 + [200],
                )
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                self.flow_processor.flowData.patternWindowEnd[window_index] = (
                    TimeUtils.parse(flow.start_time) - timedelta(seconds=1)
                )
                # content of the closed window (its last flow); the new flow lies outside it
                self.flow_processor.lastFlow[window_index] = flow

                self.flow_processor.ClassifyFlow(flow)

                self._assert_statistical_alert(
                    flow, window, "Abnormal_Connection_Big_Payloads",
                    "ABNORMAL_CONNECTION_PATTERN", "Average payload size", 1100,
                    [100] * 20 + [200], window_index, score_floor=3,
                    window_start=TimeUtils.parse(flow.start_time) - timedelta(seconds=1 + window),
                )

    def test_pattern_statistics_below_three_sigma_do_not_alert(self):
        baseline = [0] * 11 + [2] * 10
        mean = sum(baseline) / len(baseline)
        variance = sum((value - mean) ** 2 for value in baseline) / (len(baseline) - 1)
        score = (4 - mean) / sqrt(variance)
        self.assertGreater(score, 2.5)
        self.assertLess(score, 3)

        for window_index in range(len(Config.TimeWindows)):
            with self.subTest(window=Config.TimeWindows[window_index]):
                self._new_harness()
                flow = self._flow(byte_count=1)
                pattern = self.flow_processor.flowData.flowPatternData
                pattern.AvgPacketAmount[window_index] = 3
                self._seed_behavior(
                    pattern.AvgPacketAmountStats[window_index],
                    baseline,
                )
                self.flow_processor.flowData.shouldSendPatternAlerts[window_index] = True
                self.flow_processor.flowData.patternWindowEnd[window_index] = (
                    TimeUtils.parse(flow.start_time) - timedelta(seconds=1)
                )

                self.flow_processor.ClassifyFlow(flow)

                self.assertEqual(self.alert_crafter.alertQueue, [])

    def test_simplified_alert_list_suppresses_duplicates(self):
        flow = self._flow()
        flow_time = TimeUtils.parse(flow.start_time)
        self.flow_processor.flowData.patternWindowEnd = [
            TimeUtils.add(flow_time, window)
            for window in Config.TimeWindows
        ]
        for window_index, window in enumerate(Config.TimeWindows):
            self.alert_crafter.CraftAlert(
                "RULE", "Medium", 1.0, flow, window_index,self.flow_processor.flowData.patternWindowEnd[window_index],
                AlertTypes.PORT_SCAN, 5,
            )
            self.alert_crafter.CraftAlert(
                "RULE", "Medium", 1.0, flow, window_index,self.flow_processor.flowData.patternWindowEnd[window_index],
                AlertTypes.PORT_SCAN, 8,
            )

        self.assertEqual(len(self.alert_crafter.alertQueue), len(Config.TimeWindows))
        self.assertEqual(
            [alert.duration_seconds for alert in self.alert_crafter.alertQueue],
            Config.TimeWindows,
        )

    def test_simplified_alert_list_cleans_up_at_each_pattern_cycle(self):
        Config.PortConnectedTresh = [0.5, 1000, 1000]
        flow = self._flow(tcp_flags=2)
        current_time = TimeUtils.parse(flow.start_time)
        self.flow_processor.flowData.shouldSendPatternAlerts = [True] * 3
        self.flow_processor.flowData.patternWindowEnd = [
            current_time - timedelta(seconds=1) for _ in Config.TimeWindows
        ]

        for window_index in range(len(Config.TimeWindows)):
            self.alert_crafter.simplifiedAlertList[window_index].add(
                flow.src_ip, "RULE", "HIGH", AlertTypes.PORT_SCAN,
            )

        self.flow_processor.ClassifyFlow(flow)
        self.assertEqual(len(self.alert_crafter.alertQueue), 1)

        for window_index in range(len(Config.TimeWindows)):
            self.alert_crafter.CraftAlert(
                "RULE", "HIGH", 1.0, flow, window_index,self.flow_processor.flowData.patternWindowEnd[window_index],
                AlertTypes.PORT_SCAN, 1,
            )
        self.assertEqual(len(self.alert_crafter.alertQueue), 3)

        next_cycle_flow = self._flow(tcp_flags=2)
        self.flow_processor.flowData.patternWindowEnd = [
            current_time - timedelta(seconds=1) for _ in Config.TimeWindows
        ]
        self.flow_processor.ClassifyFlow(next_cycle_flow)
        self.assertEqual(len(self.alert_crafter.alertQueue), 4)

        for window_index in range(len(Config.TimeWindows)):
            self.alert_crafter.CraftAlert(
                "RULE", "HIGH", 1.0, next_cycle_flow, window_index,self.flow_processor.flowData.patternWindowEnd[window_index],
                AlertTypes.PORT_SCAN, 1,
            )
        self.assertEqual(len(self.alert_crafter.alertQueue), 6)
if __name__ == '__main__':
    main()
    