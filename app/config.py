from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"


@dataclass
class Settings:
    host: str
    port: int
    upload_dir: Path
    messages_file: Path
    message_history_limit: int
    max_upload_size_mb: int


def _resolve(path_str: str) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = ROOT / p
    return p.resolve()


def load_settings() -> Settings:
    raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    upload_dir = _resolve(raw.get("upload_dir", "./data/uploads"))
    messages_file = _resolve(raw.get("messages_file", "./data/messages.json"))
    upload_dir.mkdir(parents=True, exist_ok=True)
    messages_file.parent.mkdir(parents=True, exist_ok=True)
    if not messages_file.exists():
        messages_file.write_text("[]", encoding="utf-8")
    return Settings(
        host=str(raw.get("host", "0.0.0.0")),
        port=int(raw.get("port", 8765)),
        upload_dir=upload_dir,
        messages_file=messages_file,
        message_history_limit=int(raw.get("message_history_limit", 1000)),
        max_upload_size_mb=int(raw.get("max_upload_size_mb", 2048)),
    )


settings = load_settings()
