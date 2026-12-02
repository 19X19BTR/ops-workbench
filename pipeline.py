#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键流水线：落库 → 质检 → 出日报 → 启动网页。

用法：
    python3 pipeline.py              # 跑完停在日报，不起服务
    python3 pipeline.py --serve      # 跑完直接起网页（SQL 数据源）
    python3 pipeline.py --cron       # 定时任务模式：跑完就退出，日志落 logs/
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SQL = ROOT / "sql"
LOGS = ROOT / "logs"


def step(title: str, args: list[str]) -> int:
    print(f"\n=== {title}")
    r = subprocess.run([sys.executable] + args, cwd=ROOT)
    print(("✓ " if r.returncode == 0 else "✗ ") + title + f"（退出码 {r.returncode}）")
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true", help="完成后启动网页服务")
    ap.add_argument("--cron", action="store_true", help="定时任务模式，日报落 logs/")
    args = ap.parse_args()

    LOGS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d")

    code = step("1/3 落库（Excel → SQLite）", [str(SQL / "etl_to_sqlite.py")])
    if code:
        return code

    code = step("2/3 数据质量体检", [str(SQL / "quality_check.py")])
    if code:
        return code

    out = str(LOGS / f"daily_{stamp}.md") if args.cron else str(SQL / "daily_report.md")
    code = step("3/3 生成经营日报", [str(SQL / "report.py"), "--out", out])
    if code:
        return code

    print(f"\n全部完成。日报：{out}")
    if args.serve:
        print("\n启动网页（SQL 数据源）…")
        subprocess.run([sys.executable, "-c",
                        "import server,sys; "
                        "sys.argv=['server.py','--source','sql','--config','config/config.example.json']; "
                        "raise SystemExit(server.main())"],
                       cwd=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
