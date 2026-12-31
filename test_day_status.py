from datetime import date

from database.Database import SessionLocal
from models.sql import Models
from utils.helper.attendanceDayStatus import get_day_statuses

db = SessionLocal()
organization = db.query(Models.Organization).first()
users = db.query(Models.User).filter(Models.User.organization_id == organization.id).all()

for user_id, days in get_day_statuses(db, organization, users, date(2026, 6, 1), date(2026, 6, 30)).items():
    print("\n", user_id)
    for day, info in days.items():
        print(day, day.strftime("%a"), info.status, info.holiday_name or "")

db.close()
