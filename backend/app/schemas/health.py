from pydantic import BaseModel


class HealthStatus(BaseModel):
    status: str
    version: str
    environment: str
    database: str
    simulator_enabled: bool
