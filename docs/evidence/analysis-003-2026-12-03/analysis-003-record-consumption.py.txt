"""ANALYSIS-003 test tool: runs the unmodified analysis service (main.py) and records every flow in the
order in which the service really processes it, with its Kafka position and the alerts it raised.
Mounted by scripts/compose.analysis-003-recorder.yaml; output: /tmp/consumption.jsonl in the container."""
import json, sys, time
from dataclasses import asdict
sys.path.insert(0, "/app")
import Decoder
import DatasetRouter
import main

out = open("/tmp/consumption.jsonl", "w", buffering=1)
current = {}
decode, classify = Decoder.decode_message, DatasetRouter.DatasetRouter.ClassifyFlow


def decode_message(msg):
    current.update(partition=msg.partition(), offset=msg.offset(), create_ms=msg.timestamp()[1],
                   received_ms=time.time() * 1000)
    return decode(msg)


def classify_flow(self, dataset, flow):
    alerts = classify(self, dataset, flow)
    out.write(json.dumps({**current, "dataset": dataset, "flow": asdict(flow),
                          "alerts": [asdict(a) for a in alerts]}) + "\n")
    return alerts


Decoder.decode_message = decode_message
DatasetRouter.DatasetRouter.ClassifyFlow = classify_flow
main.main()
