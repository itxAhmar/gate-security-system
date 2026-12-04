# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
timeutil.py
All 'what day is it' decisions use ONE configured time zone (default Asia/Karachi), not
whatever the server happens to be set to. This matters on cloud machines (Kaggle/Colab)
which run in UTC: without it, 'today' would roll over at 5 am Pakistan time.
Change it with the UGV_TIMEZONE environment variable or the Settings page.
"""
import os
from datetime import datetime, timedelta, timezone

DEFAULT_TZ = os.environ.get("UGV_TIMEZONE", "Asia/Karachi")
_cache = {}


def get_tz(name: str = None):
    name = (name or DEFAULT_TZ or "UTC").strip()
    if name in _cache:
        return _cache[name]
    tz = None
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(name)
    except Exception:
        if name == "Asia/Karachi":
            tz = timezone(timedelta(hours=5), "PKT")      # Pakistan has no daylight saving
        else:
            tz = timezone.utc
    _cache[name] = tz
    return tz


def is_valid_tz(name: str) -> bool:
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(name)
        return True
    except Exception:
        return name == "Asia/Karachi"


def to_dt(ts_ms: int, tzname: str = None) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, get_tz(tzname))


def fmt_date(ts_ms: int, tzname: str = None) -> str:
    return to_dt(ts_ms, tzname).strftime("%Y-%m-%d")


def fmt_time(ts_ms: int, tzname: str = None) -> str:
    return to_dt(ts_ms, tzname).strftime("%H:%M:%S")


def today_str(tzname: str = None) -> str:
    return datetime.now(get_tz(tzname)).strftime("%Y-%m-%d")


def now_hhmm(tzname: str = None) -> str:
    return datetime.now(get_tz(tzname)).strftime("%H:%M")


def day_range_ms(date_str: str, tzname: str = None):
    """'2026-11-21' -> (start_ms, end_ms) of that local day (both inclusive)."""
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=get_tz(tzname))
    start = int(d.timestamp() * 1000)
    nxt = (d + timedelta(days=1)).replace(tzinfo=get_tz(tzname))
    return start, int(nxt.timestamp() * 1000) - 1


def month_range_ms(month_str: str, tzname: str = None):
    """'2026-11' -> (start_ms, end_ms) of that local month."""
    d = datetime.strptime(month_str + "-01", "%Y-%m-%d").replace(tzinfo=get_tz(tzname))
    nm = (d.replace(day=28) + timedelta(days=4)).replace(day=1, tzinfo=get_tz(tzname))
    return int(d.timestamp() * 1000), int(nm.timestamp() * 1000) - 1


def parse_date(s: str) -> bool:
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except Exception:
        return False


def parse_month(s: str) -> bool:
    try:
        datetime.strptime(s + "-01", "%Y-%m-%d")
        return True
    except Exception:
        return False
