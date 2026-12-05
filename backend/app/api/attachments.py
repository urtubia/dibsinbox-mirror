import uuid
from urllib.parse import quote

from fastapi import APIRouter, Response, UploadFile

from app.api.deps import CtxDep
from app.api.schemas import ORM
from app.services import attachments

router = APIRouter(prefix="/w/{workspace_id}/attachments", tags=["attachments"])

# Shown inline in the browser; everything else is forced to download.
INLINE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


class AttachmentOut(ORM):
    id: uuid.UUID
    message_id: uuid.UUID | None
    filename: str
    content_type: str
    size: int
    content_id: str | None


@router.post("", response_model=AttachmentOut, status_code=201)
async def upload_attachment(ctx: CtxDep, file: UploadFile):
    data = await file.read()
    att = await attachments.upload(
        ctx,
        filename=file.filename or "attachment",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )
    await ctx.commit()
    return att


@router.get("/{attachment_id}")
async def download_attachment(ctx: CtxDep, attachment_id: uuid.UUID, download: bool = False):
    att, data = await attachments.read(ctx, attachment_id)
    inline = att.content_type in INLINE_TYPES and not download
    disposition = "inline" if inline else "attachment"
    return Response(
        content=data,
        media_type=att.content_type if inline else "application/octet-stream",
        headers={
            "Content-Disposition": (f"{disposition}; filename*=UTF-8''{quote(att.filename)}"),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, max-age=3600",
        },
    )
