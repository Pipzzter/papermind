"""Folders API router — nested folder tree per subject (auth-protected).

Folders live inside a single subject and form a tree via ``parent_id``. Any user
with *access* to the subject (owner, member, or a global subject) may organize
its folders and materials — this is collaborative, not owner-only.

Rules enforced here:
- A folder's subject is fixed at creation.
- ``parent_id`` (when set) must belong to the SAME subject (else 400).
- Renaming/moving a folder may not create a cycle: a folder cannot become its
  own parent, nor be parented under one of its own descendants (else 400).
- Deleting a folder reparents its direct child documents and subfolders to the
  deleted folder's parent (preserving nested structure); only the folder row is
  removed.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.db.session import get_session
from app.models.document import Document
from app.models.folder import Folder
from app.schemas.folder import (
    FolderCreate,
    FolderListResponse,
    FolderResponse,
    FolderUpdate,
)
from app.services.access import require_subject_access

logger = logging.getLogger(__name__)
router = APIRouter()


async def _get_folder_or_404(session: AsyncSession, folder_id: int) -> Folder:
    result = await session.execute(select(Folder).where(Folder.id == folder_id))
    folder = result.scalar_one_or_none()
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    return folder


async def _validate_parent(
    session: AsyncSession, *, parent_id: int, subject_id: int
) -> Folder:
    """Load a prospective parent folder and require it be in the same subject."""
    result = await session.execute(select(Folder).where(Folder.id == parent_id))
    parent = result.scalar_one_or_none()
    if parent is None:
        raise HTTPException(status_code=400, detail="Parent folder not found")
    if parent.subject_id != subject_id:
        raise HTTPException(
            status_code=400,
            detail="Parent folder must belong to the same subject",
        )
    return parent


async def _collect_descendant_ids(
    session: AsyncSession, *, subject_id: int, folder_id: int
) -> set[int]:
    """Return the set of folder ids strictly below ``folder_id`` (its subtree).

    Loads every (id, parent_id) pair in the subject and walks the tree in
    memory, which keeps the cycle-check to a single query regardless of depth.
    """
    result = await session.execute(
        select(Folder.id, Folder.parent_id).where(
            Folder.subject_id == subject_id
        )
    )
    rows = result.all()

    # Build parent -> children adjacency within this subject, then BFS.
    children: dict[int, list[int]] = {}
    for fid, pid in rows:
        children.setdefault(pid, []).append(fid)

    descendants: set[int] = set()
    queue = list(children.get(folder_id, []))
    while queue:
        current = queue.pop()
        if current in descendants:
            continue
        descendants.add(current)
        queue.extend(children.get(current, []))
    return descendants


@router.get(
    "/subjects/{subject_id}/folders",
    response_model=FolderListResponse,
)
async def list_folders(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List all folders for an accessible subject (flat; frontend builds tree)."""
    await require_subject_access(session, subject_id=subject_id, user=user)

    result = await session.execute(
        select(Folder)
        .where(Folder.subject_id == subject_id)
        .order_by(Folder.name)
    )
    folders = result.scalars().all()
    return FolderListResponse(
        folders=[FolderResponse.model_validate(f) for f in folders]
    )


@router.post(
    "/subjects/{subject_id}/folders",
    response_model=FolderResponse,
    status_code=201,
)
async def create_folder(
    subject_id: int,
    data: FolderCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a folder in an accessible subject (validate same-subject parent)."""
    await require_subject_access(session, subject_id=subject_id, user=user)

    if data.parent_id is not None:
        await _validate_parent(
            session, parent_id=data.parent_id, subject_id=subject_id
        )

    folder = Folder(
        subject_id=subject_id,
        parent_id=data.parent_id,
        name=data.name,
        owner_id=user.id,
    )
    session.add(folder)
    await session.commit()
    await session.refresh(folder)

    return FolderResponse.model_validate(folder)


@router.patch("/folders/{folder_id}", response_model=FolderResponse)
async def update_folder(
    folder_id: int,
    data: FolderUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Rename and/or move a folder (same-subject parent; cycle-checked)."""
    folder = await _get_folder_or_404(session, folder_id)
    await require_subject_access(session, subject_id=folder.subject_id, user=user)

    fields = data.model_dump(exclude_unset=True)

    if "parent_id" in fields:
        new_parent_id = fields["parent_id"]
        if new_parent_id is not None:
            if new_parent_id == folder.id:
                raise HTTPException(
                    status_code=400,
                    detail="A folder cannot be its own parent",
                )
            await _validate_parent(
                session, parent_id=new_parent_id, subject_id=folder.subject_id
            )
            descendants = await _collect_descendant_ids(
                session, subject_id=folder.subject_id, folder_id=folder.id
            )
            if new_parent_id in descendants:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot move a folder under one of its own descendants",
                )
        folder.parent_id = new_parent_id

    if "name" in fields and fields["name"] is not None:
        folder.name = fields["name"]

    await session.commit()
    await session.refresh(folder)

    return FolderResponse.model_validate(folder)


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(
    folder_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a folder, reparenting its direct children to the folder's parent.

    Direct child documents have their ``folder_id`` set to the deleted folder's
    ``parent_id``; direct child subfolders have their ``parent_id`` set to the
    same. Nothing else is removed, so nested structure below them is preserved.
    """
    folder = await _get_folder_or_404(session, folder_id)
    await require_subject_access(session, subject_id=folder.subject_id, user=user)

    new_parent_id = folder.parent_id

    # Reparent direct child subfolders to the deleted folder's parent.
    child_folders_result = await session.execute(
        select(Folder).where(Folder.parent_id == folder.id)
    )
    for child in child_folders_result.scalars().all():
        child.parent_id = new_parent_id

    # Reparent direct child documents to the deleted folder's parent.
    child_docs_result = await session.execute(
        select(Document).where(Document.folder_id == folder.id)
    )
    for doc in child_docs_result.scalars().all():
        doc.folder_id = new_parent_id

    await session.delete(folder)
    await session.commit()
