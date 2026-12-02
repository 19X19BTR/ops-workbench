#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""经营日报 CLI：一条命令出 Markdown 日报（也可导出 CSV）。

用法：
    python3 report.py                      # 打印到屏幕
    python3 report.py --out daily.md       # 写文件
    python3 report.py --csv daily.csv      # 导 CSV
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent

Q_DAILY = """
SELECT dt, order_cnt, gmv, aov FROM v_daily_gmv ORDER BY dt DESC LIMIT 7
"""
Q_REFUND = """
SELECT sku_code, sold_qty, refund_qty, refund_rate FROM v_sku_sales
WHERE sold_qty >= 1 ORDER BY refund_rate DESC, sold_qty DESC LIMIT 5
"""
Q_STOCK = """
SELECT sku_code, qty_avail FROM fact_stock WHERE qty_avail < 20
ORDER BY qty_avail ASC LIMIT 5
"""
Q_LIVE = """
SELECT live_id, live_name, cost, gmv,
       ROUND(gmv / NULLIF(cost,0), 2) AS roi,
       ROUND(gmv / NULLIF(order_cnt,0), 2) AS aov
FROM fact_live ORDER BY start_at DESC
"""


def fetch(conn, sql):
    cur = conn.execute(sql)
    return [c[0] for c in cur.description], cur.fetchall()


def build(db: Path) -> tuple[str, list[tuple]]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        h1, daily = fetch(conn, Q_DAILY)
        h2, refund = fetch(conn, Q_REFUND)
        h3, stock = fetch(conn, Q_STOCK)
        h4, live = fetch(conn, Q_LIVE)
    finally:
        conn.close()

    L = [f"# 经营日报 {datetime.now():%Y-%m-%d}", ""]

    L += ["## 一、近 7 日成交", "", "| 日期 | 订单数 | GMV | 客单价 |", "|---|---|---|---|"]
    L += [f"| {d} | {c} | {g:,.2f} | {a:,.2f} |" for d, c, g, a in daily]

    L += ["", "## 二、退货率最高的商品", "", "| SKU | 销量 | 退货量 | 退货率% |", "|---|---|---|---|"]
    L += [f"| {s} | {q} | {r} | {rate} |" for s, q, r, rate in refund]

    L += ["", "## 三、库存预警（可用 < 20）", "", "| SKU | 可用库存 |", "|---|---|"]
    L += [f"| {s} | {q} |" for s, q in stock] or ["| — | — |"]

    L += ["", "## 四、直播场次", "", "| 场次 | 消耗 | GMV | ROI | 客单价 |", "|---|---|---|---|---|"]
    L += [f"| {n} | {c:,.2f} | {g:,.2f} | {roi} | {aov} |" for _, n, c, g, roi, aov in live]

    return "\n".join(L) + "\n", [("daily", h1, daily), ("refund", h2, refund), ("live", h4, live)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(HERE / "workbench.db"))
    ap.add_argument("--out")
    ap.add_argument("--csv")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"✗ 找不到 {db}")
        return 1

    text, blocks = build(db)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"✓ 日报已写入 {args.out}")
    else:
        print(text)

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            for name, headers, rows in blocks:
                w.writerow([f"# {name}"] + headers)
                w.writerows(rows)
                w.writerow([])
        print(f"✓ CSV 已导出 {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
