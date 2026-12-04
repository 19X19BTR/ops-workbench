#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""访问令牌：把「只读链接」变成可发、可撤、可限范围的东西。

为什么需要它（真实场景）：
数据台一开始只绑 127.0.0.1，本机看没问题。但业务方要的是「我在家也能看」，
于是有人把它放到了内网网段。这时候白名单只剩字段级保护，任何人拿到 URL 都能看。
需要的是一条**能发给具体的人、限制具体视图、到期自动失效**的链接。

设计取舍：
- **HMAC-SHA256 自签令牌**，不引 JWT 库（少一个依赖，也少一类漏洞）
- 令牌里带角色与视图范围，服务端只做验签 + 过期判断，无状态、不改数据库
- 三种角色：viewer（只看）/ analyst（看 + 导出）/ admin（额外能触发源文件定位、看审计）
- 签名比较用 hmac.compare_digest，防时序侧信道
- 密钥从环境变量来，**不落配置文件**；没有密钥时令牌功能整体关闭，退化为本机只读

格式：v1.<b64(payload)>.<b64(sig)>
payload = {"s": subject, "r": role, "v": ["live", ...] | "*", "e": exp_epoch}
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field

VERSION = "v1"
ROLES = ("viewer", "analyst", "admin")

# 角色 → 允许的动作
PERMISSIONS = {
    "viewer": {"read"},
    "analyst": {"read", "export"},
    "admin": {"read", "export", "reveal", "audit"},
}


class TokenError(ValueError):
    """令牌不合法（格式、签名、过期、权限不足）。"""


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str = "viewer"
    views: tuple[str, ...] = ("*",)
    expires_at: int = 0
    anonymous: bool = False
    extra: dict = field(default_factory=dict)

    def can(self, action: str) -> bool:
        return action in PERMISSIONS.get(self.role, set())

    def allows_view(self, key: str) -> bool:
        return "*" in self.views or key in self.views


ANONYMOUS = Principal(subject="anonymous", role="viewer", views=("*",),
                      anonymous=True, extra={"local": True})


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(secret: str, body: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()


def issue(secret: str, subject: str, role: str = "viewer", views: list[str] | None = None,
          ttl_seconds: int = 86400) -> str:
    """签发令牌。views 为空表示全部视图。"""
    if role not in ROLES:
        raise TokenError(f"未知角色 {role!r}，可选：{'、'.join(ROLES)}")
    payload = {
        "s": subject,
        "r": role,
        "v": list(views) if views else "*",
        "e": int(time.time()) + int(ttl_seconds),
    }
    body = _b64e(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    sig = _b64e(_sign(secret, f"{VERSION}.{body}"))
    return f"{VERSION}.{body}.{sig}"


def verify(secret: str, token: str, *, now: int | None = None) -> Principal:
    """验签 + 过期判断。任何异常都转成 TokenError，不泄露内部细节。"""
    if not secret:
        raise TokenError("服务端未配置令牌密钥")
    parts = (token or "").split(".")
    if len(parts) != 3 or parts[0] != VERSION:
        raise TokenError("令牌格式不正确")
    _, body, sig = parts
    expected = _sign(secret, f"{VERSION}.{body}")
    try:
        given = _b64d(sig)
    except (binascii.Error, ValueError) as exc:
        raise TokenError("令牌签名段无法解码") from exc
    if not hmac.compare_digest(expected, given):
        raise TokenError("令牌签名不匹配")
    try:
        payload = json.loads(_b64d(body))
    except (binascii.Error, ValueError) as exc:
        raise TokenError("令牌内容无法解码") from exc

    expires_at = int(payload.get("e", 0))
    if expires_at and expires_at < int(now if now is not None else time.time()):
        raise TokenError("令牌已过期")

    role = payload.get("r", "viewer")
    if role not in ROLES:
        raise TokenError("令牌里的角色不认识")
    views = payload.get("v", "*")
    if views == "*":
        views_tuple: tuple[str, ...] = ("*",)
    elif isinstance(views, list):
        views_tuple = tuple(str(v) for v in views)
    else:
        raise TokenError("令牌里的视图范围不合法")

    return Principal(subject=str(payload.get("s", "unknown")), role=role,
                     views=views_tuple, expires_at=expires_at)
