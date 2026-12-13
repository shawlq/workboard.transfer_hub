from __future__ import annotations

import socket
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Route:
    host: str
    port: int
    enabled: bool = True
    index: int = 1

    @property
    def label(self) -> str:
        return f"{self.index}路 {self.host}:{self.port}"

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


@dataclass
class ConnectResult:
    ok: bool
    route: Route | None = None
    error: str = ""
    attempts_log: list[str] | None = None


def routes_from_config(cfg: dict[str, Any]) -> list[Route]:
    out: list[Route] = []
    for i, item in enumerate(cfg.get("routes") or [], start=1):
        if not item.get("enabled", True):
            continue
        host = str(item.get("host") or "").strip()
        try:
            port = int(item.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        if host and port > 0:
            out.append(Route(host=host, port=port, enabled=True, index=i))
    return out


def tcp_probe(host: str, port: int, timeout: float) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "ok"
    except OSError as exc:
        return False, str(exc)


class ConnectionManager:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.active: Route | None = None

    def update_config(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg

    def connect(
        self,
        on_progress: Callable[[str], None] | None = None,
    ) -> ConnectResult:
        attempts = max(1, int(self.cfg.get("tcp_attempts") or 3))
        timeout = float(self.cfg.get("tcp_timeout_sec") or 1.5)
        routes = routes_from_config(self.cfg)
        log: list[str] = []

        if not routes:
            msg = "未配置可用连接（最多 2 路）"
            if on_progress:
                on_progress(msg)
            self.active = None
            return ConnectResult(ok=False, error=msg, attempts_log=log)

        for route in routes:
            failures = 0
            for n in range(1, attempts + 1):
                tip = f"探测 {route.label}（第 {n}/{attempts} 次）…"
                log.append(tip)
                if on_progress:
                    on_progress(tip)
                ok, err = tcp_probe(route.host, route.port, timeout)
                if ok:
                    self.active = route
                    done = f"已连接 {route.label}"
                    log.append(done)
                    if on_progress:
                        on_progress(done)
                    return ConnectResult(ok=True, route=route, attempts_log=log)
                failures += 1
                fail = f"{route.label} 第 {n} 次失败：{err}"
                log.append(fail)
                if on_progress:
                    on_progress(fail)
            if failures >= attempts and on_progress:
                on_progress(f"{route.label} 连续 {attempts} 次不可达，切换下一路…")

        self.active = None
        msg = "所有连接均不可达（已各探测 3 次）"
        if on_progress:
            on_progress(msg)
        return ConnectResult(ok=False, error=msg, attempts_log=log)
