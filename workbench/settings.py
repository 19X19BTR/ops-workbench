#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行时设置：配置文件 + 环境变量覆盖，并在启动时做一次强校验。

为什么需要它（真实场景）：
同一份代码要在三种地方跑——开发本机、测试机、客户内网。
差异只有端口、数据文件路径、令牌密钥、审计目录这几项。
把差异全塞进 config.json，密钥就会跟着配置一起进 Git；
全塞进环境变量，又没人记得住。
折中：**非敏感项留在配置文件，敏感项只认环境变量**，启动时打印一份脱敏摘要。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ENV_PREFIX = "WORKBENCH_"

# 只认这些环境变量，白名单式覆盖，避免任意 env 影响行为
ENV_MAP = {
    "PORT": ("port", int),
    "HOST": ("host", str),
    "SECRET": ("secret", str),
    "AUDIT_DIR": ("audit_dir", str),
    "AUDIT_RETAIN_DAYS": ("audit_retain_days", int),
    "RATE_LIMIT": ("rate_limit", int),
    "TRUST_PROXY": ("trust_proxy", bool),
}


class SettingsError(ValueError):
    """启动期配置不合法——这类错误必须让进程直接退出，而不是带病运行。"""


@dataclass
class Settings:
    port: int = 8765
    host: str = "127.0.0.1"
    secret: str = ""
    audit_dir: str = "logs"
    audit_retain_days: int = 90
    rate_limit: int = 120
    trust_proxy: bool = False
    raw: dict = field(default_factory=dict)

    @property
    def tokens_enabled(self) -> bool:
        return bool(self.secret)


def _coerce(name: str, caster):
    raw = os.environ.get(ENV_PREFIX + name)
    if raw is None or raw == "":
        return None
    if caster is int:
        try:
            return int(raw)
        except ValueError as exc:
            raise SettingsError(f"环境变量 {ENV_PREFIX}{name} 必须是整数，实际是 {raw!r}") from exc
    if caster is bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return raw


def load(config: dict | None = None) -> Settings:
    """从配置字典 + 环境变量组装 Settings，并做边界检查。"""
    config = config or {}
    values = {
        "port": config.get("port", 8765),
        "host": config.get("host", "127.0.0.1"),
        "secret": "",
        "audit_dir": config.get("auditDir", "logs"),
        "audit_retain_days": int(config.get("auditRetainDays", 90)),
        "rate_limit": int(config.get("rateLimit", 120)),
        "trust_proxy": bool(config.get("trustProxy", False)),
    }
    for env_name, (field_name, caster) in ENV_MAP.items():
        value = _coerce(env_name, caster)
        if value is not None:
            values[field_name] = value

    if not (0 < int(values["port"]) < 65536):
        raise SettingsError(f"端口不合法：{values['port']}")
    if int(values["rate_limit"]) <= 0:
        raise SettingsError("rateLimit 必须是正整数")
    if int(values["audit_retain_days"]) < 0:
        raise SettingsError("auditRetainDays 不能为负")

    return Settings(**values, raw=config)


def summary(settings: Settings) -> str:
    """脱敏摘要：能贴进工单、能发到群里，不含密钥。"""
    masked = "已配置（长度 %d）" % len(settings.secret) if settings.secret else "未配置（本机只读模式）"
    return (
        f"监听 {settings.host}:{settings.port} · "
        f"令牌 {masked} · "
        f"审计目录 {settings.audit_dir}（保留 {settings.audit_retain_days} 天）· "
        f"限流 {settings.rate_limit} 次/10 秒"
    )


def ensure_dirs(settings: Settings, base: Path) -> dict[str, Path]:
    """创建运行期目录，返回绝对路径。"""
    audit_dir = Path(settings.audit_dir)
    if not audit_dir.is_absolute():
        audit_dir = base / audit_dir
    audit_dir.mkdir(parents=True, exist_ok=True)
    return {"audit": audit_dir}
