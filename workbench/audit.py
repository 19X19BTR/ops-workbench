#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计日志：谁、什么时候、看了哪张表、多少行。

为什么需要它（真实场景）：
数据台里有成本价、库存仓位这类敏感列。字段白名单管住了「不会误发」，
但管不住「有人故意把整个视图导出去」。真出问题时，业务方第一句是
「我没看过」，所以必须有一份服务端留痕：时间、账号、动作、视图、行数、来源 IP。

设计取舍：
- **JSONL 追加写**，一天一个文件，便于 grep / 直接进 ELK
- 写入失败**不能**影响主流程（审计是旁路）：失败只计数，不抛异常
- 不记录字段值，只记录元数据（避免把敏感数据复制进日志）
- 轮转按天 + 保留天数，由 cleanup() 调用（cron 里跑，不在请求路径上）
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path


class AuditLog:
    def __init__(self, directory: Path, retain_days: int = 90, enabled: bool = True) -> None:
        self.dir = Path(directory)
        self.retain_days = retain_days
        self.enabled = enabled
        self._lock = threading.Lock()
        self._dropped = 0
        if enabled:
            self.dir.mkdir(parents=True, exist_ok=True)

    # ---------- 写入 ----------
    def write(self, *, subject: str, role: str, action: str, view: str = "",
              rows: int | None = None, ip: str = "", status: int = 200,
              extra: dict | None = None) -> None:
        if not self.enabled:
            return
        record = {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "subject": subject or "anonymous",
            "role": role or "none",
            "action": action,
            "view": view,
            "ip": ip,
            "status": status,
        }
        if rows is not None:
            record["rows"] = rows
        if extra:
            record["extra"] = extra
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        path = self.dir / f"audit-{time.strftime('%Y%m%d')}.jsonl"
        try:
            with self._lock:
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
        except OSError:
            # 审计是旁路：磁盘满、权限不对，都不能让业务请求失败
            with self._lock:
                self._dropped += 1

    @property
    def dropped(self) -> int:
        return self._dropped

    # ---------- 维护 ----------
    def cleanup(self, now: datetime | None = None) -> list[str]:
        """删除超过保留期的审计文件，返回被删除的文件名。"""
        if not self.enabled or self.retain_days <= 0:
            return []
        cutoff = (now or datetime.now()).date() - timedelta(days=self.retain_days)
        removed = []
        for path in sorted(self.dir.glob("audit-*.jsonl")):
            stamp = path.stem.split("-", 1)[-1]
            try:
                day = datetime.strptime(stamp, "%Y%m%d").date()
            except ValueError:
                continue
            if day < cutoff:
                try:
                    path.unlink()
                    removed.append(path.name)
                except OSError:
                    pass
        return removed


def read_recent(directory: Path, limit: int = 50, view: str = "") -> list[dict]:
    """读最近 N 条审计记录（倒序），供 /api/audit 给管理员看。"""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    files = sorted(directory.glob("audit-*.jsonl"), reverse=True)
    out: list[dict] = []
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if view and record.get("view") != view:
                continue
            out.append(record)
            if len(out) >= limit:
                return out
    return out
