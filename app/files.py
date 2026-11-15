from __future__ import annotations

import io
import mimetypes
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

from fastapi import HTTPException, UploadFile

from app.config import settings


def ascii_fallback_filename(filename: str) -> str:
    """ASCII-only name with original extension for DownloadManager / old clients."""
    name = (filename or "download").replace("\r", "").replace("\n", "").replace('"', "")
    path = Path(name)
    suffix = path.suffix if path.suffix.isascii() else ""
    stem_chars: list[str] = []
    for ch in path.stem:
        if ch.isascii() and (ch.isalnum() or ch in "-_."):
            stem_chars.append(ch)
        else:
            stem_chars.append("_")
    stem = "".join(stem_chars)
    while "__" in stem:
        stem = stem.replace("__", "_")
    stem = stem.strip("._") or "file"
    return f"{stem}{suffix}"


def content_disposition(filename: str, disposition: str = "attachment") -> str:
    """ASCII ``filename`` + RFC 5987 ``filename*`` (Unicode real name).

    Primary save path is frontend blob + ``<a download="中文名">`` / Web Share.
    This header is only for direct-navigation fallback.
    """
    name = (filename or "download").replace("\r", "").replace("\n", "").replace('"', "")
    ascii_name = ascii_fallback_filename(name)
    encoded = quote(name, safe="")
    return f'{disposition}; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded}'

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".csv",
    ".log",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".xml",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".py",
    ".sh",
    ".bash",
    ".zsh",
    ".env",
    ".gitignore",
    ".dockerfile",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"}
PREVIEW_TEXT_MAX_BYTES = 512 * 1024


def safe_join(rel: str) -> Path:
    """Resolve rel under upload_dir; raise 400 on path traversal."""
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if rel in ("", "."):
        return settings.upload_dir
    target = (settings.upload_dir / rel).resolve()
    try:
        target.relative_to(settings.upload_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="非法路径") from exc
    return target


def _fmt_mtime(path: Path) -> str:
    ts = path.stat().st_mtime
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def list_files() -> list[dict[str, Any]]:
    root = settings.upload_dir
    items: list[dict[str, Any]] = []
    if not root.exists():
        return items
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        st = path.stat()
        suffix = path.suffix.lower()
        kind = "image" if suffix in IMAGE_EXTENSIONS else ("text" if _is_text(path) else "binary")
        items.append(
            {
                "path": rel,
                "name": path.name,
                "size": st.st_size,
                "mtime": _fmt_mtime(path),
                "kind": kind,
            }
        )
    return items


def _is_text(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return True
    mime, _ = mimetypes.guess_type(path.name)
    return bool(mime and mime.startswith("text/"))


def _is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTENSIONS


async def save_uploads(files: list[UploadFile], relative_paths: list[str] | None = None) -> list[str]:
    saved: list[str] = []
    relative_paths = relative_paths or []
    for i, upload in enumerate(files):
        raw_name = relative_paths[i] if i < len(relative_paths) and relative_paths[i] else (upload.filename or "unnamed")
        raw_name = raw_name.replace("\\", "/").lstrip("/")
        if ".." in Path(raw_name).parts:
            raise HTTPException(status_code=400, detail=f"非法文件名: {raw_name}")
        dest = safe_join(raw_name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as out:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        await upload.close()
        saved.append(dest.relative_to(settings.upload_dir).as_posix())
    return saved


def delete_paths(paths: Iterable[str]) -> list[str]:
    deleted: list[str] = []
    for rel in paths:
        target = safe_join(rel)
        if not target.exists():
            continue
        if target == settings.upload_dir:
            raise HTTPException(status_code=400, detail="不能删除根目录")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        deleted.append(rel)
        # prune empty parents
        parent = target.parent
        while parent != settings.upload_dir and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    return deleted


def build_zip(paths: list[str]) -> bytes:
    if not paths:
        raise HTTPException(status_code=400, detail="未选择文件")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in paths:
            target = safe_join(rel)
            if not target.exists():
                continue
            if target.is_file():
                zf.write(target, arcname=target.relative_to(settings.upload_dir).as_posix())
            elif target.is_dir():
                for child in target.rglob("*"):
                    if child.is_file():
                        zf.write(child, arcname=child.relative_to(settings.upload_dir).as_posix())
    data = buf.getvalue()
    if not data:
        raise HTTPException(status_code=404, detail="没有可打包的文件")
    return data


def preview_payload(rel: str) -> dict[str, Any]:
    path = safe_join(rel)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    if _is_image(path):
        mime, _ = mimetypes.guess_type(path.name)
        return {"kind": "image", "path": rel, "mime": mime or "application/octet-stream"}
    if _is_text(path):
        size = path.stat().st_size
        if size > PREVIEW_TEXT_MAX_BYTES:
            raise HTTPException(status_code=400, detail="文本过大，无法预览")
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = path.read_text(encoding="utf-8", errors="replace")
        return {"kind": "text", "path": rel, "content": content}
    raise HTTPException(status_code=400, detail="不支持预览该文件类型")
