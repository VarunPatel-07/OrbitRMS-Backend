import asyncio
from datetime import datetime, timedelta
import logging

from sqlalchemy.orm import joinedload

from database.Database import SessionLocal
from models.sql import Models
from utils.helper.orgTimezone import get_org_timezone, to_local

MAX_SESSION_HOURS = 10


def is_session_forgotten(session, tz) -> bool:
    now = datetime.utcnow()

    is_previous_day = to_local(utc_datetime=session.punch_in_time, tz=tz).date() < to_local(utc_datetime=now, tz=tz)

    is_too_long = now - session.punch_in_time > timedelta(hours=MAX_SESSION_HOURS)

    return is_previous_day and is_too_long


def close_forgotten_session(session) -> None:
    """The real punch-out time is unknown, so no hours are guessed. The caller commits."""
    for attendance_break in session.attendance_breaks:
        if attendance_break.status == "active":
            attendance_break.status = "system_ended"
            attendance_break.break_end_time = attendance_break.break_start_time
            attendance_break.total_break_minutes = 0

    session.status = "system_ended"
    session.is_regularize_required = True


def close_all_forgotten_sessions() -> int:
    db = SessionLocal()

    closed = 0

    try:
        active_sessions = (
            db.query(Models.AttendancePunchInOutModule)
            .options(
                joinedload(Models.AttendancePunchInOutModule.user)
                .joinedload(Models.User.organization)
                .joinedload(Models.Organization.organization_settings)
            )
            .filter(Models.AttendancePunchInOutModule.status == "active")
            .all()
        )

        for session in active_sessions:
            if is_session_forgotten(session=session, tz=get_org_timezone(organization=session.user.organization)):
                close_forgotten_session(session=session)
                closed += 1

    except Exception:
        db.rollback()
        logging.exception("Error while closing the forgotten attendance sessions")
        raise
    finally:
        db.close()


async def close_forgotten_sessions_job(ctx) -> dict:
    closed = await asyncio.to_thread(close_all_forgotten_sessions)

    return {"success": True, "closed_sessions": closed}
