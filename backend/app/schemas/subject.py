from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class SubjectBase(BaseModel):
    name: str
    slug: str
    semester: int
    description: Optional[str] = None


class SubjectCreate(SubjectBase):
    pass


class SubjectResponse(SubjectBase):
    id: int
    created_at: datetime
    document_count: int = 0

    model_config = {"from_attributes": True}


class SubjectListResponse(BaseModel):
    subjects: list[SubjectResponse]

