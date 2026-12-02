"""内置 AI 指挥官。

不是死板的「全员冲上去」：弓手会集火、退到射程边缘；盾卫压线；
骑兵绕后偷弓手；炮仗兵找投石车；第 2 关会射火药桶炸桥，第 4 关会砸木栅。
"""
from __future__ import annotations

import math
from typing import List, Optional

from .base import Commander, move, attack, hold, aim, detonate, push, free
from ..units import spec

PRIORITY = {
    "catapult": 0,
    "bomber": 1,
    "archer": 2,
    "hammer": 3,
    "giant": 4,
    "shield": 5,
    "spear": 6,
    "cavalry": 7,
    "militia": 8,
    "boss": 1,
}


def _d(a, b) -> float:
    return math.hypot(a.x - b.x, a.z - b.z)


class Tactician(Commander):
    """通用战术家。"""

    def __init__(self, name="战术家", aggression=0.55, kite=True, use_items=True,
                 hold_line=False):
        self.name = name
        self.aggression = aggression
        self.kite = kite
        self.use_items = use_items
        self.hold_line = hold_line
        self.start = {}
        self.team = 0

    # ---------- 工具 ----------
    def on_start(self, game):
        self.start = {u.id: (u.x, u.z) for u in game.units if u.team == self.team}

    def _boss(self, game):
        return game.boss

    def _foes(self, game):
        return [u for u in game.units if u.team != self.team]

    def _by_priority(self, foes, max_d=999.0, origin=None):
        best, best_score = None, 1e18
        for e in foes:
            d = 0.0
            if origin is not None:
                d = math.hypot(e.x - origin[0], e.z - origin[1])
            if d > max_d:
                continue
            score = PRIORITY.get(e.kind, 9) * 1000.0 + d
            if score < best_score:
                best, best_score = e, score
        return best

    # ---------- 主循环 ----------
    def on_tick(self, game):
        orders = {}
        foes = self._foes(game)
        allies = [u for u in game.units if u.team == self.team and u.alive]
        if not foes:
            return orders
        boss = game.boss
        for u in allies:
            if u.kind == "hero":
                orders[u.id] = hold(u)
                continue
            if u.kind == "catapult":
                continue
            if u.kind == "archer":
                self._archer(game, u, foes, orders, boss)
            elif u.kind == "bomber":
                self._bomber(game, u, foes, orders)
            elif u.kind == "cavalry":
                self._melee(game, u, foes, orders, aggressive=True)
            else:
                self._melee(game, u, foes, orders, boss=boss)
        # 桥的战术要放在最后：会覆盖弓手的普通指令
        self._bridge_tactic(game, allies, orders)
        return orders

    # ---------- 各兵种 ----------
    def _archer(self, game, u, foes, orders, boss):
        # 射程内优先点高价值目标
        in_range = [(e, math.hypot(e.x - u.x, e.z - u.z)) for e in foes]
        in_range = [(e, d) for e, d in in_range if d <= 26.0]
        target = None
        if in_range:
            in_range.sort(key=lambda t: (PRIORITY.get(t[0].kind, 9), t[1]))
            target = in_range[0][0]
        if target is None:
            target = min(foes, key=lambda e: math.hypot(e.x - u.x, e.z - u.z))
        if target is None:
            return
        d = math.hypot(target.x - u.x, target.z - u.z)
        # 被贴身：退
        if self.kite and d < 7.0:
            dx, dz = u.x - target.x, u.z - target.z
            n = math.hypot(dx, dz) or 1.0
            nx, nz = u.x + dx / n * 5.0, u.z + dz / n * 5.0
            if game.walkable(nx, nz):
                orders[u.id] = move(u, nx, nz)
                return
        if d <= 25.0:
            orders[u.id] = aim(u, target.x, target.z)
        else:
            orders[u.id] = move(u, target.x - 0.0, target.z - 0.0)

    def _bomber(self, game, u, foes, orders):
        target = self._by_priority(foes, 60.0, (u.x, u.z))
        if target is None:
            return
        d = math.hypot(target.x - u.x, target.z - u.z)
        if d <= 1.6:
            orders[u.id] = detonate(u)
        else:
            orders[u.id] = move(u, target.x, target.z)

    def _melee(self, game, u, foes, orders, boss=None, aggressive=False):
        # 木栅挡路：先砸栅
        fence = self._blocking_fence(game, u, foes)
        if fence is not None:
            if math.hypot(fence.x - u.x, fence.z - u.z) <= 2.4:
                orders[u.id] = attack(u, fence.id)
            else:
                orders[u.id] = move(u, fence.x, fence.z)
            return
        reachable = [e for e in foes if abs(game.height_at(e.x, e.z) - game.height_at(u.x, u.z)) < 1.0]
        pool = reachable if reachable else foes
        if aggressive:
            # 骑兵：优先偷弓手/炮台
            target = min(pool, key=lambda e: PRIORITY.get(e.kind, 9) * 100 + math.hypot(e.x - u.x, e.z - u.z))
        else:
            target = min(pool, key=lambda e: math.hypot(e.x - u.x, e.z - u.z))
        if boss is not None and pool and boss["hp"] > 0:
            bd = math.hypot(boss["x"] - u.x, boss["z"] - u.z)
            target = min(pool, key=lambda e: math.hypot(e.x - u.x, e.z - u.z))
            if bd < 14 and u.kind in ("hammer", "giant", "shield", "spear", "militia"):
                cd = boss.get("charge_dir") or [0.0, -1.0]
                side = 1.0 if (u.id % 2) else -1.0
                px = boss["x"] - cd[0] * 3.2 + (-cd[1]) * 3.2 * side
                pz = boss["z"] - cd[1] * 3.2 + (cd[0]) * 3.2 * side
                if math.hypot(px - u.x, pz - u.z) > 2.5:
                    orders[u.id] = move(u, px, pz)
                else:
                    orders[u.id] = attack(u, boss["id"])
                return
        if target is None:
            return
        d = math.hypot(target.x - u.x, target.z - u.z)
        if self.hold_line and u.kind in ("shield", "spear") and not aggressive:
            sx, sz = self.start.get(u.id, (u.x, u.z))
            if math.hypot(u.x - sx, u.z - sz) > 6.0 and d > 4.0:
                orders[u.id] = move(u, sx, sz)
                return
        if d <= 8.0:
            orders[u.id] = attack(u, target.id)
        else:
            orders[u.id] = move(u, target.x, target.z)

    def _blocking_fence(self, game, u, foes):
        if not self.use_items:
            return None
        for it in game.items:
            if it.kind != "fence" or it.hp <= 0:
                continue
            if abs(it.z - u.z) > 5.5:
                continue
            if abs(it.x - u.x) > 5.5:
                continue
            # 栅栏后面有敌人
            behind = [e for e in foes if (e.z - it.z) * (u.z - it.z) < 0]
            if behind:
                return it
        return None

    def _bridge_tactic(self, game, allies, orders):
        """第 2 关：弓手射桥上的火药桶，把桥炸掉。"""
        if not self.use_items:
            return False
        terrain = game.terrain
        if not terrain.bridges or all(b.get("broken") for b in terrain.bridges):
            return False
        barrels = [i for i in game.items if i.kind == "barrel" and i.hp > 0]
        if not barrels:
            return False
        bridge = next((b for b in terrain.bridges if not b.get("broken")), None)
        if bridge is None:
            return False
        r = bridge["rect"]
        on_bridge = [u for u in game.units if u.team == self.team and False]
        enemies_on = [u for u in game.units if u.team != self.team
                      and r[0] <= u.x <= r[2] and r[1] <= u.z <= r[3]]
        if len(enemies_on) < 3:
            return False
        for u in allies:
            if u.kind != "archer":
                continue
            for b in barrels:
                if math.hypot(u.x - b.x, u.z - b.z) <= 27.0:
                    orders[u.id] = aim(u, b.x, b.z)
                    break
        return True


class Ironwall(Tactician):
    """铁壁：盾卫压住阵线，弓手在后面点名，先守后推。"""

    def __init__(self):
        super().__init__(name="铁壁", aggression=0.35, kite=True, hold_line=True)


class Gale(Tactician):
    """疾风：骑兵绕后，炮仗兵找炮台，全线压上。"""

    def __init__(self):
        super().__init__(name="疾风", aggression=0.9, kite=False, hold_line=False)


class Hawkeye(Tactician):
    """神射：弓手优先集火，近战只负责挡住。"""

    def __init__(self):
        super().__init__(name="神射", aggression=0.45, kite=True, hold_line=True)

    def _melee(self, game, u, foes, orders, boss=None, aggressive=False):
        # 近战站在弓手前面一点，别追太远
        target = min(foes, key=lambda e: math.hypot(e.x - u.x, e.z - u.z))
        d = math.hypot(target.x - u.x, target.z - u.z)
        sx, sz = self.start.get(u.id, (u.x, u.z))
        if d < 7.0:
            orders[u.id] = attack(u, target.id)
        elif math.hypot(u.x - sx, u.z - sz) > 9.0:
            orders[u.id] = move(u, sx, sz)
        else:
            orders[u.id] = hold(u)


class Quartermaster(Tactician):
    """军需官：稳扎稳打，什么都用一点。"""

    def __init__(self):
        super().__init__(name="军需官", aggression=0.55, kite=True, hold_line=False)


BUILTIN = {
    "ironwall": Ironwall,
    "gale": Gale,
    "hawkeye": Hawkeye,
    "quartermaster": Quartermaster,
}

BUILTIN_NAMES = {"ironwall": "铁壁", "gale": "疾风", "hawkeye": "神射",
                 "quartermaster": "军需官"}


def get_builtin(key: str) -> Commander:
    key = (key or "").lower()
    if key in BUILTIN:
        return BUILTIN[key]()
    for k, cls in BUILTIN.items():
        if key == BUILTIN_NAMES[k]:
            return cls()
    raise KeyError(f"没有这个内置 AI：{key}（可选：{', '.join(BUILTIN)}）")
