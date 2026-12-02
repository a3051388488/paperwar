#!/usr/bin/env python3
"""纸上谈兵 · Python 版

直接运行就打开浏览器玩：

    python play.py

其它用法：

    python play.py --port 8765       指定端口
    python play.py --no-browser      只开服务，不自动开浏览器
    python play.py --levels          命令行跑一遍五关（自动布阵）
"""
from __future__ import annotations

import argparse
import sys


def run_levels():
    from paperwar.agents import get_builtin
    from paperwar.battle import run_level, summarize_row
    from paperwar.deployment import auto_deploy, total_cost, validate
    from paperwar.levels import ALL_LEVELS

    print("自动布阵 + 内置 AI 指挥官，跑一遍五关：\n")
    total = 0.0
    passed = 0
    for lv in ALL_LEVELS:
        units = auto_deploy(lv)
        errs = validate(lv, units)
        if errs:
            print(f"第 {lv.index} 关布阵不合法：{errs}")
            continue
        res = run_level(lv, units, get_builtin("quartermaster"))["result"]
        print(summarize_row(res))
        total += res["score"]
        passed += 1 if res["win"] else 0
    print(f"\n闯关分 {total / 5:.1f}   过关 {passed} / 5")


def main(argv=None):
    ap = argparse.ArgumentParser(description="纸上谈兵 · Python 版")
    ap.add_argument("--port", type=int, default=0, help="服务端口（默认自动找 8765 起）")
    ap.add_argument("--no-browser", action="store_true", help="不要自动打开浏览器")
    ap.add_argument("--levels", action="store_true", help="命令行跑一遍五关")
    args = ap.parse_args(argv)

    if args.levels:
        run_levels()
        return 0

    from paperwar.web import main as web_main
    web_main(args.port, not args.no_browser)
    return 0


if __name__ == "__main__":
    sys.exit(main())
