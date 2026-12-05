import calendar
from datetime import datetime


def add_months(value: datetime, months: int) -> datetime:
    """Same day N months later, clamped to the month's last day (31 Jan + 1 = 28/29 Feb)."""
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def month_bounds(year: int, month: int, tz) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=tz)
    return start, add_months(start, 1)
