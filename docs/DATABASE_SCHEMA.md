# Database Schema

PostgreSQL 16 (Docker). Schema changes go through Alembic migrations in `backend/migrations/versions/`.
All primary keys are UUIDs. All timestamps are stored with time zone (UTC).

## Entity relationship diagram (current — migration 0001)

```mermaid
erDiagram
    SCHOOLS ||--o{ USERS : employs
    SCHOOLS ||--o{ STUDENTS : enrols
    SCHOOLS ||--o{ PARENTS : has
    SCHOOLS ||--o{ BUSES : owns
    SCHOOLS ||--o{ DRIVERS : employs
    SCHOOLS ||--o{ AUDIT_LOGS : records
    USERS ||--o{ USER_ROLES : has
    ROLES ||--o{ USER_ROLES : grants
    USERS ||--o{ REFRESH_TOKENS : owns
    USERS |o--o| PARENTS : "login for"
    STUDENTS ||--o{ STUDENT_PARENT_MAPPINGS : "guarded by"
    PARENTS ||--o{ STUDENT_PARENT_MAPPINGS : guards

    SCHOOLS { uuid id PK
        string code UK
        string name
        string timezone
        bool is_synthetic
        bool is_active
        timestamptz deleted_at }
    USERS { uuid id PK
        uuid school_id FK
        string email UK
        string full_name
        string password_hash "bcrypt"
        timestamptz last_login_at
        bool is_active }
    ROLES { uuid id PK
        string name UK }
    USER_ROLES { uuid user_id PK
        uuid role_id PK }
    REFRESH_TOKENS { uuid id PK
        uuid user_id FK
        uuid family_id
        string token_hash UK "SHA-256, never raw"
        timestamptz expires_at
        timestamptz revoked_at
        uuid replaced_by_id FK }
    STUDENTS { uuid id PK
        uuid school_id FK
        string student_code "unique per school"
        string admission_number "unique per school"
        string first_name
        string last_name
        string class_name
        string section
        bool is_active }
    PARENTS { uuid id PK
        uuid school_id FK
        uuid user_id FK
        string full_name
        string phone
        string email }
    STUDENT_PARENT_MAPPINGS { uuid id PK
        uuid school_id FK
        uuid student_id FK
        uuid parent_id FK
        string relationship_type
        bool is_primary }
    BUSES { uuid id PK
        uuid school_id FK
        string bus_code "unique per school"
        string registration_number UK
        int seating_capacity
        string status }
    DRIVERS { uuid id PK
        uuid school_id FK
        string employee_code "unique per school"
        string full_name
        string licence_number
        date licence_expiry_date
        string availability_status }
    AUDIT_LOGS { uuid id PK
        uuid school_id FK
        uuid actor_user_id FK
        string action
        string outcome
        string request_id
        json details "no secrets"
        timestamptz created_at }
```

## Rules

- **Soft delete** (`is_active`, `deleted_at`) on schools, users, students, parents, buses and drivers so history
  is kept. Queries exclude soft-deleted rows.
- **Uniqueness per school** for student codes, admission numbers, bus codes and employee codes.
- **Refresh tokens** are stored only as SHA-256 digests. `family_id` links rotations so a reused token can revoke
  the whole login session.
- **Audit logs** are append-only and never contain passwords or tokens.

## Transport operations & sensor verification (migrations 0003–0005)

| Table | Purpose |
|---|---|
| `transport_routes` | Route number, bus, driver, attendant, scheduled times |
| `student_transport_assignments` | One per student: assigned route, stop, pickup/drop location and time |
| `student_attendance` | One per student per day; school attendance, never set by bus boarding |
| `student_trips` | Verified travel history, one per student/day/direction; assigned vs actual bus/route, boarding/drop verification |
| `bus_devices` | IoT unit ↔ bus mapping, SHA-256 API key hash, health (last seen / GPS / ignition), simulator flag |
| `sensor_events` | Raw RFID / IR / GPS / ignition / heartbeat events plus derived verification events. Immutable, never deleted, unique per (`source_key`, `event_uid`) |
| `bus_trip_sessions` | Bus trip lifecycle per day and direction: parked → preparation → boarding pending → departure verification → travelling → completed |
| `student_bus_presence` | Per student per bus session: entry/exit counts, pending / confirmed / cancelled boarding, drop verification, unexpected-bus flag |
| `transport_exceptions` | Review queue (deduplicated); manual resolution requires a reason and is audit logged |
| `transport_rules` | Per-school verification thresholds and school/parking geofence |

Raw sensor events (`sensor_events`) are kept separate from confirmed travel history (`student_trips`). A trip row is
only written once a boarding is verified against the bus departure, so parked-bus activity never creates one.

## Planned tables

`route_stops`, `bus_driver_assignments`, `alerts`, `notifications`, `guardian_consents`.
