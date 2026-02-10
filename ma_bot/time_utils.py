import calendar
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")


def now_moscow() -> datetime:
    """Текущее время в московском часовом поясе."""
    return datetime.now(MSK)


def get_target_date(date_str: Optional[str] = None, tz: ZoneInfo = MSK) -> date:
    if date_str:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    now = datetime.now(tz)
    return (now - timedelta(days=1)).date()


def get_day_bounds(target: date, tz: ZoneInfo = MSK) -> Tuple[datetime, datetime]:
    start = datetime.combine(target, time.min).replace(tzinfo=tz)
    end = datetime.combine(target, time.max).replace(tzinfo=tz)
    return start, end


def parse_struct_time(struct_time) -> datetime:
    timestamp = calendar.timegm(struct_time)
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)
