#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""企业化改造的测试：令牌 / 审计 / 指标 / 探针 / 限流 / 设置。

这里刻意只测「约定」而不是「实现细节」：
令牌能发能验、过期和篡改必须被拒；审计写进去了能读回来；
指标渲染出来能被 Prometheus 解析；就绪探针在数据缺失时必须报 not-ready。
"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from workbench import audit as audit_mod
from workbench import auth, health, security, settings as settings_mod
from workbench.metrics import Metrics

SECRET = "test-secret-please-change"


class TestAuth(unittest.TestCase):
    def test_签发与校验往返(self):
        token = auth.issue(SECRET, "zhangsan", role="analyst", views=["live", "orders"],
                           ttl_seconds=600)
        principal = auth.verify(SECRET, token)
        self.assertEqual(principal.subject, "zhangsan")
        self.assertEqual(principal.role, "analyst")
        self.assertEqual(principal.views, ("live", "orders"))

    def test_默认全部视图(self):
        token = auth.issue(SECRET, "lisi")
        self.assertEqual(auth.verify(SECRET, token).views, ("*",))

    def test_换密钥必须验不过(self):
        token = auth.issue(SECRET, "zhangsan")
        with self.assertRaises(auth.TokenError):
            auth.verify("another-secret", token)

    def test_篡改载荷必须验不过(self):
        token = auth.issue(SECRET, "zhangsan", role="viewer")
        head, body, sig = token.split(".")
        forged = auth._b64e(json.dumps({"s": "zhangsan", "r": "admin", "v": "*",
                                        "e": int(time.time()) + 600}).encode())
        with self.assertRaises(auth.TokenError):
            auth.verify(SECRET, f"{head}.{forged}.{sig}")

    def test_过期必须验不过(self):
        token = auth.issue(SECRET, "zhangsan", ttl_seconds=-1)
        with self.assertRaises(auth.TokenError):
            auth.verify(SECRET, token)

    def test_格式不对必须验不过(self):
        for bad in ("", "abc", "v1.only-two", "v2.a.b"):
            with self.assertRaises(auth.TokenError):
                auth.verify(SECRET, bad)

    def test_角色权限(self):
        viewer = auth.Principal(subject="a", role="viewer")
        analyst = auth.Principal(subject="b", role="analyst")
        admin = auth.Principal(subject="c", role="admin")
        self.assertTrue(viewer.can("read"))
        self.assertFalse(viewer.can("export"))
        self.assertTrue(analyst.can("export"))
        self.assertFalse(analyst.can("reveal"))
        self.assertTrue(admin.can("reveal"))
        self.assertTrue(admin.can("audit"))

    def test_视图范围(self):
        principal = auth.Principal(subject="a", role="viewer", views=("live",))
        self.assertTrue(principal.allows_view("live"))
        self.assertFalse(principal.allows_view("orders"))

    def test_未知角色签发被拒(self):
        with self.assertRaises(auth.TokenError):
            auth.issue(SECRET, "a", role="god")

    def test_空密钥不能验签(self):
        token = auth.issue(SECRET, "a")
        with self.assertRaises(auth.TokenError):
            auth.verify("", token)


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "audit"
        self.log = audit_mod.AuditLog(self.dir, retain_days=30)

    def tearDown(self):
        self.tmp.cleanup()

    def test_写入后能读回(self):
        self.log.write(subject="zhangsan", role="viewer", action="read-view",
                       view="live", rows=42, ip="10.0.0.8")
        records = audit_mod.read_recent(self.dir, limit=10)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["view"], "live")
        self.assertEqual(records[0]["rows"], 42)
        self.assertEqual(records[0]["subject"], "zhangsan")

    def test_只记元数据不记内容(self):
        self.log.write(subject="a", role="viewer", action="read-view", view="orders")
        raw = next(self.dir.glob("audit-*.jsonl")).read_text(encoding="utf-8")
        self.assertNotIn("成本价", raw)
        self.assertIn('"action":"read-view"', raw)

    def test_按视图过滤(self):
        self.log.write(subject="a", role="viewer", action="read-view", view="live")
        self.log.write(subject="a", role="viewer", action="read-view", view="orders")
        self.assertEqual(len(audit_mod.read_recent(self.dir, view="orders")), 1)

    def test_关闭后不落盘(self):
        silent = audit_mod.AuditLog(Path(self.tmp.name) / "off", enabled=False)
        silent.write(subject="a", role="viewer", action="read-view", view="live")
        self.assertFalse((Path(self.tmp.name) / "off").exists())

    def test_清理过期文件(self):
        from datetime import datetime
        old = self.dir / "audit-20200101.jsonl"
        old.write_text("{}\n", encoding="utf-8")
        removed = self.log.cleanup(now=datetime(2026, 12, 4))
        self.assertIn(old.name, removed)
        self.assertFalse(old.exists())

    def test_写失败不抛异常(self):
        broken = audit_mod.AuditLog(self.dir / "x", enabled=True)
        broken.dir = Path("/proc/definitely-not-writable/nope")   # 一定写不进去
        broken.write(subject="a", role="viewer", action="read-view", view="live")
        self.assertEqual(broken.dropped, 1)


class TestMetrics(unittest.TestCase):
    def test_渲染出计数器与直方图(self):
        m = Metrics()
        m.observe("view", 200, 0.012)
        m.observe("view", 500, 0.5)
        text = m.render()
        self.assertIn('workbench_requests_total{route="view",status="2xx"} 1', text)
        self.assertIn('workbench_requests_total{route="view",status="5xx"} 1', text)
        self.assertIn('workbench_request_duration_seconds_bucket{route="view",le="0.025"} 1', text)
        self.assertIn('workbench_request_duration_seconds_count{route="view"} 2', text)

    def test_分桶单调不减(self):
        m = Metrics()
        for seconds in (0.001, 0.02, 0.3, 2.0):
            m.observe("view", 200, seconds)
        text = m.render()
        values = []
        for line in text.splitlines():
            if "duration_seconds_bucket" in line and 'route="view"' in line:
                values.append(int(line.rsplit(" ", 1)[1]))
        self.assertEqual(values, sorted(values))

    def test_未知路由归到other(self):
        m = Metrics()
        m.observe("../../etc/passwd", 200, 0.01)
        self.assertIn('route="other"', m.render())


class TestHealth(unittest.TestCase):
    def test_healthz(self):
        body = health.healthz(time.time() - 12)
        self.assertEqual(body["status"], "ok")
        self.assertGreaterEqual(body["uptimeSeconds"], 12)

    def test_readyz全通过(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.xlsx"
            src.write_bytes(b"x" * 16)
            ok, body = health.readyz(config={"views": {"live": {"whitelist": ["a"]}}},
                                     probe_file=src, cache_dir=Path(tmp) / "cache")
            self.assertTrue(ok)
            self.assertEqual(body["status"], "ready")

    def test_数据缺失必须not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, body = health.readyz(config={"views": {"live": {"whitelist": ["a"]}}},
                                     probe_file=Path(tmp) / "missing.xlsx",
                                     cache_dir=Path(tmp) / "cache")
            self.assertFalse(ok)
            self.assertFalse(body["checks"]["datasource"])


class TestSecurity(unittest.TestCase):
    def test_限流到上限后拒绝(self):
        limiter = security.RateLimiter(capacity=3, window_seconds=10)
        now = 1000.0
        self.assertTrue(all(limiter.allow("1.2.3.4", now=now) for _ in range(3)))
        self.assertFalse(limiter.allow("1.2.3.4", now=now))
        self.assertTrue(limiter.allow("1.2.3.4", now=now + 10))   # 补满后恢复

    def test_不同IP互不影响(self):
        limiter = security.RateLimiter(capacity=1, window_seconds=10)
        self.assertTrue(limiter.allow("a", now=1.0))
        self.assertFalse(limiter.allow("a", now=1.0))
        self.assertTrue(limiter.allow("b", now=1.0))

    def test_安全头齐全(self):
        for name in ("Content-Security-Policy", "X-Frame-Options", "Referrer-Policy"):
            self.assertIn(name, security.SECURITY_HEADERS)


class TestSettings(unittest.TestCase):
    def test_环境变量覆盖配置文件(self):
        env = {"WORKBENCH_PORT": "9000", "WORKBENCH_SECRET": "abc"}
        import os
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            s = settings_mod.load({"port": 8765})
            self.assertEqual(s.port, 9000)
            self.assertTrue(s.tokens_enabled)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_端口非法必须报错(self):
        with self.assertRaises(settings_mod.SettingsError):
            settings_mod.load({"port": 70000})

    def test_摘要不泄露密钥(self):
        s = settings_mod.Settings(secret="super-secret-value")
        self.assertNotIn("super-secret-value", settings_mod.summary(s))
        self.assertIn("已配置", settings_mod.summary(s))


if __name__ == "__main__":
    unittest.main()
