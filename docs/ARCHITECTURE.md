# SafeRoute Architecture

SafeRoute is one shared platform with several clients. The School Admin Dashboard, Parent Application and Driver
Application are separate front ends that all use the same authenticated backend API. No client reads the database
directly.

> SafeRoute is a software prototype, not a certified child safety system. Hardware behaviour is simulated until
> physical validation and pilot testing (separate milestones) are complete.

## System diagram

```mermaid
flowchart LR
    subgraph Clients
        ADMIN["School Admin Dashboard<br/>frontend/admin (this repo owner)"]
        PARENT["Parent Application<br/>frontend/parent (other developer)"]
        DRIVER["Driver Application<br/>frontend/driver (separate module)"]
    end

    subgraph Backend["Shared Backend (FastAPI modular monolith)"]
        API["REST API /api/v1"]
        WS["WebSocket gateway /ws/v1/events (planned)"]
        AUTH["Auth & RBAC<br/>JWT + refresh rotation"]
        MOD["Domain modules<br/>students · transport · routes · journeys · alerts"]
        EVT["Event processor<br/>boarding / exit conflict resolution (planned)"]
        AUD["Audit log"]
        SIM["Simulator (dev only, disabled in production)"]
    end

    DB[("PostgreSQL<br/>(PostGIS later)")]
    HW["Hardware integration (future)<br/>RFID readers · GPS · door sensors"]
    NOTIF["Notification providers (future)"]

    ADMIN -- HTTPS + Bearer JWT --> API
    PARENT -- HTTPS + Bearer JWT --> API
    DRIVER -- HTTPS + Bearer JWT --> API
    ADMIN -. WSS .-> WS
    PARENT -. WSS .-> WS
    DRIVER -. WSS .-> WS
    API --> AUTH --> MOD --> DB
    MOD --> AUD --> DB
    SIM -. synthetic GPS/RFID/door events .-> EVT
    HW -. device events .-> EVT
    EVT --> MOD
    MOD -. events .-> WS
    MOD -. alerts .-> NOTIF
```

Dashed arrows are planned and not built yet.

## Backend layers

| Layer | Folder | Responsibility |
|---|---|---|
| API routes | `backend/app/api/v1/` | HTTP routing, request/response models, auth dependencies |
| Schemas | `backend/app/schemas/` | Pydantic request/response contracts (strict, `extra="forbid"` on input) |
| Services | `backend/app/services/` | Business rules, transactions, audit writes |
| Repositories | `backend/app/repositories/` | All database queries; every tenant query filters by `school_id` |
| Models | `backend/app/models/` | SQLAlchemy 2 ORM tables |
| Core | `backend/app/core/` | Security, errors, response envelope, middleware, rate limiting |
| Events | `backend/app/events/` | Versioned event envelope shared by REST, WebSocket and devices |
| Simulator | `backend/app/simulator/` | Development-only synthetic devices (placeholder) |
| Integrations | `backend/app/integrations/` | Hardware and notification adapters (placeholder) |

## Key decisions

- **Modular monolith first.** One deployable backend with clear module boundaries. Split into services only when
  there is a measured need.
- **Contract first.** `contracts/openapi.yaml` and `contracts/event-schemas/` are generated from code and checked by
  contract tests, so the Parent and Driver developers can rely on them.
- **Tenant isolation everywhere.** Every school-owned table has `school_id`. The JWT carries `school_id`, and the
  backend checks it against the user's stored school on every request.
- **Assigned bus is not actual bus.** Student-to-bus assignment and the bus a student actually boarded are stored
  separately (journey tables, Week 1–2).
- **Detections are not facts.** An RFID read is a *possible* boarding/exit. It becomes *confirmed* only after
  correlation with reader/bus identity, antenna zone, door state, time and confidence. Ambiguous events go to
  manual verification instead of notifying parents.
- **GPS arrival never confirms handover.** Drop-off is confirmed only by an explicit exit/handover event.
- **No fake numbers.** Metrics without a data source are returned as `null` and shown as `—`.
