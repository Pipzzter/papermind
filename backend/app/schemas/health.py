from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    # "ok" when a `SELECT 1` succeeds, "error" when the DB check fails.
    database: str = "ok"
