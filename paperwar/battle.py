"""把一关打一场：布阵 -> 模拟 -> 结果 + 回放。"""
from __future__ import annotations

from typing import List, Optional

from .deployment import total_cost
from .scoring import level_score
from .sim import World
from .units import spec


def run_level(level, units: List[dict], commander=None, record: bool = True,
              commander_name: str = "只摆阵（默认行为）") -> dict:
    world = World(level, units, commander=commander, record=record)
    world.run()
    result = make_result(level, units, world, commander_name)
    replay = build_replay(level, units, world, result) if record else None
    return {"world": world, "result": result, "replay": replay}


def make_result(level, units: List[dict], world: World, commander_name: str) -> dict:
    cost = total_cost(units)
    win = world.status == "win"
    res = {
        "status": world.status,
        "win": win,
        "reason": world.reason,
        "time": round(world.t, 2),
        "cost": cost,
        "score": level_score(cost, level.par, win),
        "par": level.par,
        "kills": world.stats["kills"],
        "lost": world.stats["lost"],
        "commander": commander_name,
        "commander_error": world.commander_error,
        "commander_ms": round(world.commander_cost_ms, 1),
        "level": level.name,
        "index": level.index,
    }
    return res


def build_replay(level, units: List[dict], world: World, result: dict) -> dict:
    roster = []
    for u in world.units:
        roster.append({
            "id": u.id,
            "team": u.team,
            "kind": u.kind,
            "name": u.spec.name,
            "tag": u.tag,
            "cost": u.spec.cost,
            "hp": int(round(u.max_hp)),
            "x0": round(u.x, 2),
            "z0": round(u.z, 2),
        })
    return {
        "version": 1,
        "mode": level.mode,
        "level": level.to_meta(),
        "units": roster,
        "frames": world.frames,
        "result": result,
        "teams": [{"id": 0, "name": "我方", "color": "#54a6ff"},
                  {"id": 1, "name": "敌军", "color": "#ff6b6b"}],
    }


def summarize_row(result: dict) -> str:
    mark = "过关" if result.get("win") else "没过"
    return (f"第 {result['index']} 关 {result['level']:<6} {mark}  "
            f"造价 {result['cost']:>4}  得分 {result['score']:>5}  "
            f"{result['time']:>6.1f}s  歼敌 {result['kills']}")
