from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.policy import default

from requests import Session
from models.sql import Models
from utils.helper.helper import parse_to_utc_date
from utils.helper.orgTimezone import get_org_timezone, is_weekly_off, local_midnight_to_utc, to_local

PRESENT = "present"
HALF_DAY = "half_day"
HOLIDAY = "holiday"
WEEKLY_OFF = "weekly_off"
ON_LEAVE = "on_leave"
NOT_PUNCHED_IN = "not_punched_in"  # today only
ABSENT = "absent"  # past days only
UPCOMING = "upcoming"
NOT_JOINED = "not_joined"

FULL_DAY = {"first_half", "second_half"}


@dataclass
class DayStatus:
    date: date
    status: str
    worked_minutes: int = 0
    holiday_name: str | None = None
    leave_halves: set[str] = field(default_factory=list)
    sessions: list = field(default_factory=list)


def get_leave_halves(leave, day: date) -> set[str]:
    """Which halves of this day the leave covers."""
    start, end = parse_to_utc_date(leave.start_date), parse_to_utc_date(leave.end_date)

    if not start <= day <= end:
        return set()
    halves = set(FULL_DAY)

    if day == start and leave.start_half == "second_half":
        halves.discard("first_half")
    if day == end and leave.end_half == "first_half":
        halves.discard("second_half")
    return halves


def resolve_status(
    day: date,
    today: date,
    joining_date: date | None,
    sessions: list,
    is_holiday: bool,
    is_off: bool,
    leave_halves: set[str],
    half_day_minutes: int | None,
) -> str:
    """The only place where the status is decided. The order of the checks matters."""

    if sessions:
        if leave_halves:
            return HALF_DAY

        is_finished = all(session.status == "completed" for session in sessions)
        worked_minutes = sum(session.total_effective_minutes or 0 for session in sessions)

        if is_finished and half_day_minutes and worked_minutes <= half_day_minutes:
            return HALF_DAY
        else:
            return PRESENT

    if joining_date and day < joining_date:
        return NOT_JOINED
    if is_holiday:
        return HOLIDAY
    if is_off:
        return WEEKLY_OFF
    if leave_halves == FULL_DAY:
        return ON_LEAVE
    if day > today:
        return UPCOMING
    if day == today:
        return ON_LEAVE if "first_half" in leave_halves else NOT_PUNCHED_IN
    return ABSENT


def get_day_statuses(
    db: Session, organization, users: list, start_day: date, end_day: date
) -> dict[str, dict[date, DayStatus]]:

    tz = get_org_timezone(organization)
    today = datetime.now(tz).date()

    user_ids = [user.id for user in users]

    range_start = local_midnight_to_utc(start_day, tz)
    range_end = local_midnight_to_utc(end_day + timedelta(days=1), tz)

    sessions_by_day = defaultdict(list)
    sessions = (
        db.query(Models.AttendancePunchInOutModule)
        .filter(
            Models.AttendancePunchInOutModule.user_id.in_(user_ids),
            Models.AttendancePunchInOutModule.punch_in_time >= range_start,
            Models.AttendancePunchInOutModule.punch_in_time < range_end,
        )
        .order_by(Models.AttendancePunchInOutModule.punch_in_time)
        .all()
    )

    for session in sessions:
        sessions_by_day[(session.user_id, to_local(session.punch_in_time, tz).date())].append(session)

    holidays = (
        db.query(Models.OrganizationHolidaysSchema)
        .join(Models.OrganizationHolidaysSchema.config_module)
        .filter(
            Models.ConfigModule.organization_id == organization.id,
            Models.OrganizationHolidaysSchema.date >= range_start,
            Models.OrganizationHolidaysSchema.date < range_end,
        )
        .all()
    )

    holiday_names = {to_local(holiday.date, tz).date(): holiday.holiday_name for holiday in holidays}

    leaves_by_user = defaultdict(list)
    leaves = (
        db.query(Models.AttendanceLeavesModule)
        .filter(
            Models.AttendanceLeavesModule.user_id.in_(user_ids),
            Models.AttendanceLeavesModule.status == "approved",
            Models.AttendanceLeavesModule.start_date <= end_day.isoformat(),
            Models.AttendanceLeavesModule.end_date >= start_day.isoformat(),
        )
        .all()
    )

    for leave in leaves:
        leaves_by_user[leave.user_id].append(leave)

    settings = organization.organization_settings
    half_day_hours = settings.half_day_effective_hours if settings else None
    half_day_minutes = half_day_hours * 60 if half_day_hours else None

    days = [start_day + timedelta(days=i) for i in range((end_day - start_day).days + 1)]
    result = {}

    for user in users:
        joined_at = user.employee_info.joining_date if user.employee_info else None
        joining_date = to_local(joined_at, tz).date() if joined_at else None
        result[user.id] = {}

        for day in days:
            day_sessions = sessions_by_day.get((user.id, day), [])
            leave_halves = set()
            for leave in leaves_by_user[user.id]:
                leave_halves |= get_leave_halves(leave, day)

            result[user.id][day] = DayStatus(
                date=day,
                status=resolve_status(
                    day=day,
                    today=today,
                    joining_date=joining_date,
                    sessions=day_sessions,
                    is_holiday=day in holiday_names,
                    is_off=is_weekly_off(organization, day),
                    leave_halves=leave_halves,
                    half_day_minutes=half_day_minutes,
                ),
                worked_minutes=sum(session.total_effective_minutes or 0 for session in day_sessions),
                holiday_name=holiday_names.get(day),
                leave_halves=leave_halves,
                sessions=day_sessions,
            )
    return result
