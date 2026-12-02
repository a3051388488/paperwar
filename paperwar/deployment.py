"""布阵校验与自动布阵。"""
from __future__ import annotations

import math
from typing import List

from .units import spec, resolve_kind, BUYABLE


def total_cost(units: List[dict]) -> int:
    total = 0
    for u in units:
        try:
            total += spec(u["kind"]).cost
        except (KeyError, TypeError):
            continue
    return total


def normalize(units: List[dict]) -> List[dict]:
    """统一字段：kind 英文 id、x/z 浮点、stance。"""
    out = []
    for u in units or []:
        kind = resolve_kind(u.get("kind"))
        x = float(u.get("x", 0.0))
        z = float(u.get("z", 0.0))
        stance = "hold" if str(u.get("stance", "")).lower() in ("hold", "原地守", "defend") else "free"
        out.append({
            "kind": kind, "x": x, "z": z, "stance": stance,
            "tag": str(u.get("tag", ""))[:32],
        })
    return out


def validate(level, units: List[dict]) -> List[str]:
    errs: List[str] = []
    if not units:
        errs.append("至少放一个兵")
        return errs
    cost = total_cost(units)
    if cost > level.budget:
        errs.append(f"造价 {cost} 超过预算 {level.budget}")
    if len(units) > level.limit:
        errs.append(f"人数 {len(units)} 超过上限 {level.limit}")
    seen = []
    for i, raw in enumerate(units):
        try:
            kind = resolve_kind(raw.get("kind"))
        except KeyError as exc:
            errs.append(f"第 {i + 1} 个兵：{exc}")
            continue
        s = spec(kind)
        if not s.buyable:
            errs.append(f"第 {i + 1} 个兵：{s.name} 不能买")
        x, z = float(raw.get("x", 0.0)), float(raw.get("z", 0.0))
        if abs(x * 2 - round(x * 2)) > 1e-6 or abs(z * 2 - round(z * 2)) > 1e-6:
            errs.append(f"第 {i + 1} 个兵（{s.name}）坐标必须是 0.5 的整数倍：({x:.2f}, {z:.2f})")
        if level.terrain.deploy_rect_at(x, z) is None:
            errs.append(f"第 {i + 1} 个兵（{s.name}）不在布阵区里：({x:.1f}, {z:.1f})")
        if level.terrain.blocked_point(x, z, s.radius * 0.5):
            errs.append(f"第 {i + 1} 个兵（{s.name}）压在障碍物上")
        for j, (ox, oz, orad) in enumerate(seen):
            if math.hypot(x - ox, z - oz) < s.radius + orad - 0.06:
                errs.append(f"第 {i + 1} 个兵和前面第 {j + 1} 个兵重叠了")
        for h in getattr(level, "heroes", []):
            if math.hypot(x - h["x"], z - h["z"]) < s.radius + 0.9:
                errs.append(f"第 {i + 1} 个兵（{s.name}）压在主帅身上了")
        seen.append((x, z, s.radius))
    return errs


def _army(budget: int) -> List[str]:
    """按预算凑一支均衡的部队。"""
    cycle = ["shield", "archer", "spear", "spear", "archer", "militia",
             "shield", "spear", "archer", "hammer"]
    army: List[str] = ["catapult"] * (2 if budget >= 600 else (1 if budget >= 450 else 0))
    spent = sum(spec(k).cost for k in army)
    i = 0
    while True:
        kind = cycle[i % len(cycle)]
        c = spec(kind).cost
        if spent + c > budget:
            # 换便宜的填空
            for cheap in ("militia", "spear", "shield"):
                if spent + spec(cheap).cost <= budget:
                    kind, c = cheap, spec(cheap).cost
                    break
            else:
                break
        army.append(kind)
        spent += c
        i += 1
        if len(army) > 200:
            break
    return army


def auto_deploy(level) -> List[dict]:
    """一键布阵：近战在前，弓手在后。"""
    rects = [r for r in level.terrain.deploy
             if level.terrain.height_at((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) < 1.0]
    if not rects:
        rects = list(level.terrain.deploy)
    if not rects:
        return []
    x0, z0, x1, z1 = max(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    army = _army(level.budget)[:level.limit]
    prio = {"giant": 0, "shield": 1, "hammer": 2, "spear": 3, "cavalry": 4,
            "archer": 5, "bomber": 6, "militia": 1}
    cats = [k for k in army if k == "catapult"]
    army = sorted([k for k in army if k != "catapult"], key=lambda k: prio.get(k, 9))
    out = []
    step = 1.3
    cols = max(1, min(10, int((x1 - x0 - 0.8) // step) + 1))
    heroes = getattr(level, "heroes", [])

    # 投石车不能动，必须放在后排中间（放边上会超出 45 米射程）
    def _free(x, z, rad, others):
        for o in others:
            if math.hypot(x - o["x"], z - o["z"]) < rad + spec(o["kind"]).radius - 0.05:
                return False
        for h in heroes:
            if math.hypot(x - h["x"], z - h["z"]) < rad + 1.0:
                return False
        return True

    placed_cats = []
    center = (x0 + x1) / 2
    for kind in cats:
        rad = spec(kind).radius
        best = None
        zz = z0 + rad + 0.4
        while zz <= z0 + 6 and best is None:
            for dx in (0, 2.8, -2.8, 5.6, -5.6, 1.4, -1.4):
                xx = center + dx
                if x0 + rad <= xx <= x1 - rad and level.terrain.deploy_rect_at(xx, zz) is not None:
                    if _free(xx, zz, rad, placed_cats):
                        best = (round(xx * 2) / 2, round(zz * 2) / 2)
                        break
            zz += 1.2
        if best is not None:
            placed_cats.append({"kind": kind, "x": best[0], "z": best[1], "stance": "free"})
    out.extend(placed_cats)

    for i, kind in enumerate(army):
        row, col = divmod(i, cols)
        x = (x0 + x1) / 2 - (cols - 1) * step / 2 + col * step
        z = z1 - 0.8 - row * step
        x = round(x * 2) / 2
        z = round(z * 2) / 2
        if z < z0 + 0.9 or x > x1 - 0.2 or x < x0 + 0.2:
            if x < x0 + 0.2:
                continue
            break
        if not _free(x, z, spec(kind).radius, placed_cats):
            continue
        if any(math.hypot(x - h["x"], z - h["z"]) < 2.2 for h in heroes):
            continue
        out.append({"kind": kind, "x": x, "z": z, "stance": "free"})
    # 有主帅的关：留两个盾卫贴身保护
    if heroes:
        h = heroes[0]
        guards = [i for i, u in enumerate(out) if u["kind"] == "shield"][-2:]
        for n, i in enumerate(guards):
            gx = round((h["x"] + (1.3 if n == 0 else -1.3)) * 2) / 2
            gz = round((h["z"] + 0.9) * 2) / 2
            if level.terrain.deploy_rect_at(gx, gz) is not None:
                out[i]["x"], out[i]["z"] = gx, gz
    # 去掉重叠的
    final = []
    for u in out:
        ok = True
        for v in final:
            if math.hypot(u["x"] - v["x"], u["z"] - v["z"]) < spec(u["kind"]).radius + spec(v["kind"]).radius - 0.05:
                ok = False
                break
        if ok:
            final.append(u)
    return final

