#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据质量体检：六项检查，输出 Markdown 报告。

对应数据质量的五个维度（完整性 / 一致性 / 准确性 / 及时性 / 唯一性）。

用法：python3 quality_check.py [--db workbench.db] [--out quality_report.md]
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent

CHECKS = [
    ("唯一性", "订单主键重复",
     "SELECT COUNT(*) FROM (SELECT sub_order_no FROM fact_order_item "
     "GROUP BY sub_order_no HAVING COUNT(*) > 1)"),
    ("完整性", "订单时间缺失",
     "SELECT COUNT(*) FROM fact_order_item WHERE pay_time IS NULL OR pay_time = ''"),
    ("完整性", "订单金额缺失",
     "SELECT COUNT(*) FROM fact_order_item WHERE paid_amount IS NULL"),
    ("一致性", "订单引用了商品维表里没有的 SKU",
     "SELECT COUNT(*) FROM fact_order_item o LEFT JOIN dim_sku d "
     "ON d.sku_code = o.sku_code WHERE d.sku_code IS NULL"),
    ("准确性", "库存可用数为负",
     "SELECT COUNT(*) FROM fact_stock WHERE qty_avail < 0"),
    ("准确性", "成交金额为负或为零",
     "SELECT COUNT(*) FROM fact_order_item WHERE paid_amount <= 0"),
]


def run(db: Path) -> tuple[list[dict], dict]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        results = []
        for dim, name, sql in CHECKS:
            try:
                n = conn.execute(sql).fetchone()[0]
                results.append({"dim": dim, "name": name, "count": n, "ok": n == 0})
            except sqlite3.Error as exc:
                results.append({"dim": dim, "name": name, "count": -1, "ok": False,
                                "err": str(exc)})
        rows = conn.execute("SELECT COUNT(*) FROM fact_order_item").fetchone()[0]
        views = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='view'").fetchone()[0]
        tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        stats = {"orders": rows, "views": views, "tables": tables}
    finally:
        conn.close()
    return results, stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(HERE / "workbench.db"))
    ap.add_argument("--out", default=str(HERE / "quality_report.md"))
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"✗ 找不到 {db}，先跑 etl_to_sqlite.py")
        return 1

    results, stats = run(db)
    bad = [r for r in results if not r["ok"]]

    lines = [
        "# 数据质量报告",
        "",
        f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- 数据库：`{db.name}`",
        f"- 表 {stats['tables']} 个 · 视图 {stats['views']} 个 · 订单明细 {stats['orders']} 行",
        "",
        "| 维度 | 检查项 | 异常条数 | 结果 |",
        "|---|---|---|---|",
    ]
    for r in results:
        flag = "✅ 通过" if r["ok"] else f"❌ {r['count']} 条"
        lines.append(f"| {r['dim']} | {r['name']} | {r['count']} | {flag} |")

    lines += ["", f"**结论**：{'全部通过' if not bad else f'{len(bad)} 项待处理'}"]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")

    for r in results:
        print(("  ✅ " if r["ok"] else "  ❌ ") + f"[{r['dim']}] {r['name']} → {r['count']}")
    print(f"\n✓ 报告已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
