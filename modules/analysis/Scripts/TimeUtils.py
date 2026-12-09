from datetime import datetime, timedelta, timezone


class TimeUtils:

    @staticmethod
    def parse(time_str: str) -> datetime:
        return datetime.fromisoformat(time_str.replace("Z", "+00:00"))

    @staticmethod
    def add(time: datetime, seconds: float = 0, milliseconds: float = 0) -> datetime:
        return time + timedelta(seconds=seconds, milliseconds=milliseconds)

    @staticmethod
    def is_older(time1: datetime, time2: datetime) -> bool:
        return time1 < time2

    @staticmethod
    def to_string(time: datetime) -> str:
        # keep the full precision of the event time (the importer's flows carry microseconds): a window that starts at
        # a flow's start must not be shifted by rounding
        us = time.microsecond
        spec = "seconds" if us == 0 else "milliseconds" if us % 1000 == 0 else "microseconds"
        return time.astimezone(timezone.utc).isoformat(timespec=spec).replace("+00:00", "Z")