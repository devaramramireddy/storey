"""File uploads (ING-1, ING-7, ING-8). The API stores bytes; the worker parses them."""

import hashlib
import unicodedata
import uuid
from datetime import datetime
from pathlib import PurePath
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from starlette.datastructures import UploadFile

from storey_api import audit
from storey_api.db import SessionDep
from storey_api.deps import Queue, current_user, get_queue, get_storage, require_role
from storey_api.models import Membership, Role, Upload, UploadStatus, User, Workspace
from storey_api.storage import LocalStorage

router = APIRouter()

CHUNK = 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024
EDITORS = (Role.OWNER, Role.EDITOR)
ALLOWED_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".parquet", ".xls", ".xlsm", ".xlsb"}


class UploadOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int
    status: str
    error: str | None
    proposal: dict[str, Any] | None
    dataset_id: uuid.UUID | None
    created_at: datetime


def to_out(upload: Upload) -> UploadOut:
    return UploadOut(
        id=upload.id,
        filename=upload.filename,
        size_bytes=upload.size_bytes,
        status=upload.status,
        error=upload.error,
        proposal=upload.proposal,
        dataset_id=upload.dataset_id,
        created_at=upload.created_at,
    )


def display_filename(raw: str | None) -> str:
    """User's file name as display text only: control characters removed, max 255."""
    text = "".join(ch for ch in (raw or "") if unicodedata.category(ch) not in ("Cc", "Cs"))
    return text.strip()[:255] or "upload"


def safe_extension(filename: str) -> str:
    ext = PurePath(filename).suffix.lower()
    return ext if ext in ALLOWED_EXTENSIONS else ".bin"


def too_large(limit_mb: int) -> HTTPException:
    return HTTPException(413, f"File is larger than the {limit_mb} MB limit for this workspace")


@router.post("/workspaces/{workspace_id}/uploads", status_code=202)
async def create_upload(
    request: Request,
    membership: Annotated[Membership, Depends(require_role(*EDITORS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
    storage: Annotated[LocalStorage, Depends(get_storage)],
    queue: Annotated[Queue, Depends(get_queue)],
) -> UploadOut:
    workspace = await session.get_one(Workspace, membership.workspace_id)
    limit = workspace.max_upload_mb * 1024 * 1024
    if "content-length" not in request.headers:
        # Without it Starlette would buffer the whole body before our limit applies.
        raise HTTPException(411, "Upload size missing (Content-Length required)")
    declared = int(request.headers["content-length"])
    if declared > limit + MULTIPART_OVERHEAD:
        raise too_large(workspace.max_upload_mb)  # reject before reading the body

    # Parsed here, after the role check, so non-members can't make us receive files.
    form = await request.form(max_files=1, max_fields=5)
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(422, "Choose a file to upload")

    filename = display_filename(file.filename)
    ext = safe_extension(filename)
    upload_id = uuid.uuid4()
    path = storage.upload_path(workspace.id, upload_id, ext)
    digest, size = hashlib.sha256(), 0
    try:
        with storage.open_write(path) as out:
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise too_large(workspace.max_upload_mb)
                digest.update(chunk)
                out.write(chunk)
    finally:
        await form.close()

    upload = Upload(
        id=upload_id,
        workspace_id=workspace.id,
        created_by=user.id,
        filename=filename,
        extension=ext,
        size_bytes=size,
        sha256=digest.hexdigest(),
        status=UploadStatus.PENDING,
    )
    session.add(upload)
    await session.flush()
    await audit.record(
        session,
        "upload.create",
        actor=user,
        workspace_id=workspace.id,
        target_type="upload",
        target_id=str(upload.id),
        metadata={"filename": filename, "size_bytes": size},
    )
    await session.refresh(upload)
    created = to_out(upload)
    await session.commit()  # the worker must be able to see the row
    await queue.enqueue_job("ingest_upload", str(upload.id))
    return created


async def get_upload_for(
    session: SessionDep,
    workspace_id: uuid.UUID,
    upload_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Upload:
    query = select(Upload).where(Upload.id == upload_id, Upload.workspace_id == workspace_id)
    if for_update:
        query = query.with_for_update()  # serialises concurrent confirmations
    upload = await session.scalar(query)
    if upload is None:
        raise HTTPException(404, "Upload not found")
    return upload


@router.get("/workspaces/{workspace_id}/uploads/{upload_id}")
async def get_upload(
    upload_id: uuid.UUID,
    membership: Annotated[Membership, Depends(require_role(*EDITORS))],
    session: SessionDep,
) -> UploadOut:
    return to_out(await get_upload_for(session, membership.workspace_id, upload_id))
