#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""健康检查：/healthz 与 /readyz 分开。

为什么需要它（真实场景）：
nginx 和 systemd 都要判断「这个进程能不能接流量」，但两者的语义不同：
- **healthz（存活）**：进程还在响应 HTTP 就返回 200。用它做 systemd 重启判据，
  数据源挂了不该导致进程被反复重启。
- **readyz（就绪）**：配置已加载、数据源文件可读、缓存目录可写，才返回 200。
用它做 nginx upstream 的判据，数据没就绪时把流量挡在外面，而不是给用户一个 500。

两个端点都**不需要令牌**（探针没有凭据），所以只暴露布尔与错误类别，不暴露路径。
"""
from __future__ import annotations

import os
import time
from pathlib import Path


def healthz(started_at: float) -> dict:
    return {
        "status": "ok",
        "uptimeSeconds": round(time.time() - started_at, 1),
    }


def readyz(*, config: dict, probe_file: Path | None, cache_dir: Path | None) -> tuple[bool, dict]:
    """逐项检查，任一失败即 not ready。只报类别，不报具体路径。"""
    checks = {
        "config": False,
        "datasource": False,
        "cacheWritable": False,
    }
    detail = {}

    views = (config or {}).get("views") or {}
    if views and all(v.get("whitelist") for v in views.values()):
        checks["config"] = True

    if probe_file is not None:
        try:
            checks["datasource"] = probe_file.is_file() and probe_file.stat().st_size > 0
        except OSError:
            checks["datasource"] = False
            detail["datasource"] = "stat-failed"

    if cache_dir is not None:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            probe = cache_dir / ".ready-probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            checks["cacheWritable"] = True
        except OSError:
            checks["cacheWritable"] = False
            detail["cacheWritable"] = "not-writable"

    ok = all(checks.values())
    body = {"status": "ready" if ok else "not-ready", "checks": checks}
    if detail:
        body["detail"] = detail
    return ok, body
