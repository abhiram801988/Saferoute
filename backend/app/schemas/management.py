import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class StudentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    student_code: str = Field(min_length=2, max_length=32)
    admission_number: str = Field(min_length=2, max_length=32)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    class_name: str = Field(min_length=1, max_length=20)
    section: str = Field(min_length=1, max_length=10)
    photo_url: str | None = Field(default=None, min_length=1, max_length=500)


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
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str | None = Field(default=None, min_length=12, max_length=72)
    address: str | None = Field(default=None, min_length=5, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class ParentRecord(ParentCreateRequest):
    id: uuid.UUID
    school_id: uuid.UUID
    user_id: uuid.UUID | None = None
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
