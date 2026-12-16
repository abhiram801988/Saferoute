from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.core.deps import DbSession, require_roles
from app.core.responses import ERROR_RESPONSES, SuccessResponse, ok
from app.core.security import hash_password
from app.models import (
    Bus, BusStatus, Driver, GpsLocation, Parent, Role, RoleName, Student, StudentJourney,
    StudentParentMapping, User, UserRole,
)
from app.reference.india_locations import INDIA_CITY_COORDINATES
from app.schemas.management import (
    BusCreateRequest,
    BusListResponse,
    BusRecord,
    DriverCreateRequest,
    DriverListResponse,
    DriverRecord,
    ParentCreateRequest,
    ParentListResponse,
    ParentRecord,
    StudentCreateRequest,
    StudentListResponse,
    StudentParentMappingCreateRequest,
    StudentParentMappingListResponse,
    StudentParentMappingRecord,
    StudentRecord,
)

router = APIRouter(tags=["Management"])
AdminUser = Annotated[User, Depends(require_roles(RoleName.SCHOOL_ADMIN, RoleName.TRANSPORT_MANAGER))]


@router.get("/reference/india-locations", response_model=SuccessResponse[dict[str, dict[str, tuple[float, float]]]],
            responses=ERROR_RESPONSES,
            summary="Supported Indian states, their cities and approximate city-centre coordinates")
def india_locations(request: Request, user: AdminUser) -> dict:
    return ok(request, INDIA_CITY_COORDINATES)


@router.get("/operations", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
            summary="Live operations data for the school admin")
def operations(request: Request, db: DbSession, user: AdminUser) -> dict:
    buses = db.scalars(
        select(Bus).where(Bus.school_id == user.school_id, Bus.is_active.is_(True), Bus.deleted_at.is_(None))
        .order_by(Bus.bus_code.asc())
    ).all()
    students = db.scalars(
        select(Student).where(Student.school_id == user.school_id, Student.is_active.is_(True), Student.deleted_at.is_(None))
        .order_by(Student.first_name.asc(), Student.last_name.asc())
    ).all()
    journeys = db.scalars(
        select(StudentJourney).where(StudentJourney.school_id == user.school_id)
        .order_by(StudentJourney.updated_at.desc())
    ).all()

    journey_by_student = {journey.student_id: journey for journey in journeys}
    live_buses = []
    for bus in buses:
        location = db.scalars(
            select(GpsLocation).where(
                GpsLocation.bus_id == bus.id,
                GpsLocation.school_id == user.school_id,
            ).order_by(GpsLocation.gps_timestamp.desc())
        ).first()
        bus_journeys = [journey for journey in journeys if journey.bus_id == bus.id]
        live_buses.append({
            "id": str(bus.id),
            "bus_code": bus.bus_code,
            "registration_number": bus.registration_number,
            "status": bus.status,
            "students": sum(1 for journey in bus_journeys if journey.status in {"BOARDED", "IN_TRANSIT"}),
            "location": None if location is None else {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "speed_kmh": location.speed_kmh,
                "heading": location.heading,
                "gps_timestamp": location.gps_timestamp.isoformat(),
                "source": location.source,
            },
        })

    attendance = []
    for student in students:
        journey = journey_by_student.get(student.id)
        status = journey.status if journey else "WAITING_FOR_PICKUP"
        attendance.append({
            "student_id": str(student.id),
            "name": f"{student.first_name} {student.last_name}".strip(),
            "class_name": student.class_name,
            "section": student.section,
            "status": status,
            "boarded": status in {"BOARDED", "IN_TRANSIT", "ARRIVED", "EXITED", "COMPLETED"},
            "completed": status in {"ARRIVED", "EXITED", "COMPLETED", "JOURNEY_COMPLETED"},
        })

    onboard = sum(1 for item in attendance if item["boarded"] and not item["completed"])
    completed = sum(1 for item in attendance if item["completed"])
    waiting = sum(1 for item in attendance if not item["boarded"] and not item["completed"])

    return ok(request, {
        "live_buses": live_buses,
        "attendance": attendance,
        "summary": {
            "on_board": onboard,
            "waiting": waiting,
            "completed": completed,
            "active_buses": sum(1 for bus in live_buses if bus["location"] is not None),
            "alerts": 0,
        },
        "alerts": [
            {
                "id": "synthetic-system",
                "level": "INFO",
                "title": "Synthetic operations active",
                "message": "Simulator GPS and journey data are enabled for this demo.",
                "created_at": datetime.now(UTC).isoformat(),
            }
        ],
        "reports": {
            "today": {
                "students": len(attendance),
                "boarded": onboard + completed,
                "completed": completed,
                "waiting": waiting,
            }
        },
    })


def _to_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


def _serialize_student(student: Student) -> dict:
    return {
        "id": student.id,
        "school_id": student.school_id,
        "student_code": student.student_code,
        "admission_number": student.admission_number,
        "first_name": student.first_name,
        "last_name": student.last_name,
        "class_name": student.class_name,
        "section": student.section,
        "photo_url": student.photo_url,
        "date_of_birth": student.date_of_birth,
        "gender": student.gender,
        "roll_number": student.roll_number,
        "is_active": student.is_active,
        "created_at": student.created_at,
        "updated_at": student.updated_at,
    }


def _serialize_bus(bus: Bus) -> dict:
    return {
        "id": bus.id,
        "school_id": bus.school_id,
        "bus_code": bus.bus_code,
        "registration_number": bus.registration_number,
        "seating_capacity": bus.seating_capacity,
        "status": bus.status,
        "is_active": bus.is_active,
        "created_at": bus.created_at,
        "updated_at": bus.updated_at,
    }


def _serialize_parent(parent: Parent) -> dict:
    combined_address = parent.address
    if not combined_address:
        parts = [parent.address_line, parent.city, parent.state, parent.pincode]
        combined_address = ", ".join(part for part in parts if part)
    return {
        "id": parent.id,
        "school_id": parent.school_id,
        "user_id": parent.user_id,
        "full_name": parent.full_name,
        "phone": parent.phone,
        "email": parent.email,
        "address": combined_address,
        "address_line": parent.address_line,
        "city": parent.city,
        "state": parent.state,
        "pincode": parent.pincode,
        "latitude": parent.latitude,
        "longitude": parent.longitude,
        "is_active": parent.is_active,
        "created_at": parent.created_at,
        "updated_at": parent.updated_at,
    }


def _serialize_driver(driver: Driver) -> dict:
    return {
        "id": driver.id,
        "school_id": driver.school_id,
        "employee_code": driver.employee_code,
        "full_name": driver.full_name,
        "phone": driver.phone,
        "licence_number": driver.licence_number,
        "licence_expiry_date": driver.licence_expiry_date,
        "availability_status": driver.availability_status,
        "is_active": driver.is_active,
        "created_at": driver.created_at,
        "updated_at": driver.updated_at,
    }


def _serialize_student_parent_mapping(mapping: StudentParentMapping, student: Student | None = None, parent: Parent | None = None) -> dict:
    student_name = None
    if student is not None:
        student_name = f"{student.first_name} {student.last_name}".strip()

    parent_name = None
    if parent is not None:
        parent_name = parent.full_name

    return {
        "id": mapping.id,
        "school_id": mapping.school_id,
        "student_id": mapping.student_id,
        "parent_id": mapping.parent_id,
        "student_name": student_name,
        "parent_name": parent_name,
        "relationship_type": mapping.relationship_type,
        "is_primary": mapping.is_primary,
        "created_at": mapping.created_at,
        "updated_at": mapping.updated_at,
    }


@router.get("/students", response_model=SuccessResponse[StudentListResponse], responses=ERROR_RESPONSES,
            summary="List students for the current school")
def list_students(request: Request, db: DbSession, user: AdminUser) -> dict:
    rows = (
        db.query(Student)
        .filter(Student.school_id == user.school_id, Student.is_active.is_(True), Student.deleted_at.is_(None))
        .order_by(Student.created_at.desc())
        .all()
    )
    data = {"items": [_serialize_student(row) for row in rows], "total": len(rows), "page": 1, "size": len(rows), "has_next": False}
    return ok(request, data)


@router.post("/students", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[StudentRecord],
             responses=ERROR_RESPONSES, summary="Create a student record")
def create_student(request: Request, body: StudentCreateRequest, db: DbSession, user: AdminUser) -> dict:
    student = Student(
        school_id=user.school_id,
        student_code=body.student_code,
        admission_number=body.admission_number,
        first_name=body.first_name,
        last_name=body.last_name,
        class_name=body.class_name,
        section=body.section,
        photo_url=body.photo_url,
        date_of_birth=body.date_of_birth,
        gender=body.gender,
        roll_number=body.roll_number,
    )
    db.add(student)
    db.commit()
    db.refresh(student)
    return ok(request, _serialize_student(student), "Student created")


@router.get("/buses", response_model=SuccessResponse[BusListResponse], responses=ERROR_RESPONSES,
            summary="List buses for the current school")
def list_buses(request: Request, db: DbSession, user: AdminUser) -> dict:
    rows = (
        db.query(Bus)
        .filter(Bus.school_id == user.school_id, Bus.is_active.is_(True), Bus.deleted_at.is_(None))
        .order_by(Bus.created_at.desc())
        .all()
    )
    data = {"items": [_serialize_bus(row) for row in rows], "total": len(rows), "page": 1, "size": len(rows), "has_next": False}
    return ok(request, data)


@router.post("/buses", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[BusRecord],
             responses=ERROR_RESPONSES, summary="Create a bus record")
def create_bus(request: Request, body: BusCreateRequest, db: DbSession, user: AdminUser) -> dict:
    bus = Bus(
        school_id=user.school_id,
        bus_code=body.bus_code,
        registration_number=body.registration_number,
        seating_capacity=body.seating_capacity,
        status=(body.status if body.status in {status.value for status in BusStatus} else BusStatus.IN_SERVICE.value),
    )
    db.add(bus)
    db.commit()
    db.refresh(bus)
    return ok(request, _serialize_bus(bus), "Bus created")


@router.get("/parents", response_model=SuccessResponse[ParentListResponse], responses=ERROR_RESPONSES,
            summary="List parents for the current school")
def list_parents(request: Request, db: DbSession, user: AdminUser) -> dict:
    rows = (
        db.query(Parent)
        .filter(Parent.school_id == user.school_id, Parent.is_active.is_(True), Parent.deleted_at.is_(None))
        .order_by(Parent.created_at.desc())
        .all()
    )
    data = {"items": [_serialize_parent(row) for row in rows], "total": len(rows), "page": 1, "size": len(rows), "has_next": False}
    return ok(request, data)


@router.post("/parents", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[ParentRecord],
             responses=ERROR_RESPONSES, summary="Create a parent record")
def create_parent(request: Request, body: ParentCreateRequest, db: DbSession, user: AdminUser) -> dict:
    address_parts = [body.address_line, body.city, body.state, body.pincode]
    combined_address = body.address or ", ".join(part for part in address_parts if part)
    parent = Parent(
        school_id=user.school_id,
        full_name=body.full_name,
        phone=body.phone,
        email=body.email,
        address=combined_address,
        address_line=body.address_line,
        city=body.city,
        state=body.state,
        pincode=body.pincode,
        latitude=body.latitude,
        longitude=body.longitude,
    )
    db.add(parent)
    db.flush()
    _ensure_parent_user(db, parent, user.school_id, body.email, body.password)
    db.commit()
    return ok(request, _serialize_parent(parent), "Parent created")


@router.put("/students/{student_id}", response_model=SuccessResponse[StudentRecord], responses=ERROR_RESPONSES,
            summary="Update a student record")
def update_student(request: Request, student_id: UUID, body: StudentCreateRequest, db: DbSession, user: AdminUser) -> dict:
    student_uuid = _to_uuid(student_id)
    student = db.get(Student, student_uuid)
    if student is None:
        raise HTTPException(status_code=404, detail="student not found")
    if student.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="student does not belong to this school")

    student.student_code = body.student_code
    student.admission_number = body.admission_number
    student.first_name = body.first_name
    student.last_name = body.last_name
    student.class_name = body.class_name
    student.section = body.section
    student.photo_url = body.photo_url
    student.date_of_birth = body.date_of_birth
    student.gender = body.gender
    student.roll_number = body.roll_number
    db.commit()
    db.refresh(student)
    return ok(request, _serialize_student(student), "Student updated")


@router.delete("/students/{student_id}", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
               summary="Delete a student record")
def delete_student(request: Request, student_id: UUID, db: DbSession, user: AdminUser) -> dict:
    student_uuid = _to_uuid(student_id)
    student = db.get(Student, student_uuid)
    if student is None:
        raise HTTPException(status_code=404, detail="student not found")
    if student.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="student does not belong to this school")

    student.is_active = False
    student.deleted_at = datetime.now(UTC)
    db.commit()
    return ok(request, {"id": str(student_uuid)}, "Student deleted")


@router.put("/parents/{parent_id}", response_model=SuccessResponse[ParentRecord], responses=ERROR_RESPONSES,
           summary="Update a parent record")
def update_parent(request: Request, parent_id: UUID, body: ParentCreateRequest, db: DbSession, user: AdminUser) -> dict:
    parent_uuid = _to_uuid(parent_id)
    parent = db.get(Parent, parent_uuid)
    if parent is None:
        raise HTTPException(status_code=404, detail="parent not found")
    if parent.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="parent does not belong to this school")

    parent.full_name = body.full_name
    parent.phone = body.phone
    parent.email = body.email
    address_parts = [body.address_line, body.city, body.state, body.pincode]
    parent.address = body.address or ", ".join(part for part in address_parts if part)
    parent.address_line = body.address_line
    parent.city = body.city
    parent.state = body.state
    parent.pincode = body.pincode
    parent.latitude = body.latitude
    parent.longitude = body.longitude
    _ensure_parent_user(db, parent, user.school_id, body.email, body.password)
    db.commit()
    db.refresh(parent)
    return ok(request, _serialize_parent(parent), "Parent updated")


@router.delete("/parents/{parent_id}", response_model=SuccessResponse[dict], responses=ERROR_RESPONSES,
              summary="Delete a parent record")
def delete_parent(request: Request, parent_id: UUID, db: DbSession, user: AdminUser) -> dict:
    parent_uuid = _to_uuid(parent_id)
    parent = db.get(Parent, parent_uuid)
    if parent is None:
        raise HTTPException(status_code=404, detail="parent not found")
    if parent.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="parent does not belong to this school")

    parent.is_active = False
    parent.deleted_at = datetime.now(UTC)
    db.commit()
    return ok(request, {"id": str(parent_uuid)}, "Parent deleted")


@router.get("/student-parent-mappings", response_model=SuccessResponse[StudentParentMappingListResponse], responses=ERROR_RESPONSES,
            summary="List all student-to-parent links for the current school")
def list_student_parent_mappings(request: Request, db: DbSession, user: AdminUser) -> dict:
    rows = (
        db.query(StudentParentMapping)
        .filter(StudentParentMapping.school_id == user.school_id)
        .order_by(StudentParentMapping.created_at.desc())
        .all()
    )
    items = []
    for row in rows:
        student = db.get(Student, row.student_id)
        parent = db.get(Parent, row.parent_id)
        items.append(_serialize_student_parent_mapping(row, student=student, parent=parent))

    data = {"items": items, "total": len(items), "page": 1, "size": len(items), "has_next": False}
    return ok(request, data)


@router.post("/student-parent-mappings", status_code=status.HTTP_201_CREATED,
             response_model=SuccessResponse[StudentParentMappingRecord], responses=ERROR_RESPONSES,
             summary="Create a student-to-parent relationship")
def create_student_parent_mapping(request: Request, body: StudentParentMappingCreateRequest, db: DbSession, user: AdminUser) -> dict:
    student_id = _to_uuid(body.student_id)
    parent_id = _to_uuid(body.parent_id)
    student = db.get(Student, student_id)
    parent = db.get(Parent, parent_id)
    if student is None or parent is None:
        raise HTTPException(status_code=404, detail="student or parent not found")
    if student.school_id != user.school_id or parent.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="student or parent does not belong to this school")

    mapping = StudentParentMapping(
        school_id=user.school_id,
        student_id=student_id,
        parent_id=parent_id,
        relationship_type=body.relationship_type,
        is_primary=body.is_primary,
    )
    db.add(mapping)
    db.commit()
    db.refresh(mapping)
    return ok(request, _serialize_student_parent_mapping(mapping, student=student, parent=parent), "Student-parent mapping created")


@router.get("/students/{student_id}/parents", response_model=SuccessResponse[ParentListResponse], responses=ERROR_RESPONSES,
            summary="List parents for a student")
def list_parents_for_student(request: Request, db: DbSession, user: AdminUser, student_id: UUID) -> dict:
    student_uuid = _to_uuid(student_id)
    student = db.get(Student, student_uuid)
    if student is None:
        raise HTTPException(status_code=404, detail="student not found")
    if student.school_id != user.school_id:
        raise HTTPException(status_code=403, detail="student does not belong to this school")

    rows = (
        db.query(Parent)
        .join(StudentParentMapping, StudentParentMapping.parent_id == Parent.id)
        .filter(
            StudentParentMapping.student_id == student_uuid,
            StudentParentMapping.school_id == user.school_id,
            Parent.school_id == user.school_id,
            Parent.is_active.is_(True),
            Parent.deleted_at.is_(None),
        )
        .order_by(Parent.created_at.desc())
        .all()
    )
    data = {"items": [_serialize_parent(row) for row in rows], "total": len(rows), "page": 1, "size": len(rows), "has_next": False}
    return ok(request, data)


@router.get("/drivers", response_model=SuccessResponse[DriverListResponse], responses=ERROR_RESPONSES,
            summary="List drivers for the current school")
def list_drivers(request: Request, db: DbSession, user: AdminUser) -> dict:
    rows = (
        db.query(Driver)
        .filter(Driver.school_id == user.school_id, Driver.is_active.is_(True), Driver.deleted_at.is_(None))
        .order_by(Driver.created_at.desc())
        .all()
    )
    data = {"items": [_serialize_driver(row) for row in rows], "total": len(rows), "page": 1, "size": len(rows), "has_next": False}
    return ok(request, data)


@router.post("/drivers", status_code=status.HTTP_201_CREATED, response_model=SuccessResponse[DriverRecord],
             responses=ERROR_RESPONSES, summary="Create a driver record")
def create_driver(request: Request, body: DriverCreateRequest, db: DbSession, user: AdminUser) -> dict:
    driver = Driver(
        school_id=user.school_id,
        employee_code=body.employee_code,
        full_name=body.full_name,
        phone=body.phone,
        licence_number=body.licence_number,
        licence_expiry_date=body.licence_expiry_date,
        availability_status=(body.availability_status if body.availability_status in {item.value for item in Driver.__table__.columns if False} else body.availability_status),
    )
    db.add(driver)
    db.commit()
    db.refresh(driver)
    return ok(request, _serialize_driver(driver), "Driver created")


def _ensure_parent_user(db, parent: Parent, school_id, email: str | None, password: str | None) -> None:
    if not email:
        return
    if not password:
        return

    normalized_email = email.strip().lower()
    existing = db.scalars(
        select(User).where(User.email == normalized_email, User.deleted_at.is_(None))
    ).first()
    if existing is not None and existing.id != parent.user_id:
        raise HTTPException(status_code=409, detail="A user account already exists for this parent email")

    if existing is None:
        existing = User(
            school_id=school_id,
            email=normalized_email,
            full_name=parent.full_name,
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(existing)
        db.flush()
    else:
        existing.school_id = school_id
        existing.full_name = parent.full_name
        existing.password_hash = hash_password(password)
        existing.is_active = True

    role = db.scalars(select(Role).where(Role.name == RoleName.PARENT.value)).first()
    if role is None:
        role = Role(name=RoleName.PARENT.value, description="Parent")
        db.add(role)
        db.flush()
    if role not in existing.roles:
        db.add(UserRole(user_id=existing.id, role_id=role.id))

    parent.user_id = existing.id
