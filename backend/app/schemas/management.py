import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.reference.india_locations import INDIA_STATE_CITIES, is_valid_state_city

INDIAN_MOBILE_PATTERN = r"^(\+91[\-\s]?)?[6-9][0-9]{4}[\-\s]?[0-9]{5}$"


class StudentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    student_code: str = Field(min_length=2, max_length=32)
    admission_number: str = Field(min_length=2, max_length=32)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    class_name: str = Field(min_length=1, max_length=20)
    section: str = Field(min_length=1, max_length=10)
    photo_url: str | None = Field(default=None, min_length=1, max_length=500)
    date_of_birth: date | None = None
    gender: Literal["MALE", "FEMALE", "OTHER"] | None = None
    roll_number: str | None = Field(default=None, min_length=1, max_length=16)

    @model_validator(mode="after")
    def _validate_date_of_birth(self) -> "StudentCreateRequest":
        if self.date_of_birth is not None and self.date_of_birth >= date.today():
            raise ValueError("Date of birth must be in the past")
        return self


class StudentRecord(StudentCreateRequest):
    id: uuid.UUID
    school_id: uuid.UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class StudentListResponse(BaseModel):
    items: list[StudentRecord]
    total: int
    page: int = 1
    size: int = 50
    has_next: bool = False


class BusCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    bus_code: str = Field(min_length=2, max_length=16)
    registration_number: str = Field(min_length=2, max_length=20)
    seating_capacity: int = Field(ge=1, le=200)
    status: str = Field(default="IN_SERVICE", min_length=2, max_length=20)


class BusRecord(BusCreateRequest):
    id: uuid.UUID
    school_id: uuid.UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class BusListResponse(BaseModel):
    items: list[BusRecord]
    total: int
    page: int = 1
    size: int = 50
    has_next: bool = False


class ParentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=16, pattern=INDIAN_MOBILE_PATTERN)
    email: str | None = Field(default=None, min_length=3, max_length=254,
                              pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
    password: str | None = Field(default=None, min_length=12, max_length=72)
    address: str | None = Field(default=None, min_length=5, max_length=500)
    address_line: str | None = Field(default=None, min_length=5, max_length=300)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, min_length=2, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^[1-9][0-9]{5}$")
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _validate_state_city(self) -> "ParentCreateRequest":
        if self.state is not None and self.state not in INDIA_STATE_CITIES:
            raise ValueError(f"Unknown state '{self.state}'")
        if self.city is not None:
            if self.state is None:
                raise ValueError("Select a state before choosing a city")
            if not is_valid_state_city(self.state, self.city):
                raise ValueError(f"'{self.city}' is not a supported city in {self.state}")
        return self


class ParentRecord(BaseModel):
    # Response model: intentionally lenient so records saved before stricter input rules still serialize.
    id: uuid.UUID
    school_id: uuid.UUID
    user_id: uuid.UUID | None = None
    full_name: str
    phone: str | None = None
    email: str | None = None
    password: str | None = None
    address: str | None = None
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class ParentListResponse(BaseModel):
    items: list[ParentRecord]
    total: int
    page: int = 1
    size: int = 50
    has_next: bool = False


class StudentParentMappingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    student_id: uuid.UUID
    parent_id: uuid.UUID
    relationship_type: str = Field(default="GUARDIAN", min_length=2, max_length=30)
    is_primary: bool = False


class StudentParentMappingRecord(StudentParentMappingCreateRequest):
    id: uuid.UUID
    school_id: uuid.UUID
    student_name: str | None = None
    parent_name: str | None = None
    created_at: datetime
    updated_at: datetime


class StudentParentMappingListResponse(BaseModel):
    items: list[StudentParentMappingRecord]
    total: int
    page: int = 1
    size: int = 50
    has_next: bool = False


class DriverCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    employee_code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    licence_number: str = Field(min_length=2, max_length=32)
    licence_expiry_date: date
    availability_status: str = Field(default="AVAILABLE", min_length=2, max_length=20)


class DriverRecord(DriverCreateRequest):
    id: uuid.UUID
    school_id: uuid.UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class DriverListResponse(BaseModel):
    items: list[DriverRecord]
    total: int
    page: int = 1
    size: int = 50
    has_next: bool = False
