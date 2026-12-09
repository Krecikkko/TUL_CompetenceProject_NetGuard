"""Issue #12: importing the same data again under the same dataset id must give the same detections.

Runs the real service (main.py) with Kafka replaced by the fake of known_defects/DatasetIsolationTests.py.
"""
from collections import Counter
from pathlib import Path
from unittest import TestCase, main
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / "known_defects"))
import DatasetIsolationTests as harness  # noqa: E402


class ImportMessage(harness.Message):
    """A flow of one import: the tag is "<dataset>|<ingestion id>"."""

    def headers(self):
        dataset, ingestion = self._dataset.split("|")
        return [("netguard-flow-id", f"{ingestion}-{self._offset}".encode()),
                ("netguard-ingestion-id", ingestion.encode()), ("netguard-source-type", b"PCAP"),
                ("netguard-dataset-id", dataset.encode())]


class ReplayTests(TestCase):
    def setUp(self):
        self.saved, harness.Message = harness.Message, ImportMessage

    def tearDown(self):
        harness.Message = self.saved

    def test_reimport_under_the_same_dataset_id_gives_the_same_detections(self):
        data = harness.generated_dataset(7, n=3000, span=150.0)   # longer than the longest window (60 s)
        once = harness.detections([("D|ing-1", f) for f in data])
        twice = harness.detections([("D|ing-1", f) for f in data] + [("D|ing-2", f) for f in data])
        self.assertTrue(once)
        self.assertEqual(twice, Counter({k: 2 * v for k, v in once.items()}))

    def test_concurrent_imports_of_one_dataset_share_the_state(self):
        """Two importers of one capture, a few seconds apart in event time: no reset, as for one importer."""
        data = harness.generated_dataset(8, n=3000, span=150.0)
        single = harness.detections([("D|ing-1", f) for f in data])
        parts = [("D|ing-a" if i % 2 else "D|ing-b", f) for i, f in enumerate(data)]
        self.assertEqual(harness.detections(parts), single)


if __name__ == "__main__":
    main()
