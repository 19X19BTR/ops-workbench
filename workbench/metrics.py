#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行指标：计数器 + 直方图，输出 Prometheus 文本格式。

为什么需要它（真实场景）：
数据台部署在内网一台虚机上，IT 只有一个人。出问题时第一句话通常是
「现在还有没有人在用 / 是变慢了还是挂了」，而不是「帮我看一下日志」。
有了 /metrics，这些用一条 curl 就能回答，不需要登录服务器翻日志。

实现约束：
- 纯标准库，不引第三方
- 线程安全（ThreadingHTTPServer 是多线程的）
- 基数受控：路由标签只允许白名单取值，避免 URL 里的 id 把时间序列炸开
"""
from __future__ import annotations

import threading
from collections import defaultdict

# 直方图分桶（秒）：够覆盖 5ms ~ 10s 的请求
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

# 只允许出现在 route 标签里的取值，防止时间序列基数爆炸
ROUTES = ("index", "config", "view", "image", "reveal", "health", "ready",
          "metrics", "audit", "other")


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str], int] = defaultdict(int)
        self._latency_sum: dict[str, float] = defaultdict(float)
        self._latency_count: dict[str, int] = defaultdict(int)
        self._buckets: dict[tuple[str, float], int] = defaultdict(int)
        self._errors: dict[tuple[str, str], int] = defaultdict(int)
        self._audit_dropped = 0

    # ---------- 写入 ----------
    def observe(self, route: str, status: int, seconds: float) -> None:
        route = route if route in ROUTES else "other"
        status_class = f"{status // 100}xx"
        with self._lock:
            self._requests[(route, status_class)] += 1
            self._latency_sum[route] += seconds
            self._latency_count[route] += 1
            for edge in BUCKETS:
                if seconds <= edge:
                    self._buckets[(route, edge)] += 1
            self._buckets[(route, float("inf"))] += 1
            if status >= 500:
                self._errors[(route, type(self).__name__)] += 1

    def audit_dropped(self) -> None:
        with self._lock:
            self._audit_dropped += 1

    # ---------- 读取 ----------
    def snapshot(self) -> dict:
        with self._lock:
            return {
                "requests": dict(self._requests),
                "latency_sum": dict(self._latency_sum),
                "latency_count": dict(self._latency_count),
                "audit_dropped": self._audit_dropped,
            }

    def render(self) -> str:
        """Prometheus exposition format（text/plain; version=0.0.4）。"""
        lines = [
            "# HELP workbench_requests_total 按路由与状态码分类的请求数",
            "# TYPE workbench_requests_total counter",
        ]
        with self._lock:
            for (route, status_class), count in sorted(self._requests.items()):
                lines.append(f'workbench_requests_total{{route="{route}",status="{status_class}"}} {count}')

            lines += [
                "# HELP workbench_request_duration_seconds 请求耗时",
                "# TYPE workbench_request_duration_seconds histogram",
            ]
            for route in ROUTES:
                if route not in self._latency_count:
                    continue
                for edge in BUCKETS:
                    n = self._buckets.get((route, edge), 0)
                    lines.append(
                        f'workbench_request_duration_seconds_bucket{{route="{route}",le="{edge}"}} {n}')
                total = self._buckets.get((route, float("inf")), 0)
                lines.append(
                    f'workbench_request_duration_seconds_bucket{{route="{route}",le="+Inf"}} {total}')
                lines.append(
                    f'workbench_request_duration_seconds_sum{{route="{route}"}} '
                    f"{self._latency_sum[route]:.6f}")
                lines.append(
                    f'workbench_request_duration_seconds_count{{route="{route}"}} '
                    f"{self._latency_count[route]}")

            lines += [
                "# HELP workbench_audit_dropped_total 审计日志写失败被丢弃的条数",
                "# TYPE workbench_audit_dropped_total counter",
                f"workbench_audit_dropped_total {self._audit_dropped}",
            ]
        return "\n".join(lines) + "\n"


METRICS = Metrics()
