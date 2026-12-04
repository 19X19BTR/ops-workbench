#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""签发访问令牌（运维用 CLI）。

用法：
    export WORKBENCH_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")
    python3 bin/issue-token.py --subject 运营-张三 --role analyst --views live,orders --days 7

把输出的 URL 直接发给对方：https://<host>/?t=<token>
撤销方式：换掉 WORKBENCH_SECRET 并重启（所有已发令牌一起失效）。
按人发令牌、到期自动失效，就是这套机制的全部意义。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench import auth  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="签发运营数据工作台访问令牌")
    parser.add_argument("--subject", required=True, help="发给谁，例如 运营-张三")
    parser.add_argument("--role", default="viewer", choices=auth.ROLES, help="角色，默认 viewer")
    parser.add_argument("--views", default="", help="逗号分隔的视图，留空表示全部")
    parser.add_argument("--days", type=int, default=7, help="有效期天数，默认 7")
    parser.add_argument("--host", default="http://127.0.0.1:8765", help="对外访问地址")
    args = parser.parse_args(argv)

    secret = os.environ.get("WORKBENCH_SECRET", "")
    if not secret:
        print("✗ 没有 WORKBENCH_SECRET。先设置：\n"
              '    export WORKBENCH_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")',
              file=sys.stderr)
        return 1

    views = [v.strip() for v in args.views.split(",") if v.strip()]
    try:
        token = auth.issue(secret, args.subject, role=args.role, views=views,
                           ttl_seconds=args.days * 86400)
    except auth.TokenError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1

    print(f"对象：{args.subject}　角色：{args.role}　视图：{','.join(views) or '全部'}　有效期：{args.days} 天")
    print(f"令牌：{token}")
    print(f"链接：{args.host.rstrip('/')}/?t={token}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
