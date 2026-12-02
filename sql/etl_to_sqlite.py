#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 demo 的四个 Excel 落进 SQLite，供 SQL 查询。

对应工作台里的"采集 → 清洗 → 落库"三步：
  1. pandas 读 Excel（相当于从各平台导出的原始表）
  2. 字段改名、类型转换、去重（清洗）
  3. to_sql 写入 SQLite（落库）

用法：python3 etl_to_sqlite.py
输出：workbench.db（可直接用 sqlite3 或 DB Browser 打开）
"""
import json
from pathlib import Path
import sqlite3
import pandas as pd

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent / "demo"
DB = HERE / "workbench.db"
SCHEMA = HERE / "schema.sql"
VIEWS = HERE / "views.generated.sql"
CONFIG = HERE.parent / "config" / "config.example.json"


def load(name: str) -> pd.DataFrame:
    p = DEMO / f"{name}.xlsx"
    if not p.exists():
        raise FileNotFoundError(p)
    return pd.read_excel(p)


def main() -> None:
    if DB.exists():
        DB.unlink()

    conn = sqlite3.connect(DB)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))

        # ---- 商品维表
        cat = load("catalog")
        dim = pd.DataFrame({
            "sku_code": cat["商品编码"].astype(str).str.strip(),
            "sku_name": cat["优先商品名称"].astype(str).str.strip(),
            "cost_price": pd.to_numeric(cat.get("成本价"), errors="coerce"),
            "spec": cat.get("规格原文"),
            "image_url": cat.get("图片链接"),
        }).drop_duplicates(subset=["sku_code"])
        dim.to_sql("dim_sku", conn, if_exists="append", index=False)

        # ---- 库存事实表
        st = load("stock")
        fs = pd.DataFrame({
            "sku_code": st["商品编码"].astype(str).str.strip(),
            "warehouse": st.get("分仓名称", pd.Series(["主仓"] * len(st))).fillna("主仓"),
            "qty_real": pd.to_numeric(st.get("实际库存数"), errors="coerce").fillna(0).astype(int),
            "qty_locked": pd.to_numeric(st.get("订单占有数"), errors="coerce").fillna(0).astype(int),
            "qty_avail": pd.to_numeric(st.get("可用数"), errors="coerce").fillna(0).astype(int),
            "updated_at": pd.to_datetime(st.get("库存更新时间"), errors="coerce").astype(str),
        }).drop_duplicates(subset=["sku_code", "warehouse"])
        fs.to_sql("fact_stock", conn, if_exists="append", index=False)

        # ---- 订单事实表（按子订单粒度）
        od = load("orders")
        fo = pd.DataFrame({
            "sub_order_no": od["子订单编号"].astype(str),
            "main_order_no": od["主订单编号"].astype(str),
            "sku_code": od.get("商家编码").astype(str),
            "sku_name": od.get("商品名称"),
            "qty": pd.to_numeric(od.get("商品数量"), errors="coerce").fillna(1).astype(int),
            "item_amount": pd.to_numeric(od.get("商品金额"), errors="coerce"),
            "paid_amount": pd.to_numeric(od.get("成交金额"), errors="coerce"),
            "pay_time": pd.to_datetime(od.get("支付完成时间"), errors="coerce").astype(str),
            "order_status": od.get("订单状态"),
            "after_sale": od.get("售后状态"),
            "buyer_phone": od.get("买家手机号").astype(str),
        }).drop_duplicates(subset=["sub_order_no"])
        fo.to_sql("fact_order_item", conn, if_exists="append", index=False)

        # ---- 直播场次事实表
        lv = load("live")
        fl = pd.DataFrame({
            "live_id": lv["直播间ID"].astype(str),
            "live_name": lv.get("直播间名称"),
            "start_at": pd.to_datetime(lv.get("开播时间"), errors="coerce").astype(str),
            "end_at": pd.to_datetime(lv.get("直播结束时间"), errors="coerce").astype(str),
            "cost": pd.to_numeric(lv.get("整体消耗"), errors="coerce"),
            "gmv": pd.to_numeric(lv.get("整体成交金额"), errors="coerce"),
            "order_cnt": pd.to_numeric(lv.get("整体成交订单数"), errors="coerce"),
            "roi": pd.to_numeric(lv.get("整体支付ROI"), errors="coerce"),
            "gpm": pd.to_numeric(lv.get("GPM"), errors="coerce"),
            "viewers": pd.to_numeric(lv.get("直播间整体观看人数"), errors="coerce"),
        }).drop_duplicates(subset=["live_id"])
        fl.to_sql("fact_live", conn, if_exists="append", index=False)

        # ---- 原始落地层：按白名单把 Excel 原样写进 raw_<key>
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        conn.executescript(VIEWS.read_text(encoding="utf-8"))
        for key, view in cfg["views"].items():
            src = DEMO / Path(view["file"]).name
            if not src.exists():
                continue
            df = pd.read_excel(src, dtype=str)
            cols = [c for c in view["whitelist"] if c in df.columns]
            df = df[cols].fillna("")
            df.to_sql(f"raw_{key}", conn, if_exists="append", index=False)

        conn.commit()

        for t in ["dim_sku", "fact_stock", "fact_order_item", "fact_live",
                  "raw_live", "raw_orders", "raw_stock", "raw_catalog"]:
            n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:<16} {n} 行")
        print(f"\n✓ 落库完成 → {DB}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
