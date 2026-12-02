"""计分。参考《纸上谈兵》：过关以后比谁花得少。"""
from __future__ import annotations

import math


def level_score(cost: int, par: int, win: bool) -> float:
    if not win:
        return 0.0
    if cost <= 0:
        return 100.0
    if par <= 0:
        return 100.0
    s = 100.0 - 25.0 * math.log2(cost / par)
    return round(max(20.0, s), 1)


def grade(score: float) -> str:
    if score >= 110:
        return "S"
    if score >= 95:
        return "A"
    if score >= 80:
        return "B"
    if score >= 60:
        return "C"
    if score > 0:
        return "D"
    return "F"


def duel_points(result: dict) -> float:
    """1v1：胜 1、平 0.5、负 0。"""
    return {"win": 1.0, "draw": 0.5, "lose": 0.0}.get(result.get("status"), 0.0)
