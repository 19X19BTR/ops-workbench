#!/usr/bin/env python3
"""运营数据工作台 —— 本机只读服务（通用版）。

设计要点（每一项都对应一个真实踩过的坑）：
1. **字段白名单**：配置文件里逐视图列出允许外发的字段，其余列一律不读、不传
2. **只绑 127.0.0.1**：并校验 Host / Origin / Sec-Fetch-Site，挡掉 DNS rebinding 与跨站请求
3. **防脏读**：读前读后各取一次 stat，文件在读取期间被改过就报错，不返回半新半旧的快照
4. **图片内容寻址**：按图片 URL 的 SHA-256 存放，天然去重；缺失就是缺失，不拿相似图凑
5. **只读**：除了「在访达里显示源文件」这一个动作，不写任何源文件
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:                                     # 允许当脚本直跑，也允许当包导入
    from workbench import audit as audit_mod
    from workbench import auth, health, security, settings as settings_mod
    from workbench.metrics import METRICS
except ImportError:                      # pragma: no cover - 直跑脚本时的兜底
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from workbench import audit as audit_mod
    from workbench import auth, health, security, settings as settings_mod
    from workbench.metrics import METRICS

import openpyxl
from PIL import Image

Image.MAX_IMAGE_PIXELS = 40_000_000

ROOT = Path(__file__).resolve().parent
VIEW_KEYS = ("live", "orders", "stock", "catalog")


class ConfigError(ValueError):
    """配置不合法。"""


def load_config(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"找不到配置文件：{path}")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置不是合法 JSON：{exc}") from exc

    if not isinstance(config.get("views"), dict) or not config["views"]:
        raise ConfigError("配置里需要 views（至少一个视图）")
    for key, view in config["views"].items():
        if key not in VIEW_KEYS:
            raise ConfigError(f"未知视图 {key!r}，可选：{'、'.join(VIEW_KEYS)}")
        if not view.get("file"):
            raise ConfigError(f"视图 {key} 缺少 file")
        if not isinstance(view.get("whitelist"), list) or not view["whitelist"]:
            raise ConfigError(f"视图 {key} 缺少 whitelist（这是数据外发白名单，不允许为空）")
    if not isinstance(config.get("stockViews", []), list):
        raise ConfigError("stockViews 必须是数组")
    if not isinstance(config.get("classify", {}), dict):
        raise ConfigError("classify 必须是对象")
    config["_base"] = str(path.parent.parent)      # 配置文件在 config/ 下，文件路径相对项目根
    return config


def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime.datetime) else value.isoformat()
    return str(value)


def public_config(config: dict) -> dict:
    """给前端的配置：只暴露展示用的信息，不含服务器文件路径。"""
    return {
        "title": config.get("title", "运营数据工作台"),
        "subtitle": config.get("subtitle", ""),
        "kicker": config.get("kicker", ""),
        "views": {key: {"title": view.get("title", key), "display": view.get("display", "")}
                  for key, view in config["views"].items()},
        "stockViews": [{"sheet": item.get("sheet", ""), "label": item.get("label", ""),
                        "note": item.get("note", "")}
                       for item in config.get("stockViews", [])],
        "classify": config.get("classify", {}),
    }


def resolve_source(config: dict, key: str) -> Path:
    view = config["views"][key]
    path = Path(view["file"])
    return path if path.is_absolute() else Path(config["_base"]) / path


def read_source(config: dict, key: str) -> dict:
    """读取一个视图的工作簿，只保留白名单字段。"""
    view = config["views"][key]
    whitelist = view["whitelist"]
    image_fields = view.get("imageFields") or []
    path = resolve_source(config, key)

    before = path.stat()
    book = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        sheets = []
        selected = ([book[view["sheet"]]] if view.get("sheet") and view["sheet"] in book.sheetnames
                    else book.worksheets)
        for sheet in selected:
            rows = sheet.iter_rows(values_only=True)
            headers = [text(value) for value in next(rows, ())]
            required = view.get("required") or []
            missing = [name for name in required if name not in headers]
            if missing:
                raise ValueError(f"工作表 {sheet.title} 缺少必需字段：{'、'.join(missing)}")
            indexes = [i for i, header in enumerate(headers) if header in whitelist]
            image_indexes = [i for i, header in enumerate(headers) if header in image_fields]
            filtered, images = [], []
            for row in rows:
                values = [text(row[i]) if i < len(row) else "" for i in indexes]
                if not any(item.strip() for item in values):
                    continue
                filtered.append(values)
                url = next((text(row[i]).strip() for i in image_indexes
                            if i < len(row) and text(row[i]).strip()), "")
                images.append(image_status(config, url))
            sheets.append({
                "name": sheet.title,
                "headers": headers,
                "safeHeaders": [headers[i] for i in indexes],
                "rows": filtered,
                "images": images,
            })
    finally:
        book.close()

    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise RuntimeError("读取期间源文件发生变化，请刷新重试")

    return {
        "name": path.name,
        "modified": datetime.datetime.fromtimestamp(after.st_mtime).astimezone().isoformat(),
        "loaded": datetime.datetime.now().astimezone().isoformat(),
        "sheets": sheets,
    }


def image_status(config: dict, url: str) -> str:
    """图片状态：/images/<sha> | unavailable（有 URL 但没缓存） | missing（源表没 URL）。"""
    if not url:
        return "missing"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    cache = Path(config.get("imageCache", "image_cache"))
    if not cache.is_absolute():
        cache = Path(config["_base"]) / cache
    return f"/images/{digest}" if (cache / f"{digest}.img").is_file() else "unavailable"


class Handler(BaseHTTPRequestHandler):
    config: dict = {}
    server_version = "ops-workbench/1.0"
    verbose: bool = False        # 测试与默认运行时安静，排障时加 --verbose
    settings: object = None      # settings.Settings
    audit: object = None         # audit.AuditLog
    limiter: object = None       # security.RateLimiter
    started_at: float = 0.0
    _status: int = 200
    _route: str = "other"

    def log_message(self, fmt, *args):      # noqa: A003
        if self.verbose:
            super().log_message(fmt, *args)

    # ---------- 安全校验 ----------
    def _client_ip(self) -> str:
        if getattr(self.settings, "trust_proxy", False):
            forwarded = self.headers.get("X-Forwarded-For", "")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return self.client_address[0] if self.client_address else ""

    def _same_origin(self) -> bool:
        expected = f"127.0.0.1:{self.server.server_port}"
        if getattr(self.settings, "trust_proxy", False):
            # 反代场景：Host / Origin 由 nginx 传递，改成校验 X-Forwarded-Host 是否同一个
            forwarded_host = self.headers.get("X-Forwarded-Host", "")
            origin = self.headers.get("Origin")
            if origin:
                return bool(forwarded_host) and origin.endswith(forwarded_host)
            return True
        host = self.headers.get("Host", "")
        if host != expected:
            return False
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{expected}":
            return False
        return self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")

    # ---------- 身份与审计 ----------
    def _token_from_request(self) -> str:
        header = self.headers.get("Authorization", "")
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        query = parse_qs(urlparse(self.path).query)
        return (query.get("t") or [""])[0].strip()

    def _principal(self):
        token = self._token_from_request()
        if token:
            return auth.verify(self.settings.secret, token)
        if not getattr(self.settings, "tokens_enabled", False):
            return auth.ANONYMOUS           # 本机只读模式：行为与旧版一致
        raise auth.TokenError("这个地址需要访问令牌")

    def _audit(self, principal, action: str, *, view: str = "", rows=None, status: int = 200):
        if self.audit is None:
            return
        self.audit.write(subject=principal.subject, role=principal.role, action=action,
                         view=view, rows=rows, ip=self._client_ip(), status=status)

    def _send(self, status: int, data: bytes, content_type: str,
              extra_headers: dict | None = None) -> None:
        self._status = status
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in security.SECURITY_HEADERS.items():
            if name != "X-Content-Type-Options":
                self.send_header(name, value)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    # ---------- 路由 ----------
    def _begin(self) -> float:
        self._status = 200
        return time.perf_counter()

    def _finish(self, route: str, started: float) -> None:
        self._route = route
        METRICS.observe(route, self._status, time.perf_counter() - started)

    def do_GET(self) -> None:                      # noqa: N802
        started = self._begin()
        route = "other"
        try:
            route = self._handle_get()
        finally:
            self._finish(route, started)

    def _handle_get(self) -> str:
        path = self.path.split("?", 1)[0]

        # 探针不需要令牌，也不能被同源校验与限流挡住（nginx 每 5 秒就会打一次）
        if path == "/healthz":
            self._json(health.healthz(self.started_at))
            return "health"
        if path == "/readyz":
            cache = Path(self.config.get("imageCache", "image_cache"))
            if not cache.is_absolute():
                cache = Path(self.config["_base"]) / cache
            probe = None
            try:
                probe = resolve_source(self.config, "live")
            except Exception:
                probe = None
            ok, body = health.readyz(config=self.config, probe_file=probe, cache_dir=cache)
            self._json(body, 200 if ok else 503)
            return "ready"
        if path == "/metrics":
            self._send(200, METRICS.render().encode("utf-8"),
                       "text/plain; version=0.0.4; charset=utf-8")
            return "metrics"

        if self.limiter is not None and not self.limiter.allow(self._client_ip()):
            self._send(429, json.dumps({"error": "请求太频繁"}, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", {"Retry-After": "10"})
            return "other"
        if not self._same_origin():
            self.send_error(403)
            return "other"
        try:
            principal = self._principal()
        except auth.TokenError as exc:
            self._send(401, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", {"WWW-Authenticate": "Bearer"})
            return "other"

        if path in ("/", "/index.html"):
            self._send(200, (ROOT / "workbench" / "index.html").read_bytes(),
                       "text/html; charset=utf-8")
            return "index"
        if path == "/api/config":
            views = {k: v for k, v in public_config(self.config)["views"].items()
                     if principal.allows_view(k)}
            payload = dict(public_config(self.config))
            payload["views"] = views
            self._json(payload)
            self._audit(principal, "read-config")
            return "config"
        if path == "/api/audit":
            if not principal.can("audit"):
                self._json({"error": "需要 admin 权限"}, 403)
                return "audit"
            limit = min(500, int((parse_qs(urlparse(self.path).query).get("limit") or ["50"])[0]))
            records = audit_mod.read_recent(self.audit.dir if self.audit else Path("logs"), limit)
            self._json({"records": records})
            return "audit"
        match = re.fullmatch(r"/api/(live|orders|stock|catalog)", path)
        if match:
            return self._view(match.group(1), principal)
        match = re.fullmatch(r"/images/([0-9a-f]{64})", path)
        if match:
            self._image(match.group(1))
            return "image"
        self.send_error(404)
        return "other"

    def do_POST(self) -> None:                     # noqa: N802
        started = self._begin()
        try:
            self._handle_post()
        finally:
            self._finish("reveal", started)

    def _handle_post(self) -> None:
        """唯一写操作：在文件管理器里定位源文件（不修改内容）。"""
        if not self._same_origin():
            self.send_error(403)
            return
        if self.limiter is not None and not self.limiter.allow(self._client_ip()):
            self._send(429, json.dumps({"error": "请求太频繁"}, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", {"Retry-After": "10"})
            return
        try:
            principal = self._principal()
        except auth.TokenError as exc:
            self._send(401, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", {"WWW-Authenticate": "Bearer"})
            return
        # 本机只读模式（无令牌）保留原有行为；发出去的令牌一律按角色校验
        if not principal.can("reveal") and not principal.anonymous:
            self._json({"error": "需要 admin 权限"}, 403)
            return
        if (self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json"):
            self.send_error(403)
            return
        match = re.fullmatch(r"/api/reveal/(live|orders|stock|catalog)", self.path.split("?")[0])
        if not match:
            self.send_error(404)
            return
        key = match.group(1)
        try:
            path = resolve_source(self.config, key)
            if not path.is_file():
                raise FileNotFoundError("数据文件不存在")
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/open", "-R", str(path)], check=True,
                               timeout=10, capture_output=True)
            self._audit(principal, "reveal", view=key)
            return self._json({"ok": True, "platform": sys.platform})
        except (OSError, subprocess.SubprocessError) as exc:
            return self._json({"error": str(exc)}, 500)

    def _view(self, key: str, principal=None) -> str:
        principal = principal or auth.ANONYMOUS
        if not principal.allows_view(key):
            self._json({"error": f"这个令牌没有 {key} 视图的权限"}, 403)
            self._audit(principal, "denied", view=key, status=403)
            return "view"
        try:
            reader = getattr(self, "read_view", read_source)
            payload = reader(self.config, key)
            rows = len(payload.get("rows") or []) if isinstance(payload, dict) else None
            self._json(payload)
            self._audit(principal, "read-view", view=key, rows=rows)
            return "view"
        except FileNotFoundError:
            self._json({"error": "源文件缺失，请在文件生成完成后刷新"}, 404)
            self._audit(principal, "read-view", view=key, status=404)
            return "view"
        except Exception as exc:                    # 读取失败要给出可操作的信息
            self._json({"error": f"读取失败：{type(exc).__name__}：{exc}"}, 500)
            self._audit(principal, "read-view", view=key, status=500)
            return "view"

    def _image(self, digest: str) -> None:
        cache = Path(self.config.get("imageCache", "image_cache"))
        if not cache.is_absolute():
            cache = Path(self.config["_base"]) / cache
        candidate = cache / f"{digest}.img"
        try:
            with Image.open(candidate) as image:
                if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                    raise ValueError("图片像素过大")
                content_type = {"JPEG": "image/jpeg", "MPO": "image/jpeg", "PNG": "image/png",
                                "WEBP": "image/webp", "GIF": "image/gif"}[image.format]
                image.verify()
            return self._send(200, candidate.read_bytes(), content_type)
        except (OSError, ValueError, KeyError, Image.DecompressionBombError):
            self.send_error(404)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="运营数据工作台：本机只读服务")
    parser.add_argument("--config", default=str(ROOT / "config" / "config.json"),
                        help="配置文件路径，默认 config/config.json")
    parser.add_argument("--port", type=int, default=None, help="端口，默认取配置里的 port 或 8765")
    parser.add_argument("--verbose", action="store_true", help="打印每条访问日志")
    parser.add_argument("--source", choices=["excel", "sql"], default="excel",
                        help="数据源：excel（默认，直接读工作簿）或 sql（读 sql/workbench.db）")
    args = parser.parse_args(argv)

    config_path = Path(args.config)
    if not config_path.exists():
        example = ROOT / "config" / "config.example.json"
        print(f"⚠ 没有找到 {config_path}，先复制示例：\n"
              f"    cp {example} {config_path}\n"
              f"  再按自己的表结构改 file 和 whitelist。", file=sys.stderr)
        return 1
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"✗ 配置有问题：{exc}", file=sys.stderr)
        return 1

    reader = read_source
    if args.source == "sql":
        from datasource_sql import read_source_sql
        reader = read_source_sql
        print("数据源：SQLite（sql/workbench.db）")

    try:
        runtime = settings_mod.load(config)
    except settings_mod.SettingsError as exc:
        print(f"✗ 运行配置有问题：{exc}", file=sys.stderr)
        return 1
    dirs = settings_mod.ensure_dirs(runtime, ROOT)
    audit_log = audit_mod.AuditLog(dirs["audit"], retain_days=runtime.audit_retain_days)
    limiter = security.RateLimiter(capacity=runtime.rate_limit)

    handler = type("BoundHandler", (Handler,),
                   {"config": config, "verbose": args.verbose, "read_view": staticmethod(reader),
                    "settings": runtime, "audit": audit_log, "limiter": limiter,
                    "started_at": time.time()})
    port = args.port or int(getattr(runtime, "port", None) or config.get("port", 8765))
    bind_host = getattr(runtime, "host", "127.0.0.1")
    server = ThreadingHTTPServer((bind_host, port), handler)
    print(f"运营数据工作台：http://{bind_host}:{server.server_port}/")
    print(f"配置：{config_path}")
    print("运行：" + settings_mod.summary(runtime))
    print("只读服务 · 按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
