from __future__ import annotations

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import files as files_mod
from app import messages as messages_mod
from app.config import ROOT, settings

STATIC_DIR = ROOT / "static"

app = FastAPI(title="Transfer Hub", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def log_download_clients(request: Request, call_next):
    if request.url.path.startswith("/api/files/download"):
        ua = request.headers.get("user-agent", "-")
        print(f"DOWNLOAD {request.client.host if request.client else '?'} {request.url.path}?{request.url.query} UA={ua}")
    return await call_next(request)


class MessageIn(BaseModel):
    text: str = Field(default="")
    kind: str = Field(default="text")
    path: str | None = Field(default=None)
    paths: list[str] = Field(default_factory=list)
    role: str = Field(default="user")


class PathsIn(BaseModel):
    paths: list[str] = Field(default_factory=list)


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")


@app.get("/api/config")
async def get_public_config() -> dict:
    return {
        "message_history_limit": settings.message_history_limit,
        "max_upload_size_mb": settings.max_upload_size_mb,
    }


@app.get("/api/messages")
async def get_messages() -> dict:
    return {"messages": messages_mod.list_messages()}


@app.post("/api/messages")
async def post_message(body: MessageIn) -> dict:
    kind = (body.kind or "text").strip().lower()
    if kind not in ("text", "image", "file"):
        raise HTTPException(status_code=400, detail="不支持的消息类型")
    role = (body.role or "user").strip().lower()
    if role not in ("user", "agent"):
        raise HTTPException(status_code=400, detail="不支持的角色")
    path = body.path
    paths = [p for p in (body.paths or []) if isinstance(p, str) and p.strip()]
    if kind == "image":
        if not path:
            raise HTTPException(status_code=400, detail="图片消息缺少 path")
        target = files_mod.safe_join(path)
        if not target.is_file():
            raise HTTPException(status_code=400, detail="图片文件不存在")
    if kind == "file":
        if not path and not paths:
            raise HTTPException(status_code=400, detail="文件消息缺少 path/paths")
        if path and not paths:
            paths = [path]
            path = None
    entry, trimmed = messages_mod.add_message(
        body.text,
        kind=kind,
        path=path,
        paths=paths or None,
        role=role,
    )
    return {"ok": True, "message": entry, "trimmed": trimmed}


@app.delete("/api/messages")
async def clear_all_messages() -> dict:
    n = messages_mod.clear_messages()
    return {"ok": True, "cleared": n}


@app.delete("/api/messages/{msg_id}")
async def delete_one_message(msg_id: str) -> dict:
    removed = messages_mod.delete_message(msg_id)
    if removed is None:
        raise HTTPException(status_code=404, detail="消息不存在")
    deleted_file = None
    path = removed.get("path")
    if removed.get("kind") == "image" and isinstance(path, str):
        # 仅同步删除粘贴上传到 clipboard/ 的文件，避免误删其它路径
        norm = path.replace("\\", "/").lstrip("/")
        if norm.startswith("clipboard/"):
            deleted = files_mod.delete_paths([norm])
            deleted_file = deleted[0] if deleted else None
    return {"ok": True, "id": msg_id, "deleted_file": deleted_file}


@app.get("/api/files")
async def get_files() -> dict:
    return {"files": files_mod.list_files()}


@app.post("/api/files/upload")
async def upload_files(
    files: list[UploadFile] = File(...),
    relative_paths: list[str] = Form(default=[]),
) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="没有上传文件")
    saved = await files_mod.save_uploads(files, list(relative_paths or []))
    return {"ok": True, "saved": saved}


def _file_download_response(path: str) -> FileResponse:
    target = files_mod.safe_join(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    # octet-stream avoids OEM "open with app" intercept; name comes from our header /
    # frontend <a download>. Do not pass filename= to FileResponse (CJK → filename*-only).
    return FileResponse(
        path=str(target),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": files_mod.content_disposition(target.name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/api/files/download")
async def download_file(path: str) -> FileResponse:
    return _file_download_response(path)


@app.get("/api/files/download/{filename}")
async def download_file_with_name(filename: str, path: str) -> FileResponse:
    _ = filename
    return _file_download_response(path)


@app.post("/api/files/download-zip")
async def download_zip(body: PathsIn) -> Response:
    data = files_mod.build_zip(body.paths)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": files_mod.content_disposition("transfer-hub.zip"),
            "Cache-Control": "no-store",
        },
    )


@app.delete("/api/files")
async def delete_files(body: PathsIn) -> dict:
    deleted = files_mod.delete_paths(body.paths)
    return {"ok": True, "deleted": deleted}


@app.get("/api/files/preview")
async def preview_file(path: str):
    payload = files_mod.preview_payload(path)
    if payload["kind"] == "image":
        target = files_mod.safe_join(path)
        return FileResponse(path=str(target), media_type=payload["mime"])
    return payload


@app.get("/api/files/raw")
async def raw_file(path: str) -> FileResponse:
    """Serve file inline for image preview in <img>."""
    target = files_mod.safe_join(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path=str(target))
