#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQL 层测试：表结构、视图一致性、指标口径、数据源接口。

运行：python3 -m pytest tests/ -q
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"
CFG = ROOT / "config" / "config.example.json"
DB = SQL / "workbench.db"


@pytest.fixture(scope="session")
def conn():
    if not DB.exists():
        subprocess.run([sys.executable, str(SQL / "etl_to_sqlite.py")], check=True)
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


def test_tables_created(conn):
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"dim_sku", "fact_stock", "fact_order_item", "fact_live"} <= names


def test_views_created(conn):
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='view'")}
    assert {"v_daily_gmv", "v_sku_sales", "v_live", "v_orders", "v_stock", "v_catalog"} <= names


def test_raw_row_counts_match_views(conn):
    for key in ["live", "orders", "stock", "catalog"]:
        raw = conn.execute(f"SELECT COUNT(*) FROM raw_{key}").fetchone()[0]
        view = conn.execute(f"SELECT COUNT(*) FROM v_{key}").fetchone()[0]
        assert raw == view, key


def test_view_columns_match_whitelist(conn):
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    for key, view in cfg["views"].items():
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info("v_{key}")')]
        for c in view["whitelist"]:
            assert c in cols, f"{key} 缺少 {c}"


def test_order_primary_key_unique(conn):
    dup = conn.execute(
        "SELECT COUNT(*) FROM (SELECT sub_order_no FROM fact_order_item "
        "GROUP BY sub_order_no HAVING COUNT(*)>1)").fetchone()[0]
    assert dup == 0


def test_daily_gmv_equals_sum_of_paid(conn):
    total = conn.execute(
        "SELECT ROUND(SUM(paid_amount),2) FROM fact_order_item WHERE order_status<>'已关闭'"
    ).fetchone()[0]
    summed = conn.execute("SELECT ROUND(SUM(gmv),2) FROM v_daily_gmv").fetchone()[0]
    assert total == summed


def test_daily_aov_formula(conn):
    bad = conn.execute(
        "SELECT COUNT(*) FROM v_daily_gmv WHERE ABS(aov - ROUND(gmv/order_cnt,2)) > 0.01"
    ).fetchone()[0]
    assert bad == 0


def test_refund_rate_range(conn):
    bad = conn.execute(
        "SELECT COUNT(*) FROM v_sku_sales WHERE refund_rate < 0 OR refund_rate > 100"
    ).fetchone()[0]
    assert bad == 0


def test_refund_qty_not_exceed_sold(conn):
    bad = conn.execute(
        "SELECT COUNT(*) FROM v_sku_sales WHERE refund_qty > sold_qty"
    ).fetchone()[0]
    assert bad == 0


def test_window_function_one_row_per_sku(conn):
    rows = conn.execute("""
        SELECT COUNT(*) FROM (
            SELECT sku_code, ROW_NUMBER() OVER (PARTITION BY sku_code ORDER BY updated_at DESC) rn
            FROM fact_stock) WHERE rn=1""").fetchone()[0]
    skus = conn.execute("SELECT COUNT(DISTINCT sku_code) FROM fact_stock").fetchone()[0]
    assert rows == skus


def test_sql_datasource_matches_config():
    sys.path.insert(0, str(ROOT))
    import server, datasource_sql
    cfg = server.load_config(CFG)
    for key, view in cfg["views"].items():
        data = datasource_sql.read_source_sql(cfg, key)
        sheet = data["sheets"][0]
        assert set(sheet["safeHeaders"]) <= set(view["whitelist"])
        assert len(sheet["rows"]) > 0


def test_quality_check_runs():
    r = subprocess.run([sys.executable, str(SQL / "quality_check.py"),
                        "--out", "/tmp/qc_test.md"], capture_output=True, text=True)
    assert r.returncode == 0
    assert Path("/tmp/qc_test.md").exists()


def test_report_cli_runs():
    r = subprocess.run([sys.executable, str(SQL / "report.py")],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "经营日报" in r.stdout
