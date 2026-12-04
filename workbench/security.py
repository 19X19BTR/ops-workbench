#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安全响应头与限流。

为什么需要它（真实场景）：
数据台被放到内网后，浏览器里可能同时开着别的系统。没有响应头兜底时，
一个被注入的页面就能把它 iframe 进去做点击劫持，或者靠 Referer 把令牌带出去。
这里统一给所有响应补上最小必要的一层，并且对异常高频的 IP 限流——
限流的真正目的不是防攻击，是防止某个脚本把 Excel 读爆，把整台机器拖死。
"""
from __future__ import annotations

import threading
import time

# 只允许同源加载，禁掉内联脚本以外的一切（页面自身没有内联脚本时最安全）
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
       "form-action 'none'")

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class RateLimiter:
    """令牌桶：按 IP 计数，容量 capacity，每 refill_seconds 补满一次。"""

    def __init__(self, capacity: int = 120, window_seconds: float = 10.0) -> None:
        self.capacity = max(1, capacity)
        self.window = max(0.1, window_seconds) / self.capacity
        self._lock = threading.Lock()
        self._state: dict[str, tuple[float, float]] = {}   # ip -> (tokens, last_ts)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            tokens, last = self._state.get(key, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last) / self.window)
            if tokens < 1.0:
                self._state[key] = (tokens, now)
                return False
            self._state[key] = (tokens - 1.0, now)
            return True

    def snapshot(self) -> dict:
        with self._lock:
            return {k: round(v[0], 2) for k, v in self._state.items()}

    def reset(self) -> None:
        with self._lock:
            self._state.clear()
