#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQLite 数据源：替代 server.py 里的 Excel 读取，返回完全相同的结构。

为什么要这一层：
    Excel 版每次请求都要重新解析工作簿；SQL 版直接查视图，快且能下沉聚合。
    接口结构保持一致，所以前端页面一行都不用改。

用法：
    python3 server.py --source sql
"""
from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_DEFAULT = HERE / "sql" / "workbench.db"

# 哪些视图带图片字段（和 config 里的 imageFields 对应）
IMAGE_FIELDS = {"catalog": "图片链接", "stock": "图片来源URL"}


def _db_path(config: dict) -> Path:
    raw = config.get("sqlite")
    if not raw:
        return DB_DEFAULT
    path = Path(raw)
    return path if path.is_absolute() else Path(config["_base"]) / path


def read_source_sql(config: dict, key: str) -> dict:
    """查 v_<key> 视图，产出与 read_source() 相同的数据结构。"""
    view = config["views"][key]
    db = _db_path(config)
    if not db.exists():
        raise FileNotFoundError(f"{db} 不存在，先运行 sql/etl_to_sqlite.py 落库")

    stat = db.stat()
    whitelist = list(view["whitelist"])
    img_field = IMAGE_FIELDS.get(key)

    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        cur = conn.execute(f'SELECT * FROM "v_{key}"')
        headers = [d[0] for d in cur.description]
        cols = [c for c in whitelist if c in headers]
        idx = [headers.index(c) for c in cols]
        rows, images = [], []
        for row in cur.fetchall():
            values = ["" if row[i] is None else str(row[i]) for i in idx]
            if not any(v.strip() for v in values):
                continue
            rows.append(values)
            if img_field and img_field in headers:
                url = str(row[headers.index(img_field)] or "").strip()
            else:
                url = ""
            images.append(url)
    finally:
        conn.close()

    from server import image_status          # 复用现有图片状态判断，避免逻辑重复

    return {
        "name": f"{db.name} · v_{key}",
        "modified": datetime.datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(),
        "loaded": datetime.datetime.now().astimezone().isoformat(),
        "sheets": [{
            "name": view.get("title", key),
            "headers": cols,
            "safeHeaders": cols,
            "rows": rows,
            "images": [image_status(config, url) for url in images],
        }],
    }
