from __future__ import annotations

import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


class ApiError(Exception):
    pass


class ApiClient:
    def __init__(self, base_url: str = "", timeout: float = 60.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def set_base_url(self, base_url: str) -> None:
        self.base_url = (base_url or "").rstrip("/")

    def _url(self, path: str) -> str:
        if not self.base_url:
            raise ApiError("尚未连接到服务器")
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path

    def _raise_for_response(self, res: requests.Response) -> Any:
        ct = res.headers.get("content-type", "")
        if res.ok:
            if "application/json" in ct:
                return res.json()
            return res
        detail = res.reason
        if "application/json" in ct:
            try:
                body = res.json()
                if isinstance(body, dict) and body.get("detail") is not None:
                    detail = body["detail"]
                    if not isinstance(detail, str):
                        detail = str(detail)
            except Exception:
                pass
        raise ApiError(detail or f"HTTP {res.status_code}")

    def get_messages(self) -> list[dict[str, Any]]:
        res = self.session.get(self._url("/api/messages"), timeout=self.timeout)
        data = self._raise_for_response(res)
        return list(data.get("messages") or [])

    def post_message(
        self,
        *,
        text: str = "",
        kind: str = "text",
        role: str = "user",
        path: str | None = None,
        paths: list[str] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "text": text or "",
            "kind": kind or "text",
            "role": role or "user",
        }
        if path:
            body["path"] = path
        if paths:
            body["paths"] = paths
        res = self.session.post(
            self._url("/api/messages"),
            json=body,
            timeout=self.timeout,
        )
        return self._raise_for_response(res)

    def delete_message(self, msg_id: str) -> dict[str, Any]:
        res = self.session.delete(
            self._url(f"/api/messages/{msg_id}"),
            timeout=self.timeout,
        )
        return self._raise_for_response(res)

    def upload_files(
        self,
        file_paths: list[Path],
        relative_paths: list[str] | None = None,
    ) -> list[str]:
        if not file_paths:
            return []
        files = []
        opened = []
        try:
            for i, p in enumerate(file_paths):
                path = Path(p)
                rel = None
                if relative_paths and i < len(relative_paths):
                    rel = relative_paths[i]
                else:
                    rel = path.name
                rel = str(rel).replace("\\", "/")
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                fh = path.open("rb")
                opened.append(fh)
                files.append(("files", (path.name, fh, mime)))
            # requests: multiple fields with same name
            data = [("relative_paths", r.replace("\\", "/")) for r in (relative_paths or [p.name for p in file_paths])]
            res = self.session.post(
                self._url("/api/files/upload"),
                files=files,
                data=data,
                timeout=max(self.timeout, 300.0),
            )
            payload = self._raise_for_response(res)
            return list(payload.get("saved") or [])
        finally:
            for fh in opened:
                try:
                    fh.close()
                except Exception:
                    pass

    def upload_bytes(
        self,
        *,
        content: bytes,
        filename: str,
        relative_path: str,
        mime: str | None = None,
    ) -> list[str]:
        mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        files = [("files", (filename, content, mime))]
        data = [("relative_paths", relative_path.replace("\\", "/"))]
        res = self.session.post(
            self._url("/api/files/upload"),
            files=files,
            data=data,
            timeout=max(self.timeout, 300.0),
        )
        payload = self._raise_for_response(res)
        return list(payload.get("saved") or [])

    def raw_url(self, path: str) -> str:
        from urllib.parse import quote

        return self._url(f"/api/files/raw?path={quote(path, safe='')}")

    def download_url(self, path: str) -> str:
        from urllib.parse import quote

        name = Path(path).name
        return self._url(f"/api/files/download/{quote(name)}?path={quote(path, safe='')}")

    def send_text_and_images(
        self,
        text: str,
        image_items: list[tuple[bytes, str, str]],
    ) -> None:
        """image_items: list of (content, filename, mime)."""
        text = text or ""
        saved_paths: list[str] = []
        now = datetime.now().strftime("%Y%m%d_%H%M%S")
        for i, (content, filename, mime) in enumerate(image_items):
            ext = Path(filename).suffix.lstrip(".") or "png"
            rel = f"clipboard/{now}_{i}.{ext}"
            saved = self.upload_bytes(
                content=content,
                filename=filename or f"paste.{ext}",
                relative_path=rel,
                mime=mime,
            )
            saved_paths.extend(saved)

        for path in saved_paths:
            caption = text.strip() if text.strip() and len(saved_paths) == 1 else ""
            self.post_message(text=caption, kind="image", path=path, role="user")

        if text.strip() and (not saved_paths or len(saved_paths) > 1):
            self.post_message(text=text, kind="text", role="user")

        if not text.strip() and not saved_paths:
            raise ApiError("没有可发送的内容")

    def send_file_upload(self, file_paths: list[Path], relative_paths: list[str] | None = None) -> None:
        saved = self.upload_files(file_paths, relative_paths)
        if not saved:
            return
        label = _folder_label(saved)
        self.post_message(kind="file", role="user", text=label, paths=saved)


def _folder_label(paths: list[str]) -> str:
    if not paths:
        return "已上传文件"
    first = paths[0].replace("\\", "/")
    parts = first.split("/")
    if len(parts) > 1:
        return f"已上传文件夹 {parts[0]}（{len(paths)} 个文件）"
    if len(paths) == 1:
        return paths[0]
    return f"已上传 {len(paths)} 个文件"
