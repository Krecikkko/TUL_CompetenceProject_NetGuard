import os

from kafkaReciever import FlowReceiver
from FlowHandler import FlowProcessor
from kafkaProducer import AlertProducer
from AlertCrafter import *
from DatasetRouter import DatasetRouter

# 127.0.0.1:9094 is the broker's host-side listener; inside the compose
# network use KAFKA_BOOTSTRAP_SERVERS=kafka:9092.
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9094")


def main():

    # Initialize Kafka receiver
    flow_receiver = FlowReceiver(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        group_id="netguard-analysis",
        topic="flows.normalized"
    )

    # Initialize detection engine: one independent FlowProcessor + AlertCrafterLogic per
    # dataset (Kafka header netguard-dataset-id); messages without it share one default state
    dataset_router = DatasetRouter()
    # Initialize Kafka producer
    alert_producer = AlertProducer(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        topic="detections.created"
    )

    print("NetGuard Detection Engine started...")

    try:
        while True:

            # Receive network flow
            received = flow_receiver.receive_with_dataset()
            dataset_router.EvictIdle()

            if received is None:
                continue
            dataset_id, flow = received

            # Classify flow in its dataset's state and publish the alerts it generated
            for alert in dataset_router.ClassifyFlow(dataset_id, flow):
                alert_producer.produceAlert(alert)

    except KeyboardInterrupt:
        print("Stopping NetGuard Detection Engine...")

    finally:
        alert_producer.flush()
        flow_receiver.close()

        print("NetGuard Detection Engine stopped.")


if __name__ == "__main__":
    main()