"""Subjects API router."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.document import Document
from app.models.subject import Subject
from app.schemas.subject import SubjectCreate, SubjectListResponse, SubjectResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/", response_model=SubjectListResponse)
async def list_subjects(session: AsyncSession = Depends(get_session)):
    """List all subjects with document counts, ordered by semester."""
    result = await session.execute(
        select(
            Subject,
            func.count(Document.id).label("document_count"),
        )
        .outerjoin(Document, Document.subject_id == Subject.id)
        .group_by(Subject.id)
        .order_by(Subject.semester, Subject.name)
    )
    rows = result.all()

    subjects = []
    for subject, doc_count in rows:
        subjects.append(
            SubjectResponse(
                id=subject.id,
                name=subject.name,
                slug=subject.slug,
                semester=subject.semester,
                description=subject.description,
                created_at=subject.created_at,
                document_count=doc_count,
            )
        )

    return SubjectListResponse(subjects=subjects)


@router.get("/{slug}", response_model=SubjectResponse)
async def get_subject(slug: str, session: AsyncSession = Depends(get_session)):
    """Get a single subject by slug."""
    result = await session.execute(
        select(
            Subject,
            func.count(Document.id).label("document_count"),
        )
        .outerjoin(Document, Document.subject_id == Subject.id)
        .where(Subject.slug == slug)
        .group_by(Subject.id)
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Subject not found")

    subject, doc_count = row
    return SubjectResponse(
        id=subject.id,
        name=subject.name,
        slug=subject.slug,
        semester=subject.semester,
        description=subject.description,
        created_at=subject.created_at,
        document_count=doc_count,
    )


@router.post("/", response_model=SubjectResponse, status_code=201)
async def create_subject(
    data: SubjectCreate,
    session: AsyncSession = Depends(get_session),
):
    """Create a new subject."""
    # Check slug uniqueness
    existing = await session.execute(
        select(Subject).where(Subject.slug == data.slug)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Subject with this slug already exists")

    subject = Subject(**data.model_dump())
    session.add(subject)
    await session.commit()
    await session.refresh(subject)

    return SubjectResponse(
        id=subject.id,
        name=subject.name,
        slug=subject.slug,
        semester=subject.semester,
        description=subject.description,
        created_at=subject.created_at,
        document_count=0,
    )

