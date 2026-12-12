from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from typing import Any

from app.config import settings

_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _read() -> list[dict[str, Any]]:
    try:
        data = json.loads(settings.messages_file.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return []


def _write(messages: list[dict[str, Any]]) -> None:
    settings.messages_file.write_text(
        json.dumps(messages, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_messages() -> list[dict[str, Any]]:
    with _lock:
        return _read()


def add_message(
    text: str,
    *,
    kind: str = "text",
    path: str | None = None,
    paths: list[str] | None = None,
    role: str = "user",
) -> tuple[dict[str, Any], bool]:
    text = text if text is not None else ""
    kind = kind or "text"
    role = (role or "user").strip().lower()
    if role not in ("user", "agent"):
        role = "user"
    entry: dict[str, Any] = {
        "id": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f"),
        "text": text,
        "kind": kind,
        "role": role,
        "created_at": _now_iso(),
    }
    if path:
        entry["path"] = path
    if paths:
        cleaned = [p for p in paths if isinstance(p, str) and p.strip()]
        if cleaned:
            entry["paths"] = cleaned
    trimmed = False
    with _lock:
        messages = _read()
        messages.append(entry)
        limit = max(1, settings.message_history_limit)
        if len(messages) > limit:
            messages = messages[-limit:]
            trimmed = True
        _write(messages)
    return entry, trimmed


def delete_message(msg_id: str) -> dict[str, Any] | None:
    """Remove message by id; return the removed entry, or None if missing."""
    with _lock:
        messages = _read()
        removed: dict[str, Any] | None = None
        next_msgs: list[dict[str, Any]] = []
        for m in messages:
            if removed is None and str(m.get("id")) == str(msg_id):
                removed = m
                continue
            next_msgs.append(m)
        if removed is None:
            return None
        _write(next_msgs)
    return removed


def clear_messages() -> int:
    with _lock:
        n = len(_read())
        _write([])
    return n
