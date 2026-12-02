"""地形：地面、深谷、台地、坡道、泥塘、冰面、墙、树、布阵区。

坐标系：x 向右，z 朝敌人（上），单位米。所有关卡共用这一套结构，
渲染端拿到 to_dict() 的结果自己画。
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence, Tuple

EPS = 1e-9


def _rect_contains(r: Sequence[float], x: float, z: float) -> bool:
    return r[0] - EPS <= x <= r[2] + EPS and r[1] - EPS <= z <= r[3] + EPS


def _point_seg_dist2(px, pz, ax, az, bx, bz) -> float:
    dx, dz = bx - ax, bz - az
    l2 = dx * dx + dz * dz
    if l2 < 1e-12:
        return (px - ax) ** 2 + (pz - az) ** 2
    t = ((px - ax) * dx + (pz - az) * dz) / l2
    t = max(0.0, min(1.0, t))
    qx, qz = ax + t * dx, az + t * dz
    return (px - qx) ** 2 + (pz - qz) ** 2


def _segments_cross(ax, az, bx, bz, cx, cz, dx, dz) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    p, q, r, s = (ax, az), (bx, bz), (cx, cz), (dx, dz)
    o1, o2 = orient(p, q, r), orient(p, q, s)
    o3, o4 = orient(r, s, p), orient(r, s, q)
    return (o1 * o2 < 0) and (o3 * o4 < 0)


class Terrain:
    """一块战场。可原地修改（桥断、木栅碎）。"""

    def __init__(self, name: str = "战场", bounds=(-40, -10, 40, 90),
                 ground: Optional[Iterable] = None,
                 circles: Optional[Iterable] = None,
                 voids: Optional[Iterable] = None,
                 platforms: Optional[Iterable] = None,
                 ramps: Optional[Iterable] = None,
                 zones: Optional[Iterable] = None,
                 walls: Optional[Iterable] = None,
                 obstacles: Optional[Iterable] = None,
                 deploy: Optional[Iterable] = None,
                 score_zone: Optional[dict] = None,
                 links: Optional[Iterable] = None,
                 water: Optional[dict] = None,
                 ground_color: str = "#3f5d43"):
        self.name = name
        self.bounds = tuple(bounds)
        # ground: [(x0,z0,x1,z1)]，空表示整块 bounds 都是地面
        self.ground: List[Tuple[float, float, float, float]] = [tuple(r) for r in (ground or [])]
        self.circles: List[Tuple[float, float, float]] = [tuple(c) for c in (circles or [])]
        self.voids: List[Tuple[float, float, float, float]] = [tuple(r) for r in (voids or [])]
        # platforms: {"rect":..,"h":4,"name":..}
        self.platforms: List[dict] = [dict(p) for p in (platforms or [])]
        # ramps: {"rect":..,"h0":0,"h1":4,"axis":"z","name":..}
        self.ramps: List[dict] = [dict(r) for r in (ramps or [])]
        # zones: {"kind":"mud"/"ice"/"water","rect":..}
        self.zones: List[dict] = [dict(z) for z in (zones or [])]
        # walls: {"a":(x,z),"b":(x,z),"h":1.6,"kind":"stone","name":..}
        self.walls: List[dict] = [dict(w) for w in (walls or [])]
        # obstacles: {"kind":"tree","x":..,"z":..,"r":0.6,"blocks_arrows":True}
        self.obstacles: List[dict] = [dict(o) for o in (obstacles or [])]
        self.deploy: List[Tuple[float, float, float, float]] = [tuple(r) for r in (deploy or [])]
        self.score_zone = dict(score_zone) if score_zone else None
        # links: {"a":(x,z),"b":(x,z),"ha":0,"hb":4,"kinds":None}
        self.links: List[dict] = [dict(l) for l in (links or [])]
        self.water = dict(water) if water else None  # {"start":20,"end":75,"from":0.0,"to":4.11,"center":(x,z),"edges":{...}}
        self.ground_color = ground_color
        # 运行时状态
        self.bridges: List[dict] = []   # {"rect":..,"broken":False,"name":..}
        self.fences: List[dict] = []    # 由 sim 管理，这里只存静态描述
        self.flags: List[dict] = []

    # ---------- 基本查询 ----------
    def inside_bounds(self, x: float, z: float) -> bool:
        b = self.bounds
        return b[0] <= x <= b[2] and b[1] <= z <= b[3]

    def _base_ground(self, x: float, z: float) -> bool:
        if self.circles:
            for (cx, cz, r) in self.circles:
                if (x - cx) ** 2 + (z - cz) ** 2 <= r * r + EPS:
                    return True
        if self.ground:
            for r in self.ground:
                if _rect_contains(r, x, z):
                    return True
            return False
        return self.inside_bounds(x, z)

    def deck_at(self, x: float, z: float):
        for b in self.bridges:
            if not b["broken"] and _rect_contains(b["rect"], x, z):
                return b
        return None

    def walkable(self, x: float, z: float) -> bool:
        if not self.inside_bounds(x, z):
            return False
        if self.deck_at(x, z):
            return True
        for v in self.voids:
            if _rect_contains(v, x, z):
                return False
        if not self._base_ground(x, z):
            return False
        return True

    def height_at(self, x: float, z: float) -> float:
        for p in self.platforms:
            if _rect_contains(p["rect"], x, z):
                return float(p["h"])
        for r in self.ramps:
            if _rect_contains(r["rect"], x, z):
                return self._ramp_height(r, x, z)
        return 0.0

    def _ramp_height(self, ramp: dict, x: float, z: float) -> float:
        x0, z0, x1, z1 = ramp["rect"]
        h0, h1 = float(ramp["h0"]), float(ramp["h1"])
        if ramp.get("axis", "z") == "z":
            span = max(1e-6, z1 - z0)
            t = (z - z0) / span
        elif ramp.get("axis") == "x":
            span = max(1e-6, x1 - x0)
            t = (x - x0) / span
        else:  # 下坡
            span = max(1e-6, z1 - z0)
            t = 1.0 - (z - z0) / span
        t = max(0.0, min(1.0, t))
        return h0 + (h1 - h0) * t

    def in_zone(self, kind: str, x: float, z: float) -> bool:
        for zn in self.zones:
            if zn["kind"] == kind and _rect_contains(zn["rect"], x, z):
                return True
        return False

    def ramp_blocked(self, x: float, z: float, kind: str) -> bool:
        """这条坡道是不是禁止这个兵种通行（比如碎石坡只有步兵能爬）。"""
        for r in self.ramps:
            kinds = r.get("kinds")
            if kinds and kind not in kinds and _rect_contains(r["rect"], x, z):
                return True
        return False

    def speed_multiplier(self, x: float, z: float) -> float:
        mult = 1.0
        if self.in_zone("mud", x, z):
            mult *= 0.4
        if self.in_zone("ice", x, z):
            mult *= 1.0  # 冰面不减速，但会打滑（sim 里处理）
        return mult

    def _in_water_zone(self, x: float, z: float) -> bool:
        zn = self.water.get("zone") if self.water else None
        if zn:
            return _rect_contains(zn, x, z)
        return True

    def water_level(self, t: float) -> float:
        if not self.water:
            return 0.0
        w = self.water
        t0, t1 = float(w.get("start", 1e9)), float(w.get("end", 1e9))
        if t <= t0:
            return float(w.get("from", 0.0))
        if t >= t1:
            return float(w.get("to", 0.0))
        k = (t - t0) / max(1e-6, t1 - t0)
        return float(w.get("from", 0.0)) + (float(w.get("to", 0.0)) - float(w.get("from", 0.0))) * k

    def deploy_rect_at(self, x: float, z: float):
        for r in self.deploy:
            if _rect_contains(r, x, z):
                return r
        return None

    def in_score_zone(self, x: float, z: float) -> bool:
        zn = self.score_zone
        if not zn:
            return False
        if zn.get("kind") == "circle":
            return (x - zn["x"]) ** 2 + (z - zn["z"]) ** 2 <= zn["r"] ** 2
        return _rect_contains(zn["rect"], x, z)

    # ---------- 碰撞 ----------
    def blocked_point(self, x: float, z: float, radius: float = 0.0) -> bool:
        """静态障碍（墙、树）是否挡住一个圆。"""
        for w in self.walls:
            ax, az = w["a"]
            bx, bz = w["b"]
            if w.get("dead"):
                continue
            pad = float(w.get("thick", 0.0)) + radius
            if _point_seg_dist2(x, z, ax, az, bx, bz) <= pad * pad:
                return True
        for o in self.obstacles:
            if o.get("dead"):
                continue
            rr = float(o["r"]) + radius
            if (x - o["x"]) ** 2 + (z - o["z"]) ** 2 <= rr * rr:
                return True
        return False

    def segment_blocked(self, ax, az, bx, bz, radius: float = 0.0) -> bool:
        """线段是否被墙/树/深谷挡住（给寻路和箭矢用）。"""
        if not self.walkable(bx, bz):
            return True
        n = max(2, int(math.dist((ax, az), (bx, bz)) / 0.8) + 1)
        for i in range(1, n + 1):
            t = i / n
            x = ax + (bx - ax) * t
            z = az + (bz - az) * t
            if not self.walkable(x, z):
                return True
            if self.blocked_point(x, z, radius):
                return True
        return False

    def landing_point(self, x: float, z: float):
        """从高处被推下去时，落点在哪里。返回 (x, z) 或 None（掉出局）。"""
        for v in self.voids:
            if _rect_contains(v, x, z):
                return None
        if not self.inside_bounds(x, z):
            return None
        best = None
        best_d = 1e9
        for r in self.ground:
            cx = max(r[0], min(r[2], x))
            cz = max(r[1], min(r[3], z))
            d = (cx - x) ** 2 + (cz - z) ** 2
            if d < best_d and self.walkable(cx, cz):
                best, best_d = (cx, cz), d
        if self.circles:
            for (cx, cz, rad) in self.circles:
                dx, dz = x - cx, z - cz
                dist = math.hypot(dx, dz)
                if dist < 1e-6:
                    return (cx, cz)
                px = cx + dx / dist * min(dist, rad - 0.6)
                pz = cz + dz / dist * min(dist, rad - 0.6)
                d = (px - x) ** 2 + (pz - z) ** 2
                if d < best_d and self.walkable(px, pz):
                    best, best_d = (px, pz), d
        if best_d <= 16.0:
            return best
        return None

    # ---------- 输出给渲染端 ----------
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "bounds": list(self.bounds),
            "ground": [list(r) for r in self.ground],
            "circles": [list(c) for c in self.circles],
            "voids": [list(v) for v in self.voids],
            "platforms": self.platforms,
            "ramps": self.ramps,
            "zones": self.zones,
            "walls": [{"a": w["a"], "b": w["b"], "h": w.get("h", 1.6),
                       "kind": w.get("kind", "stone"), "name": w.get("name", "")}
                      for w in self.walls],
            "obstacles": self.obstacles,
            "deploy": [list(r) for r in self.deploy],
            "score_zone": self.score_zone,
            "water": self.water,
            "ground_color": self.ground_color,
            "bridges": [{"rect": b["rect"], "name": b.get("name", ""), "broken": b.get("broken", False)}
                        for b in self.bridges],
        }

    def copy(self) -> "Terrain":
        t = Terrain(
            name=self.name, bounds=self.bounds, ground=self.ground, circles=self.circles,
            voids=self.voids, platforms=self.platforms, ramps=self.ramps, zones=self.zones,
            walls=self.walls, obstacles=self.obstacles, deploy=self.deploy,
            score_zone=self.score_zone, links=self.links, water=self.water,
            ground_color=self.ground_color)
        t.bridges = [dict(b) for b in self.bridges]
        t.flags = [dict(f) for f in self.flags]
        t.fences = [dict(f) for f in self.fences]
        return t

    # ---------- 寻路 ----------
    def route(self, sx: float, sz: float, tx: float, tz: float, kind: str = "militia") -> List[Tuple[float, float]]:
        """很轻的寻路：同层就直线；不同层就挑一条最近的、这个兵种走得通的坡道。"""
        hs, ht = self.height_at(sx, sz), self.height_at(tx, tz)
        if abs(hs - ht) < 0.8:
            return [(tx, tz)]
        best = None
        best_cost = 1e18
        for link in self.links:
            kinds = link.get("kinds")
            if kinds and kind not in kinds:
                continue
            ha, hb = float(link["ha"]), float(link["hb"])
            pairs = ((link["a"], link["b"], ha, hb), (link["b"], link["a"], hb, ha))
            for start, end, sh, eh in pairs:
                if abs(sh - hs) < 0.8 and abs(eh - ht) < 0.8:
                    cost = (math.hypot(sx - start[0], sz - start[1])
                            + math.hypot(end[0] - tx, end[1] - tz))
                    if cost < best_cost:
                        best_cost = cost
                        best = [(float(start[0]), float(start[1])),
                                (float(end[0]), float(end[1])), (tx, tz)]
        return best if best is not None else [(tx, tz)]
