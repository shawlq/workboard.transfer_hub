from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "client_config.json"
USER_CONFIG_DIR = Path.home() / ".config" / "transfer-hub-chat"
USER_CONFIG_PATH = USER_CONFIG_DIR / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "routes": [
        {"host": "192.168.1.5", "port": 12002, "enabled": True},
        {"host": "100.97.133.46", "port": 12002, "enabled": True},
    ],
    "tcp_attempts": 3,
    "tcp_timeout_sec": 1.5,
    "poll_interval_ms": 4000,
    "quick_hotkey": "Ctrl+Shift+Z",
}


def _normalize(data: dict[str, Any] | None) -> dict[str, Any]:
    cfg = deepcopy(DEFAULT_CONFIG)
    if not data:
        return cfg
    routes = data.get("routes")
    if isinstance(routes, list):
        normalized = []
        for item in routes[:2]:
            if not isinstance(item, dict):
                continue
            host = str(item.get("host") or "").strip()
            try:
                port = int(item.get("port") or 0)
            except (TypeError, ValueError):
                port = 0
            enabled = bool(item.get("enabled", True))
            if host and port > 0:
                normalized.append({"host": host, "port": port, "enabled": enabled})
        if normalized:
            cfg["routes"] = normalized
    for key in ("tcp_attempts", "poll_interval_ms"):
        if key in data:
            try:
                cfg[key] = max(1, int(data[key]))
            except (TypeError, ValueError):
                pass
    if "tcp_timeout_sec" in data:
        try:
            cfg["tcp_timeout_sec"] = max(0.2, float(data["tcp_timeout_sec"]))
        except (TypeError, ValueError):
            pass
    if "quick_hotkey" in data and data["quick_hotkey"]:
        from transfer_chat.hotkey import normalize_hotkey

        cfg["quick_hotkey"] = normalize_hotkey(str(data["quick_hotkey"]))
    return cfg


def load_config() -> dict[str, Any]:
    if USER_CONFIG_PATH.is_file():
        try:
            return _normalize(json.loads(USER_CONFIG_PATH.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    if DEFAULT_CONFIG_PATH.is_file():
        try:
            return _normalize(json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    return deepcopy(DEFAULT_CONFIG)


def save_config(cfg: dict[str, Any]) -> dict[str, Any]:
    normalized = _normalize(cfg)
    USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    USER_CONFIG_PATH.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return normalized


def ensure_default_bundled() -> None:
    """Keep packaged default JSON present for first run / docs."""
    if not DEFAULT_CONFIG_PATH.is_file():
        DEFAULT_CONFIG_PATH.write_text(
            json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def icon_path() -> Path:
    bundled = PACKAGE_ROOT / "assets" / "icon.png"
    if bundled.is_file():
        return bundled
    fallback = PACKAGE_ROOT.parent / "static" / "icon-192.png"
    if fallback.is_file():
        assets = PACKAGE_ROOT / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        target = assets / "icon.png"
        if not target.is_file():
            shutil.copy2(fallback, target)
        return target
    return bundled
