"""NSE five-minute session slots, measured from the regular open."""

import datetime as dt

OPEN = dt.time(9, 15)
BAR = dt.timedelta(minutes=5)
MAX_MISSING = 2


def slot_count(flat_by: dt.time) -> int:
    minutes = flat_by.hour * 60 + flat_by.minute - (OPEN.hour * 60 + OPEN.minute)
    if minutes <= 0 or minutes % 5 or flat_by.second or flat_by.microsecond:
        raise ValueError("flat_by must be on the five-minute grid after the NSE open")
    return minutes // 5


def slot_for(timestamp: dt.datetime) -> int | None:
    minutes = timestamp.hour * 60 + timestamp.minute - (OPEN.hour * 60 + OPEN.minute)
    if minutes < 0 or minutes % 5 or timestamp.second or timestamp.microsecond:
        return None
    return minutes // 5
