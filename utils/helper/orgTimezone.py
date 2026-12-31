from datetime import date, datetime, time, timedelta, timezone, tzinfo
import re
from zoneinfo import ZoneInfo

DEFAULT_WEEKLY_OFF_DAYS = ["saturday", "sunday"]


def parse_timezone(value: str | None) -> tzinfo:
    """Supports "UTC", "UTC+05:30" and names like "Asia/Kolkata". Falls back to UTC."""

    if not value:
        return timezone.utc

    value = value.strip()
    match = re.fullmatch(r"UTC(?:([+-])(\d{1,2}):?(\d{2})?)?", value)

    if match:
        sign, hours, minutes = match.groups()

        if not sign:
            return timezone.utc

        offset = timedelta(hours=int(hours), minutes=int(minutes or 0))
        return timezone(-offset if sign == "-" else offset)

    try:
        return ZoneInfo(value)
    except Exception:
        return timezone.utc


def get_org_timezone(organization) -> tzinfo:
    settings = organization.organization_settings if organization else None
    return parse_timezone(settings.default_timezone if settings else None)


def get_weekly_off_days(organization) -> tzinfo:
    settings = organization.organization_settings if organization else None

    if not settings or settings.weekly_off_days is None:
        return DEFAULT_WEEKLY_OFF_DAYS
    return settings.weekly_off_days


def is_weekly_off(organization, day: date) -> bool:
    return day.strftime("%A").lower() in get_weekly_off_days(organization)


def to_local(utc_datetime: datetime, tz: tzinfo) -> datetime:
    """Database time (UTC without timezone) -> organization time."""
    return utc_datetime.replace(tzinfo=timezone.utc).astimezone(tz)


def local_midnight_to_utc(day: date, tz: tzinfo) -> datetime:
    """Start of a local day -> UTC without timezone, the format stored in the database."""
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def get_day_range_utc(tz: tzinfo, day: date | None = None) -> tuple[datetime, datetime]:
    day = day or datetime.now(tz).date()
    return local_midnight_to_utc(day, tz), local_midnight_to_utc(day + timedelta(days=1), tz)


def get_month_range_utc(tz: tzinfo, year: int | None = None, month: int | None = None) -> tuple[datetime, datetime]:
    today = datetime.now(tz).date()
    year = year or today.year
    month = month or today.year

    first_day = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return local_midnight_to_utc(first_day, tz), local_midnight_to_utc(next_month, tz)
