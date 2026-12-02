#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据 config 里的白名单，生成"应用层视图" DDL。

分三层：
  raw_<key>   原始落地层：Excel 白名单字段原样进库（全部 TEXT，不做加工）
  dim_/fact_  建模层：按业务粒度拆的事实表和维表（见 schema.sql，手写）
  v_<key>     应用层：给网页用的视图，字段名和 Excel 一致，业务方直接查

用法：python3 build_views.py  → 输出 views.generated.sql
"""
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "config" / "config.example.json"
OUT = HERE / "views.generated.sql"


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def main() -> None:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    lines, views = [], []

    for key, view in cfg["views"].items():
        cols = view["whitelist"]
        raw = f"raw_{key}"
        lines.append(f"-- {view.get('title', key)}：原始落地表")
        lines.append(f"DROP TABLE IF EXISTS {raw};")
        lines.append(f"CREATE TABLE {raw} (")
        lines.append(",\n".join(f"    {quote(c)} TEXT" for c in cols))
        lines.append(");")
        lines.append("")

        sel = ",\n".join(f"    {quote(c)}" for c in cols)
        lines.append(f"-- {view.get('title', key)}：应用层视图（字段名与 Excel 一致）")
        lines.append(f"DROP VIEW IF EXISTS v_{key};")
        lines.append(f"CREATE VIEW v_{key} AS SELECT\n{sel}\nFROM {raw};")
        lines.append("")
        views.append(key)

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"✓ 生成 {OUT.name}：{len(views)} 个视图 → {', '.join('v_'+k for k in views)}")


if __name__ == "__main__":
    main()
