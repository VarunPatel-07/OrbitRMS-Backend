from datetime import datetime
from typing import List, Literal

from pydantic import BaseModel, Field

WeekDay = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class AddEditHolidayPydanticModel(BaseModel):
    holiday_name: str
    date: datetime
    year: int


class CreateLeaveTypePydanticModel(BaseModel):
    leave_name: str
    leave_code: str
    is_paid: bool
    max_number_of_leave: int
    refill_quarterly: bool
    refill_from: str
    description: str
    gender: List[str]
    employee_status: List[str]
    marital_status: List[str]
    status: bool


class LocationCoordinatesPydanticModel(BaseModel):
    latitude: float
    longitude: float
    accuracy: float


class AddEditLocationConfigPydanticModel(BaseModel):
    location_name: str
    location_coordinates: LocationCoordinatesPydanticModel
    allowed_radius_meters: int
    status: bool


class UpdateAttendanceSettingsPydanticModel(BaseModel):
    weekly_off_days: List[WeekDay]
    attendance_alert_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    attendance_alert_enabled: bool
