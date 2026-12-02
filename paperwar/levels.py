"""五关 + 1v1 樱丘的地图与敌军配置。

坐标：x 向右，z 朝敌人（上），单位米。所有内容都是公开的、确定的。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

from .terrain import Terrain


@dataclass
class Level:
    id: str
    index: int
    name: str
    subtitle: str
    budget: int
    limit: int
    time_limit: float
    par: int
    terrain: Terrain
    enemies: List[dict] = field(default_factory=list)
    items: List[dict] = field(default_factory=list)
    heroes: List[dict] = field(default_factory=list)
    objective: dict = field(default_factory=lambda: {"type": "eliminate"})
    tip: str = ""
    mode: str = "level"
    collapse_bridges: bool = False

    def to_meta(self) -> dict:
        return {
            "id": self.id,
            "index": self.index,
            "name": self.name,
            "subtitle": self.subtitle,
            "budget": self.budget,
            "limit": self.limit,
            "time_limit": self.time_limit,
            "par": self.par,
            "tip": self.tip,
            "objective": self.objective,
            "mode": self.mode,
            "terrain": self.terrain.to_dict(),
            "enemy_count": len(self.enemies),
            "enemy_cost": sum(_cost(e["kind"]) for e in self.enemies),
        }


def _cost(kind: str) -> int:
    from .units import spec
    try:
        return spec(kind).cost
    except KeyError:
        return 0


def block(kind: str, cols: int, rows: int, x0: float, x1: float,
          z0: float, z1: float, **kw) -> List[dict]:
    out = []
    for r in range(rows):
        for c in range(cols):
            x = x0 + (x1 - x0) * (c / (cols - 1) if cols > 1 else 0.5)
            z = z0 + (z1 - z0) * (r / (rows - 1) if rows > 1 else 0.5)
            d = {"kind": kind, "x": round(x, 2), "z": round(z, 2)}
            d.update(kw)
            out.append(d)
    return out


def ring_walls(cx: float, cz: float, radius: float, n: int = 30,
               thick: float = 0.35, h: float = 1.5, kind: str = "stone") -> List[dict]:
    walls = []
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = 2 * math.pi * (i + 1) / n
        walls.append({
            "a": (round(cx + radius * math.cos(a0), 2), round(cz + radius * math.sin(a0), 2)),
            "b": (round(cx + radius * math.cos(a1), 2), round(cz + radius * math.sin(a1), 2)),
            "h": h, "thick": thick, "kind": kind,
        })
    return walls


def tree_grove(x0: float, x1: float, z0: float, z1: float, step: float = 3.2) -> List[dict]:
    out = []
    i = j = 0
    z = z0
    while z <= z1 + 1e-6:
        x = x0
        while x <= x1 + 1e-6:
            jx = ((i * 7 + j * 13) % 5 - 2) * 0.22
            jz = ((i * 11 + j * 5) % 5 - 2) * 0.22
            out.append({"kind": "tree", "x": round(x + jx, 2), "z": round(z + jz, 2),
                        "r": 0.75, "blocks_arrows": True})
            x += step
            i += 1
        z += step
        j += 1
    return out


# --------------------------------------------------------------------------
# 第 1 关 草甸迎击
# --------------------------------------------------------------------------
def level1() -> Level:
    terrain = Terrain(
        name="山间草甸",
        bounds=(-30, -8, 30, 58),
        zones=[{"kind": "mud", "rect": (-15.0, 15.5, 15.0, 24.0)}],
        obstacles=tree_grove(-28.0, -17.0, 20.0, 44.0, 3.4),
        deploy=[(-22.0, 0.0, 22.0, 12.0)],
        ground_color="#4a6b46",
    )
    enemies = []
    enemies += block("cavalry", 5, 2, -12.0, 12.0, 37.0, 41.0)
    enemies += block("militia", 5, 4, -8.2, 8.2, 44.0, 46.2)
    enemies += block("archer", 5, 1, -7.5, 7.5, 48.5, 48.5)
    return Level(
        id="L1", index=1, name="草甸迎击", subtitle="山间草甸 · 平地",
        budget=700, limit=60, time_limit=90, par=335,
        terrain=terrain, enemies=enemies, objective={"type": "eliminate"},
        tip="敌军骑兵会冲过泥塘，泥里速度只剩四成。树林挡箭挡马，可以借来卡骑兵。",
    )


# --------------------------------------------------------------------------
# 第 2 关 断龙桥
# --------------------------------------------------------------------------
def level2() -> Level:
    terrain = Terrain(
        name="红岩峡谷",
        bounds=(-30, -8, 50, 72),
        ground=[(-30.0, -8.0, 50.0, 19.0), (-30.0, 41.0, 50.0, 72.0)],
        voids=[(-30.0, 19.0, 50.0, 41.0)],
        deploy=[(-14.0, 0.0, 20.0, 16.5), (-1.5, 17.0, 1.5, 21.5)],
        ground_color="#6b4a3a",
    )
    terrain.bridges.append({"rect": (-4.0, 19.0, 4.0, 41.0), "broken": False,
                            "name": "桥", "collapse_at": None})
    items = [
        {"kind": "flag", "x": 1.0, "z": 5.5, "hp": 300, "name": "军旗"},
        {"kind": "barrel", "x": -3.4, "z": 31.0, "name": "火药桶"},
        {"kind": "barrel", "x": 3.4, "z": 29.0, "name": "火药桶"},
        {"kind": "barrel", "x": -3.4, "z": 27.0, "name": "火药桶"},
    ]
    route = [(0.0, 22.0), (0.0, 17.0), (1.0, 8.0)]
    enemies = []
    enemies += block("shield", 4, 4, -2.4, 2.4, 42.0, 62.0, route=route)
    enemies += block("hammer", 2, 2, -2.0, 2.0, 47.5, 49.0, route=route)
    enemies += block("militia", 4, 6, -2.6, 2.6, 52.0, 64.0, route=route)
    enemies += block("bomber", 2, 1, -1.2, 1.2, 45.5, 45.5, route=route)
    return Level(
        id="L2", index=2, name="断龙桥", subtitle="红岩峡谷 · 窄桥",
        budget=600, limit=40, time_limit=150, par=280,
        terrain=terrain, enemies=enemies, items=items,
        objective={"type": "eliminate_flag"}, collapse_bridges=True,
        tip="桥中段挂着三只火药桶：射中任何一只，桥就塌，桥上的人全掉下去。军旗只有 300 血。",
    )


# --------------------------------------------------------------------------
# 第 3 关 拔炮台
# --------------------------------------------------------------------------
def level3() -> Level:
    walls = [
        # 城墙：留出三个口子 —— 正面大坡道、西侧碎石坡、东侧窄路
        {"a": (-36.0, 40.0), "b": (-30.0, 40.0), "h": 4.0, "thick": 0.5, "kind": "wall"},
        {"a": (-24.0, 40.0), "b": (-8.0, 40.0), "h": 4.0, "thick": 0.5, "kind": "wall"},
        {"a": (8.0, 40.0), "b": (24.0, 40.0), "h": 4.0, "thick": 0.5, "kind": "wall"},
        {"a": (28.0, 40.0), "b": (36.0, 40.0), "h": 4.0, "thick": 0.5, "kind": "wall"},
        {"a": (-36.0, 39.4), "b": (-36.0, 78.0), "h": 4.0, "thick": 0.4, "kind": "wall"},
        {"a": (36.0, 39.4), "b": (36.0, 78.0), "h": 4.0, "thick": 0.4, "kind": "wall"},
    ]
    infantry = ("militia", "shield", "spear", "archer", "hammer", "bomber", "giant")
    terrain = Terrain(
        name="古垣高台",
        bounds=(-40, -8, 40, 78),
        platforms=[{"rect": (-36.0, 40.0, 36.0, 78.0), "h": 4.0, "name": "台地"}],
        ramps=[{"rect": (-8.0, 36.0, 8.0, 44.0), "h0": 0.0, "h1": 4.0,
                "axis": "z", "name": "大坡道"},
               {"rect": (-30.0, 34.0, -24.0, 42.0), "h0": 0.0, "h1": 4.0,
                "axis": "z", "name": "碎石坡", "kinds": infantry},
               {"rect": (24.0, 34.0, 28.0, 42.0), "h0": 0.0, "h1": 4.0,
                "axis": "z", "name": "东侧小路"}],
        walls=walls,
        obstacles=tree_grove(16.0, 30.0, 12.0, 26.0, 4.0),
        deploy=[(-30.0, 0.0, 30.0, 10.0)],
        links=[{"a": (0.0, 33.0), "b": (0.0, 46.0), "ha": 0.0, "hb": 4.0},
               {"a": (-27.0, 32.0), "b": (-27.0, 44.0), "ha": 0.0, "hb": 4.0,
                "kinds": infantry},
               {"a": (26.0, 32.0), "b": (26.0, 44.0), "ha": 0.0, "hb": 4.0}],
        ground_color="#6a6152",
    )
    items = []
    enemies = []
    enemies += [{"kind": "catapult", "x": -12.0, "z": 55.0, "stance": "hold", "tag": "炮台"},
                {"kind": "catapult", "x": 12.0, "z": 55.0, "stance": "hold", "tag": "炮台"}]
    enemies += block("archer", 2, 1, -8.0, 8.0, 41.5, 41.5, stance="hold",
                     squad="墙头", sortie=True, tag="墙头")
    enemies += block("shield", 2, 1, -3.0, 3.0, 42.5, 42.5, stance="hold",
                     squad="坡顶", sortie=True)
    enemies += block("spear", 2, 1, -3.0, 3.0, 45.0, 45.0, stance="hold",
                     squad="坡顶", sortie=True)
    return Level(
        id="L3", index=3, name="拔炮台", subtitle="古垣 · 高台",
        budget=600, limit=60, time_limit=120, par=420,
        terrain=terrain, enemies=enemies, items=items,
        objective={"type": "eliminate"},
        tip="三条路上台地：正面大坡道谁都能走；西侧塌墙的碎石坡只有步兵爬得上；东侧窄路马能上。投石车会砸你最密的一团，石头不分敌我。",
    )


# --------------------------------------------------------------------------
# 第 4 关 一线天
# --------------------------------------------------------------------------
def level4() -> Level:
    terrain = Terrain(
        name="冰原峡谷",
        bounds=(-16, -8, 16, 88),
        ground=[(-5.0, -8.0, 5.0, 88.0)],
        platforms=[{"rect": (-16.0, 10.0, -6.2, 80.0), "h": 5.0, "name": "北崖顶"},
                   {"rect": (6.2, 10.0, 16.0, 80.0), "h": 5.0, "name": "南崖顶"}],
        zones=[{"kind": "ice", "rect": (-5.0, 8.0, 5.0, 84.0)}],
        walls=[{"a": (-5.0, 0.0), "b": (-5.0, 88.0), "h": 5.0, "thick": 0.4, "kind": "cliff"},
               {"a": (5.0, 0.0), "b": (5.0, 88.0), "h": 5.0, "thick": 0.4, "kind": "cliff"}],
        deploy=[(-4.0, 0.0, 4.0, 11.0), (6.2, 0.0, 14.0, 24.0), (-14.0, 0.0, -6.2, 24.0)],
        ground_color="#8fa8b8",
    )
    items = [
        {"kind": "fence", "x": 0.0, "z": 49.8, "hp": 300, "rect": (-5.0, 49.4, 5.0, 50.2),
         "name": "路障甲"},
        {"kind": "fence", "x": 0.0, "z": 73.0, "hp": 300, "rect": (-5.0, 72.6, 5.0, 73.4),
         "name": "路障乙"},
        {"kind": "snowball", "x": 9.0, "z": 16.0, "dirx": 0.0, "dirz": 1.0, "name": "雪球"},
        {"kind": "snowball", "x": 9.0, "z": 34.0, "dirx": 0.0, "dirz": 1.0, "name": "雪球"},
        {"kind": "snowball", "x": -9.0, "z": 24.0, "dirx": 0.0, "dirz": 1.0, "name": "雪球"},
        {"kind": "snowball", "x": -9.0, "z": 42.0, "dirx": 0.0, "dirz": 1.0, "name": "雪球"},
    ]
    enemies = []
    enemies += block("cavalry", 2, 1, -1.5, 1.5, 27.0, 27.0)
    enemies += block("militia", 2, 1, -2.4, 2.4, 33.0, 33.0)
    enemies += block("shield", 3, 2, -3.0, 3.0, 46.5, 47.5, stance="hold",
                     squad="路障甲", sortie=True)
    enemies += block("spear", 2, 1, -2.0, 2.0, 49.0, 49.0, stance="hold",
                     squad="路障甲", sortie=True)
    enemies += block("shield", 4, 2, -3.4, 3.4, 66.5, 67.5, stance="hold",
                     squad="路障乙", sortie=True)
    enemies += block("hammer", 1, 1, -1.0, 1.0, 68.5, 68.5, stance="hold",
                     squad="路障乙", sortie=True)
    enemies += block("spear", 2, 1, -2.0, 2.0, 70.0, 70.0, stance="hold",
                     squad="路障乙", sortie=True)
    enemies += block("bomber", 1, 1, 0.0, 0.0, 72.0, 72.0, stance="hold",
                     squad="路障乙", sortie=True)
    enemies += block("archer", 2, 1, -9.0, -8.0, 42.0, 42.0, stance="hold",
                     tag="崖顶弓手")
    enemies += block("archer", 2, 1, 8.0, 9.0, 42.0, 42.0, stance="hold",
                     tag="崖顶弓手")
    return Level(
        id="L4", index=4, name="一线天", subtitle="冰原峡谷 · 冰道",
        budget=520, limit=30, time_limit=150, par=360,
        terrain=terrain, enemies=enemies, items=items,
        heroes=[{"x": 0.0, "z": 2.0, "tag": "主帅"}],
        objective={"type": "hero"},
        tip="冰面很滑，站不住会往下溜。木栅能砸开，雪球也能撞碎它。主帅不会打架，别让他挨打。",
    )


# --------------------------------------------------------------------------
# 第 5 关 镇山兽
# --------------------------------------------------------------------------
def level5() -> Level:
    terrain = Terrain(
        name="石阵荒原",
        bounds=(-36, -6, 36, 66),
        circles=[(0.0, 28.0, 31.5)],
        walls=ring_walls(0.0, 28.0, 31.5, 30, 0.35, 1.5, "lowwall"),
        obstacles=[
            {"kind": "stone", "x": 0.0, "z": 42.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
            {"kind": "stone", "x": -12.0, "z": 35.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
            {"kind": "stone", "x": 12.0, "z": 35.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
            {"kind": "stone", "x": -12.0, "z": 20.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
            {"kind": "stone", "x": 12.0, "z": 20.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
            {"kind": "stone", "x": 0.0, "z": 13.0, "r": 1.2, "breakable": True, "blocks_arrows": True},
        ],
        deploy=[(-7.0, 1.0, 7.0, 9.0), (-13.0, 4.0, 13.0, 9.0), (-16.0, 7.0, 16.0, 9.0)],
        ground_color="#7a6a55",
    )
    enemies = [{"kind": "boss", "x": 0.0, "z": 25.0, "tag": "镇山兽"}]
    enemies += block("shield", 3, 2, -5.4, 5.4, 19.0, 23.0, stance="hold",
                     squad="盾阵", sortie=True, tag="护卫")
    enemies += block("archer", 2, 1, -3.0, 3.0, 30.0, 30.0, stance="hold",
                     squad="弓手", sortie=True, tag="护卫")
    enemies += block("cavalry", 4, 1, -9.0, 9.0, 45.0, 45.0, tag="游骑")
    return Level(
        id="L5", index=5, name="镇山兽", subtitle="石阵荒原 · 台地",
        budget=650, limit=60, time_limit=150, par=380,
        terrain=terrain, enemies=enemies, objective={"type": "boss"},
        tip="镇山兽每 6 秒朝离它最远的人冲一次，撞上立石会晕 4 秒、晕着挨打更疼。正面打它伤害减半。",
    )


# --------------------------------------------------------------------------
# 1v1 樱丘
# --------------------------------------------------------------------------
def sakura_duel() -> Level:
    terrain = Terrain(
        name="樱丘",
        bounds=(-32, -12, 32, 76),
        obstacles=tree_grove(-30.0, -20.0, 44.0, 62.0, 3.0)
        + tree_grove(20.0, 30.0, 44.0, 62.0, 3.0),
        walls=[{"a": (-18.0, 30.0), "b": (-8.0, 30.0), "h": 1.2, "thick": 0.4, "kind": "lowwall"},
               {"a": (8.0, 30.0), "b": (18.0, 30.0), "h": 1.2, "thick": 0.4, "kind": "lowwall"}],
        deploy=[(-16.0, 0.0, 16.0, 11.0)],
        score_zone={"kind": "circle", "x": 0.0, "z": 32.0, "r": 9.0},
        ground_color="#6f7f4a",
    )
    return Level(
        id="D1", index=0, name="樱丘", subtitle="1v1 · 抢山头",
        budget=1000, limit=70, time_limit=90, par=1000,
        terrain=terrain, enemies=[], objective={"type": "duel"}, mode="duel",
        tip="时间到还没分出胜负，就比谁在山头（丘顶计分圈）里的兵更值钱。",
    )


ALL_LEVELS = [level1(), level2(), level3(), level4(), level5()]
LEVEL_BY_ID = {lv.id: lv for lv in ALL_LEVELS}
DUEL_LEVEL = sakura_duel()


def get_level(key) -> Level:
    if isinstance(key, Level):
        return key
    s = str(key).strip()
    if s in LEVEL_BY_ID:
        return LEVEL_BY_ID[s]
    if s.startswith("L") or s.startswith("l"):
        s = s[1:]
    if s.isdigit():
        i = int(s)
        for lv in ALL_LEVELS:
            if lv.index == i:
                return lv
    if s.lower() in ("duel", "d1", "樱丘"):
        return DUEL_LEVEL
    raise KeyError(f"没有这一关：{key}")

