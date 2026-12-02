"""确定性战斗模拟。

50 Hz 物理，每 0.1 秒问一次指挥官。没有随机数：同样的布阵 + 同样的指令，
每次跑出来的结果逐位一致。
"""
from __future__ import annotations

import math
import time
from typing import Dict, Iterable, List, Optional, Tuple

from .terrain import Terrain, _point_seg_dist2
from .units import spec, UnitType

DT = 0.02          # 物理步长
CMD_DT = 0.1       # 指挥回合
MAX_SPEED = 30.0
MAX_KNOCK = 13.0
CORPSE_KEEP = 3.0
# 让守军稍微弱一点，玩家一个人操作才玩得动（改这两个数就能调难度）
ENEMY_HP_SCALE = 0.55
ENEMY_DMG_SCALE = 0.65


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _norm(x, z):
    d = math.hypot(x, z)
    if d < 1e-9:
        return 0.0, 0.0, 0.0
    return x / d, z / d, d


# --------------------------------------------------------------------------
# 指令
# --------------------------------------------------------------------------
def normalize_order(o) -> Optional[tuple]:
    """把指挥官返回的指令统一成内部元组；不合法返回 None。"""
    if isinstance(o, (tuple, list)):
        return tuple(o)
    if not isinstance(o, dict):
        return None
    kind = o.get("order") or o.get("cmd") or o.get("action")
    if kind == "move":
        return ("move", float(o.get("x", 0.0)), float(o.get("z", 0.0)))
    if kind == "move_straight":
        return ("straight", float(o.get("x", 0.0)), float(o.get("z", 0.0)))
    if kind in ("attack", "attack_unit"):
        return ("attack", int(o.get("target") or o.get("id") or 0))
    if kind in ("aim", "shoot"):
        return ("aim", float(o.get("x", 0.0)), float(o.get("z", 0.0)))
    if kind in ("hold", "defend"):
        return ("hold",)
    if kind in ("free", "default"):
        return ("free",)
    if kind == "detonate":
        return ("detonate",)
    if kind == "push":
        return ("push", int(o.get("target") or o.get("item") or 0))
    return None


# --------------------------------------------------------------------------
# 单位
# --------------------------------------------------------------------------
class Unit:
    __slots__ = (
        "id", "team", "kind", "tag", "squad", "sortie", "ai", "stance", "spec",
        "x", "z", "vx", "vz", "facing", "hp", "max_hp", "mass", "radius",
        "down_until", "stun_until", "ready_at", "windup_until", "pending",
        "order", "goal", "route", "route_i", "route_t", "target_cache", "target_t",
        "brace_since", "brace_cd", "charge_cd", "charge_hit",
        "last_hit_by", "last_hit_t", "fuse", "dead", "dead_t", "killed_by",
        "mud_until", "push_item", "push_t", "fall_until",
        "action", "anim", "boss", "route_goal", "hit_flash", "aim_point",
    )

    def __init__(self, uid: int, team: int, kind: str, x: float, z: float,
                 stance: str = "free", tag: str = "", squad: str = "",
                 sortie: bool = False):
        s = spec(kind)
        self.id = uid
        self.team = team
        self.kind = s.kind
        self.tag = tag or ""
        self.squad = squad or ""
        self.sortie = bool(sortie)
        self.ai = "default"
        self.stance = stance or "free"
        self.spec = s
        self.x = float(x)
        self.z = float(z)
        self.vx = 0.0
        self.vz = 0.0
        self.facing = math.pi / 2  # 朝 +z
        self.hp = float(s.hp)
        self.max_hp = float(s.hp)
        self.mass = float(s.mass)
        self.radius = float(s.radius)
        self.down_until = 0.0
        self.stun_until = 0.0
        self.ready_at = 0.0
        self.windup_until = 0.0
        self.pending = 0
        self.order = None
        self.goal = None
        self.route = []
        self.route_i = 0
        self.route_t = -9.0
        self.route_goal = None
        self.target_cache = 0
        self.target_t = -9.0
        self.brace_since = -1.0
        self.brace_cd = 0.0
        self.charge_cd = 0.0
        self.charge_hit = {}
        self.last_hit_by = 0
        self.last_hit_t = -9.0
        self.fuse = None
        self.dead = False
        self.dead_t = 0.0
        self.killed_by = 0
        self.mud_until = 0.0
        self.push_item = 0
        self.push_t = 0.0
        self.fall_until = 0.0
        self.action = "idle"
        self.anim = 0.0
        self.hit_flash = 0.0
        self.aim_point = (x, z)
        self.boss = None
        if s.kind == "boss":
            self.ai = "boss"
            self.boss = {"state": "walk", "t": 0.0, "dir": (0.0, 0.0),
                         "left": 0.0, "charge_cd": 12.0, "dig_until": 0.0,
                         "stun_until": 0.0, "hit": set(), "last_hit": -9.0}
        elif s.kind == "catapult":
            self.ready_at = 5.0

    # ---- 便捷 ----
    @property
    def alive(self) -> bool:
        return not self.dead

    def down(self, t: float) -> bool:
        return self.down_until > t

    def stunned(self, t: float) -> bool:
        return self.stun_until > t

    def max_speed_now(self, t: float, terrain: Terrain) -> float:
        s = self.spec.speed
        if terrain.in_zone("mud", self.x, self.z):
            s *= 0.4
            self.mud_until = t + 4.0
        elif t < self.mud_until:
            s *= 0.4
        return s


class Item:
    __slots__ = ("id", "kind", "x", "z", "hp", "max_hp", "radius", "rect",
                 "broken", "fuse", "vx", "vz", "dirx", "dirz", "rolling",
                 "name", "speed", "hit_cd", "push_t", "goal", "tag")

    def __init__(self, iid: int, kind: str, x: float, z: float, **kw):
        self.id = iid
        self.kind = kind
        self.x = float(x)
        self.z = float(z)
        self.hp = float(kw.get("hp", 1))
        self.max_hp = float(kw.get("hp", 1))
        self.radius = float(kw.get("radius", 0.5))
        self.rect = kw.get("rect")
        self.broken = False
        self.fuse = None
        self.vx = 0.0
        self.vz = 0.0
        self.dirx = float(kw.get("dirx", 0.0))
        self.dirz = float(kw.get("dirz", -1.0))
        self.rolling = False
        self.speed = 0.0
        self.hit_cd = {}
        self.push_t = 0.0
        self.fuse = None
        self.name = kw.get("name", "")
        self.tag = kw.get("tag", "")
        self.goal = kw.get("goal")


class Projectile:
    __slots__ = ("kind", "x", "z", "y", "vx", "vz", "team", "owner", "damage",
                 "t", "life", "target", "sx", "sz", "tx", "tz", "flight", "r")

    def __init__(self, kind, x, z, vx, vz, team, owner, damage=0.0, life=2.0, r=0.35):
        self.kind = kind
        self.x = x
        self.z = z
        self.y = 1.2
        self.vx = vx
        self.vz = vz
        self.team = team
        self.owner = owner
        self.damage = damage
        self.t = 0.0
        self.life = life
        self.r = r


class Effect:
    __slots__ = ("kind", "x", "z", "r", "t", "life", "team")

    def __init__(self, kind, x, z, r=1.0, life=0.5, team=-1):
        self.kind = kind
        self.x = x
        self.z = z
        self.r = r
        self.t = 0.0
        self.life = life
        self.team = team


# --------------------------------------------------------------------------
# 指挥官看到的世界
# --------------------------------------------------------------------------
class UnitView:
    __slots__ = ("id", "team", "kind", "name", "tag", "x", "z", "hp", "max_hp",
                 "speed", "facing", "down", "braced", "cost", "order", "squad",
                 "alive")

    def __init__(self, u: Unit, t: float):
        self.id = u.id
        self.team = u.team
        self.kind = u.kind
        self.name = u.spec.name
        self.tag = u.tag
        self.x = round(u.x, 3)
        self.z = round(u.z, 3)
        self.hp = round(u.hp, 1)
        self.max_hp = u.max_hp
        self.speed = round(math.hypot(u.vx, u.vz), 2)
        self.facing = round(u.facing, 3)
        self.down = u.down_until > t
        self.braced = u.brace_since >= 0
        self.cost = u.spec.cost
        self.order = u.order[0] if u.order else "free"
        self.squad = u.squad
        self.alive = not u.dead


class ItemView:
    __slots__ = ("id", "kind", "x", "z", "hp", "max_hp", "name", "tag", "rolling", "speed")

    def __init__(self, it: Item):
        self.id = it.id
        self.kind = it.kind
        self.x = round(it.x, 3)
        self.z = round(it.z, 3)
        self.hp = round(it.hp, 1)
        self.max_hp = it.max_hp
        self.name = it.name
        self.tag = it.tag
        self.rolling = it.rolling
        self.speed = round(it.speed, 2)


class GameView:
    """给指挥官看的只读快照。"""

    def __init__(self, world: "World"):
        self.t = round(world.t, 2)
        self.tick = world.tick
        self.mode = world.mode
        self.map = world.level.name if world.level else ""
        self.terrain_name = world.terrain.name
        self.units = [UnitView(u, world.t) for u in world.units if not u.dead]
        self.items = [ItemView(i) for i in world.items if not i.broken]
        self.boss = None
        for u in world.units:
            if u.kind == "boss" and not u.dead:
                self.boss = {
                    "id": u.id, "x": round(u.x, 2), "z": round(u.z, 2),
                    "hp": round(u.hp), "max_hp": u.max_hp,
                    "state": u.boss["state"], "stunned": u.boss["state"] == "stun",
                    "charge_in": round(max(0.0, u.boss["charge_cd"]), 2),
                    "charge_dir": list(u.boss["dir"]),
                }
        self.events = list(world.events)
        self.water = world.terrain.water_level(world.t)
        self.score_zone = world.terrain.score_zone
        self.time_left = round(max(0.0, world.time_limit - world.t), 2)
        self.terrain = world.terrain

    def enemies(self, team: int) -> List[UnitView]:
        return [u for u in self.units if u.team != team]

    def allies(self, team: int) -> List[UnitView]:
        return [u for u in self.units if u.team == team]

    def unit(self, uid: int) -> Optional[UnitView]:
        for u in self.units:
            if u.id == uid:
                return u
        return None

    def nearest_enemy(self, x: float, z: float, team: int,
                      kinds: Optional[Iterable[str]] = None) -> Optional[UnitView]:
        best, best_d = None, 1e18
        ks = set(kinds) if kinds else None
        for u in self.units:
            if u.team == team:
                continue
            if ks and u.kind not in ks:
                continue
            d = (u.x - x) ** 2 + (u.z - z) ** 2
            if d < best_d:
                best, best_d = u, d
        return best

    def height_at(self, x: float, z: float) -> float:
        return self.terrain.height_at(x, z)

    def walkable(self, x: float, z: float) -> bool:
        return self.terrain.walkable(x, z)

    def in_score_zone(self, x: float, z: float) -> bool:
        return self.terrain.in_score_zone(x, z)

    def in_deploy(self, x: float, z: float) -> bool:
        return self.terrain.deploy_rect_at(x, z) is not None

    def log(self, *args):
        pass


# --------------------------------------------------------------------------
# 战场
# --------------------------------------------------------------------------
class World:
    def __init__(self, level, deployed: List[dict], commander=None, record: bool = True,
                 enemy_hp_scale: Optional[float] = None,
                 enemy_dmg_scale: Optional[float] = None):
        self.level = level
        self.terrain: Terrain = level.terrain.copy()
        self.mode = level.mode
        self.enemy_hp_scale = ENEMY_HP_SCALE if enemy_hp_scale is None else float(enemy_hp_scale)
        self.enemy_dmg_scale = ENEMY_DMG_SCALE if enemy_dmg_scale is None else float(enemy_dmg_scale)
        self.time_limit = float(level.time_limit)
        self.t = 0.0
        self.tick = 0
        self.next_cmd = 0.0
        self.events: List[list] = []
        self.frames: List[dict] = []
        self.effects: List[Effect] = []
        self.projectiles: List[Projectile] = []
        self.units: List[Unit] = []
        self.items: List[Item] = []
        self.status = "running"
        self.reason = ""
        self.commander = commander
        self.commander_error = ""
        self.commander_cost_ms = 0.0
        self.record = record
        self.frame_t = 0.0
        self.next_id = 1
        self.next_item_id = 100001
        self.stats = {"dealt": 0.0, "lost": 0.0, "kills": 0}
        self.flags: List[Item] = []
        self._wall_grid = self._build_grid()
        self._build(deployed)
        if self.record:
            self.record_frame()

    # ---------------- 初始化 ----------------
    def _build_grid(self):
        cell = 3.0
        grid = {}
        for w in self.terrain.walls:
            ax, az = w["a"]
            bx, bz = w["b"]
            x0, x1 = min(ax, bx) - 1.5, max(ax, bx) + 1.5
            z0, z1 = min(az, bz) - 1.5, max(az, bz) + 1.5
            for cx in range(int(x0 // cell), int(x1 // cell) + 1):
                for cz in range(int(z0 // cell), int(z1 // cell) + 1):
                    grid.setdefault((cx, cz), []).append(("wall", w))
        for o in self.terrain.obstacles:
            cx = int(o["x"] // cell)
            cz = int(o["z"] // cell)
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    grid.setdefault((cx + dx, cz + dz), []).append(("obs", o))
        return (cell, grid)

    def _new_unit(self, team, kind, x, z, **kw) -> Unit:
        u = Unit(self.next_id, team, kind, x, z,
                 stance=kw.get("stance", "free"), tag=kw.get("tag", ""),
                 squad=kw.get("squad", ""), sortie=kw.get("sortie", False))
        self.next_id += 1
        if kw.get("route"):
            u.route = [tuple(p) for p in kw["route"]]
            u.route_i = 0
            u.ai = "march"
        self.units.append(u)
        if team == 1:
            u.hp *= self.enemy_hp_scale
            u.max_hp *= self.enemy_hp_scale
        return u

    def _new_item(self, kind, x, z, **kw) -> Item:
        it = Item(self.next_item_id, kind, x, z, **kw)
        self.next_item_id += 1
        self.items.append(it)
        return it

    def _build(self, deployed: List[dict]):
        # 我方布阵
        for d in deployed:
            kind = d["kind"]
            u = self._new_unit(0, kind, d["x"], d["z"],
                               stance=d.get("stance", "free"), tag=d.get("tag", ""))
            if d.get("stance") == "hold":
                u.ai = "hold"
        # 关卡道具（先放，桥要挂在 terrain 上）
        for it in getattr(self.level, "items", []):
            kind = it["kind"]
            if kind == "bridge":
                self.terrain.bridges.append({
                    "rect": tuple(it["rect"]), "broken": False,
                    "name": it.get("name", "桥"), "collapse_at": it.get("collapse_at"),
                })
                continue
            if kind == "fence":
                obj = self._new_item("fence", it["x"], it["z"], hp=it.get("hp", 300),
                                     rect=tuple(it["rect"]), name=it.get("name", ""),
                                     tag=it.get("tag", ""))
                obj.radius = 0.5
                continue
            if kind == "flag":
                obj = self._new_item("flag", it["x"], it["z"], hp=it.get("hp", 300),
                                     radius=0.9, name=it.get("name", "军旗"),
                                     tag=it.get("tag", "军旗"))
                self.flags.append(obj)
                continue
            if kind == "snowball":
                self._new_item("snowball", it["x"], it["z"], hp=1, radius=1.5,
                               dirx=it.get("dirx", 0.0), dirz=it.get("dirz", -1.0),
                               name=it.get("name", "雪球"), tag=it.get("tag", ""))
                continue
            if kind == "barrel":
                self._new_item("barrel", it["x"], it["z"], hp=40, radius=0.5,
                               name=it.get("name", "火药桶"), tag=it.get("tag", ""))
                continue
            # 其它（立石）由 terrain.obstacles 承担
        # 敌军
        for e in getattr(self.level, "enemies", []):
            u = self._new_unit(1, e["kind"], e["x"], e["z"],
                               stance=e.get("stance", "free"), tag=e.get("tag", ""),
                               squad=e.get("squad", ""), sortie=e.get("sortie", False),
                               route=e.get("route"))
            if e.get("stance") == "hold" and u.ai != "march":
                u.ai = "hold"
            if u.ai == "march" and e.get("route"):
                u.route = [tuple(p) for p in e["route"]]
        # 我方主帅（不花钱）
        for h in getattr(self.level, "heroes", []):
            u = self._new_unit(0, "hero", h["x"], h["z"], tag=h.get("tag", "主帅"))
            u.ai = "hold"
        # 桥面
        self._sync_bridges()

    def _sync_bridges(self):
        pass

    # ---------------- 查询 ----------------
    def unit(self, uid: int) -> Optional[Unit]:
        for u in self.units:
            if u.id == uid:
                return u
        return None

    def item(self, iid: int) -> Optional[Item]:
        for i in self.items:
            if i.id == iid:
                return i
        return None

    def alive_units(self, team: Optional[int] = None) -> List[Unit]:
        return [u for u in self.units if not u.dead and (team is None or u.team == team)]

    def event(self, *args):
        self.events.append(list(args))

    # ---------------- 主循环 ----------------
    def run(self, max_steps: int = 20000) -> str:
        steps = 0
        if self.commander is not None:
            try:
                self.commander.on_start(GameView(self))
            except Exception as exc:  # 指挥官崩溃：退回默认行为
                self.commander_error = f"on_start 出错：{exc}"
                self.commander = None
        while self.status == "running" and steps < max_steps:
            self.step()
            steps += 1
        return self.status

    def step(self):
        if self.next_cmd <= self.t + 1e-9:
            self.run_commander()
            self.next_cmd += CMD_DT
        t = self.t
        for u in self.units:
            if not u.dead:
                self.think(u)
        self.integrate()
        self.update_projectiles()
        self.update_items()
        self.cleanup()
        self.check_objectives()
        self.t += DT
        if self.record:
            self.frame_t += DT
            if self.frame_t >= CMD_DT - 1e-9:
                self.record_frame()
                self.frame_t = 0.0

    # ---------------- 指挥官 ----------------
    def run_commander(self):
        self.tick += 1
        if self.commander is None:
            return
        t0 = time.perf_counter()
        try:
            orders = self.commander.on_tick(GameView(self))
        except Exception as exc:
            self.commander_error = f"on_tick 出错：{exc}"
            self.commander = None
            for u in self.alive_units(0):
                u.order = ("free",)
                u.ai = "default" if u.stance == "free" else "hold"
            return
        self.commander_cost_ms += (time.perf_counter() - t0) * 1000.0
        if not orders:
            return
        if isinstance(orders, dict) and "units" in orders and isinstance(orders["units"], list):
            normalized = {}
            for o in orders["units"]:
                if isinstance(o, dict) and o.get("id") is not None:
                    normalized[int(o["id"])] = normalize_order(o)
            orders = normalized
        for uid, raw in dict(orders).items():
            try:
                uid = int(uid)
            except Exception:
                continue
            u = self.unit(uid)
            if u is None or u.dead or u.team != 0:
                continue
            order = normalize_order(raw)
            if order is None:
                continue
            self.apply_order(u, order)

    def apply_order(self, u: Unit, order: tuple):
        kind = order[0]
        if kind in ("move", "straight"):
            u.order = order
            u.goal = (order[1], order[2])
            if kind == "straight":
                u.route = [(order[1], order[2])]
                u.route_i = 0
                u.route_goal = (order[1], order[2])
            # 注意：不要清空 u.route —— 重复下同一条移动命令时，
            # 清空会让寻路从半路重新开始，部队会在坡道口来回打转。
            u.ai = "order"
        elif kind == "attack":
            target = self.unit(order[1]) or self.item(order[1])
            if target is None:
                return
            u.order = order
            u.ai = "order"
            u.target_cache = order[1]
            u.target_t = self.t
        elif kind == "aim":
            u.order = order
            u.goal = (order[1], order[2])
            u.ai = "aim"
        elif kind == "hold":
            u.order = ("hold",)
            u.goal = (u.x, u.z)
            u.ai = "hold"
        elif kind == "free":
            u.order = ("free",)
            u.ai = "default"
        elif kind == "detonate":
            u.order = ("detonate",)
        elif kind == "push":
            u.order = ("push", order[1])
            u.ai = "push"
            u.push_item = order[1]
            u.push_t = 0.0

    # ---------------- 决策 ----------------
    def nearest_target(self, u: Unit, include_items: bool = False,
                       only_reachable: bool = False):
        best, best_d = None, 1e18
        for o in self.units:
            if o.dead or o.team == u.team:
                continue
            if only_reachable and not self.reachable(u, o):
                continue
            d = (o.x - u.x) ** 2 + (o.z - u.z) ** 2
            if d < best_d:
                best, best_d = o, d
        if include_items:
            for it in self.items:
                if it.broken or it.kind not in ("barrel", "flag", "fence"):
                    continue
                if it.kind == "fence" and u.kind not in ("hammer", "bomber", "giant"):
                    continue
                d = (it.x - u.x) ** 2 + (it.z - u.z) ** 2
                if d < best_d:
                    best, best_d = it, d
        return best

    def reachable(self, u: Unit, target) -> bool:
        tx = target.x if hasattr(target, "x") else target[0]
        tz = target.z if hasattr(target, "z") else target[1]
        hu = self.terrain.height_at(u.x, u.z)
        ht = self.terrain.height_at(tx, tz)
        if abs(hu - ht) < 0.8:
            return True
        # 不同层：有坡道连着就算走得到（骑兵上不了碎石坡这类限制在 route 里处理）
        for link in self.terrain.links:
            kinds = link.get("kinds")
            if kinds and u.kind not in kinds:
                continue
            ha, hb = float(link["ha"]), float(link["hb"])
            if (abs(ha - hu) < 0.8 and abs(hb - ht) < 0.8) or (abs(hb - hu) < 0.8 and abs(ha - ht) < 0.8):
                return True
        return False

    def think(self, u: Unit):
        t = self.t
        if u.dead:
            return
        if u.fuse is not None:
            if t >= u.fuse:
                self.detonate_bomber(u)
            return
        if u.down_until > t:
            u.goal = None
            return
        if u.ai == "boss":
            self.think_boss(u)
            return
        if u.ai == "march" and not u.order:
            self.think_march(u)
            return
        if u.kind == "catapult":
            self.think_catapult(u)
            return
        order = u.order
        if order:
            k = order[0]
            if k == "detonate":
                if u.kind == "bomber" and u.fuse is None:
                    u.fuse = t + 0.6
                    self.event("ignite", u.id)
                return
            if k == "hold":
                self.think_hold(u)
                return
            if k == "free":
                pass
            elif k == "aim":
                if u.kind == "archer":
                    self.think_aim(u)
                return
            elif k == "push":
                self.think_push(u)
                return
            elif k == "attack":
                target = self.unit(order[1]) or self.item(order[1])
                if target is None or getattr(target, "dead", False) or getattr(target, "broken", False):
                    u.order = None
                    u.ai = "default" if u.stance == "free" else "hold"
                else:
                    self.engage(u, target)
                    return
            elif k in ("move", "straight"):
                if u.goal:
                    self.move_towards(u, *u.goal, route=(k == "move"))
                self.try_free_fire(u)
                return
        # 默认行为
        self.think_default(u)

    def think_hold(self, u: Unit):
        u.goal = None
        if u.team == 1:
            for it in self.items:
                if it.kind == "flag" and not it.broken and self.dist(u, it) <= u.spec.rng + u.radius + 0.4:
                    self.begin_attack(u, it)
                    return
        if u.kind == "archer":
            target = self.nearest_target(u)
            if target is not None and self.archer_range(u, target) >= self.dist(u, target):
                self.begin_attack(u, target)
            return
        if u.kind == "bomber":
            target = self.nearest_target(u)
            if target is not None and self.dist(u, target) <= 1.2:
                self.begin_attack(u, target)
            return
        target = self.nearest_target(u)
        if target is not None and self.dist(u, target) <= u.spec.rng + u.radius + 0.4:
            self.begin_attack(u, target)

    def think_default(self, u: Unit):
        if u.kind == "archer":
            target = self.nearest_target(u)
            if target is None:
                u.goal = None
                return
            d = self.dist(u, target)
            if d <= 3.0:
                self.begin_attack(u, target)
                return
            rng = self.archer_range(u, target)
            if d <= rng * 0.9:
                u.goal = None
                self.begin_attack(u, target)
            else:
                self.move_towards(u, target.x, target.z, route=True)
            return
        if u.kind == "bomber":
            target = self.nearest_target(u)
            if target is None:
                u.goal = None
                return
            d = self.dist(u, target)
            if d <= u.radius + 0.5:
                if u.fuse is None:
                    u.fuse = self.t + 0.6
                    self.event("ignite", u.id)
                return
            self.move_towards(u, target.x, target.z, route=True)
            return
        if u.kind == "catapult":
            return
        target = self.nearest_target(u, only_reachable=True)
        if target is None:
            u.goal = None
            return
        if self.dist(u, target) <= u.spec.rng + u.radius + 0.25:
            self.begin_attack(u, target)
        else:
            self.move_towards(u, target.x, target.z, route=True)

    def think_march(self, u: Unit):
        """行军：沿路线走，只打挡在面前 4 米内的，走到军旗跟前就砍旗。"""
        for o in self.units:
            if o.dead or o.team == u.team:
                continue
            if math.hypot(o.x - u.x, o.z - u.z) <= 4.0 + u.radius:
                if self.dist(u, o) <= u.spec.rng + 0.4:
                    self.begin_attack(u, o)
                    u.goal = None
                else:
                    u.goal = (o.x, o.z)
                return
        for it in self.items:
            if it.kind == "flag" and not it.broken and self.dist(u, it) <= u.spec.rng + 0.5:
                self.begin_attack(u, it)
                u.goal = None
                return
        if u.route and u.route_i < len(u.route):
            wx, wz = u.route[u.route_i]
            if math.hypot(wx - u.x, wz - u.z) < 2.2:
                u.route_i += 1
                if u.route_i >= len(u.route):
                    u.ai = "hold"
                    u.goal = None
                    return
                wx, wz = u.route[u.route_i]
            u.goal = (wx, wz)
            u.facing = math.atan2(wz - u.z, wx - u.x)
        else:
            u.ai = "hold"
            u.goal = None

    def think_aim(self, u: Unit):
        if u.kind != "archer":
            return
        if self.t < u.ready_at:
            return
        if not u.goal:
            return
        x, z = u.goal
        d = math.hypot(x - u.x, z - u.z)
        if d <= self.archer_range(u, (x, z)):
            u.facing = math.atan2(z - u.z, x - u.x)
            u.windup_until = self.t + u.spec.windup
            u.pending = -1  # 指定点
            u.ready_at = self.t + u.spec.cd
            u.action = "attack"
            u.anim = self.t
            u.goal = (x, z)
            u.aim_point = (x, z)
        else:
            self.move_towards(u, x, z, route=True)

    def think_push(self, u: Unit):
        it = self.item(u.push_item)
        if it is None or it.broken or it.kind != "snowball":
            u.order = None
            return
        if it.rolling:
            u.order = None
            return
        # 站到雪球背后（朝向滚动的反方向）
        bx = it.x - it.dirx * (it.radius + u.radius + 0.25)
        bz = it.z - it.dirz * (it.radius + u.radius + 0.25)
        if math.hypot(u.x - bx, u.z - bz) > 0.45:
            self.move_towards(u, bx, bz, route=False)
            return
        u.goal = None
        it.push_t += DT
        if it.push_t >= 1.0:
            it.rolling = True
            it.speed = 6.0
            it.vx = it.dirx * 6.0
            it.vz = it.dirz * 6.0
            self.event("snowball_release", it.id)
            u.push_item = 0
            u.order = None

    def think_catapult(self, u: Unit):
        if self.t < u.ready_at:
            return
        target = self.best_cluster(u)
        if target is None:
            return
        u.ready_at = self.t + u.spec.cd
        self.event("catapult_fire", u.id, target[0], target[1])
        self.effects.append(Effect("stone_launch", u.x, u.z, 1.0, 0.4))
        p = Projectile("stone", u.x, u.z, 0, 0, u.team, u.id, 70, 2.5, 1.2)
        p.sx, p.sz = u.x, u.z
        p.tx, p.tz = target
        p.flight = 2.5
        p.target = None
        self.projectiles.append(p)
        u.action = "attack"
        u.anim = self.t

    def best_cluster(self, u: Unit):
        enemies = [e for e in self.units if not e.dead and e.team != u.team]
        if not enemies:
            return None
        best, best_score = None, -1
        for c in enemies:
            d = math.hypot(c.x - u.x, c.z - u.z)
            if d < 15 or d > 45:
                continue
            n = sum(1 for e in enemies
                    if (e.x - c.x) ** 2 + (e.z - c.z) ** 2 <= 9.0)
            if c.kind == "catapult":
                n += 3
            elif c.kind == "boss":
                n += 4
            if n > best_score:
                best, best_score = (c.x, c.z), n
        return best

    def engage(self, u: Unit, target):
        d = self.dist(u, target)
        rng = self.archer_range(u, target) if u.kind == "archer" else u.spec.rng
        if d <= rng + u.radius + 0.3:
            self.begin_attack(u, target)
            if u.kind != "archer":
                u.goal = None
        else:
            self.move_towards(u, target.x, target.z, route=True)

    # ---------------- 移动 ----------------
    def dist(self, u: Unit, target) -> float:
        tx = target.x if hasattr(target, "x") else target[0]
        tz = target.z if hasattr(target, "z") else target[1]
        return math.hypot(tx - u.x, tz - u.z) - (u.radius + (target.radius if hasattr(target, "radius") else 0.0))

    def archer_range(self, u: Unit, target) -> float:
        if u.kind != "archer":
            return u.spec.rng
        tx = target.x if hasattr(target, "x") else target[0]
        tz = target.z if hasattr(target, "z") else target[1]
        dh = self.terrain.height_at(u.x, u.z) - self.terrain.height_at(tx, tz)
        return min(36.0, 28.0 + 1.5 * max(0.0, dh))

    def move_towards(self, u: Unit, x: float, z: float, route: bool = True):
        if route:
            goal_changed = (u.route_goal is None
                            or math.hypot(u.route_goal[0] - x, u.route_goal[1] - z) > 2.0)
            if goal_changed or not u.route:
                u.route = self.terrain.route(u.x, u.z, x, z, u.kind)
                u.route_i = 0
                u.route_goal = (x, z)
                u.route_t = self.t
            if u.route:
                wx, wz = u.route[u.route_i]
                if math.hypot(wx - u.x, wz - u.z) < 0.9 and u.route_i < len(u.route) - 1:
                    u.route_i += 1
                    wx, wz = u.route[u.route_i]
                u.goal = (wx, wz)
            else:
                u.goal = (x, z)
        else:
            u.goal = (x, z)

    # ---------------- 攻击 ----------------
    def begin_attack(self, u: Unit, target):
        if self.t < u.ready_at or u.fuse is not None:
            return False
        d = self.dist(u, target)
        rng = self.archer_range(u, target) if u.kind == "archer" else u.spec.rng
        if u.kind == "bomber":
            return False
        if d > rng + 0.4:
            return False
        tx = target.x if hasattr(target, "x") else target[0]
        tz = target.z if hasattr(target, "z") else target[1]
        u.facing = math.atan2(tz - u.z, tx - u.x)
        u.windup_until = self.t + u.spec.windup
        u.pending = target.id if hasattr(target, "id") else 0
        u.ready_at = self.t + u.spec.cd
        u.action = "attack"
        u.anim = self.t
        return True

    def resolve_pending(self, u: Unit):
        if not u.pending or self.t < u.windup_until:
            return
        pid = u.pending
        u.pending = 0
        if u.kind == "archer":
            if pid == -1:
                ax, az = getattr(u, "aim_point", (u.x, u.z + 5))
                self.fire_arrow(u, ax, az)
            else:
                target = self.unit(pid) or self.item(pid)
                if target is not None:
                    self.fire_arrow(u, target.x, target.z, target)
            return
        target = self.unit(pid) or self.item(pid)
        if target is None or getattr(target, "dead", False) or getattr(target, "broken", False):
            return
        d = self.dist(u, target)
        if d > u.spec.rng + 0.8:
            return
        self.melee_hit(u, target, d)

    def melee_hit(self, u: Unit, target, d: float):
        targets = [(target, d)]
        extra = u.spec.hits - 1
        if extra > 0:
            for o in self.units:
                if o.dead or o is target or o.team == u.team:
                    continue
                dd = self.dist(u, o)
                if dd <= u.spec.rng + u.radius + 0.5:
                    targets.append((o, dd))
                    extra -= 1
                    if extra <= 0:
                        break
        for obj, dd in targets:
            tx = obj.x if hasattr(obj, "x") else obj[0]
            tz = obj.z if hasattr(obj, "z") else obj[1]
            dirx, dirz, _ = _norm(tx - u.x, tz - u.z)
            dmg = u.spec.dmg
            kb = 25.0
            if u.kind == "hammer":
                kb = 42.0
            if u.kind == "giant":
                kb = 55.0
            if u.kind == "cavalry" or u.kind == "militia":
                kb = 22.0
            self.damage(obj, dmg, "melee", u.team, u,
                        kb=(dirx * kb * u.spec.dmg / 30.0, dirz * kb * u.spec.dmg / 30.0),
                        ignore_shield=u.spec.ignore_shield)

    def fire_arrow(self, u: Unit, tx: float, tz: float, target=None):
        # 预判
        if target is not None and hasattr(target, "vx"):
            flight = math.hypot(tx - u.x, tz - u.z) / 38.0
            tx += target.vx * flight * 0.6
            tz += target.vz * flight * 0.6
        dirx, dirz, _ = _norm(tx - u.x, tz - u.z)
        p = Projectile("arrow", u.x + dirx * (u.radius + 1.0),
                       u.z + dirz * (u.radius + 1.0),
                       dirx * 38.0, dirz * 38.0, u.team, u.id, 16.0, 1.4, 0.3)
        self.projectiles.append(p)
        self.event("arrow", u.id)

    def try_free_fire(self, u: Unit):
        """移动/自由状态下，弓手也会顺手射一箭。"""
        if u.kind == "archer" and self.t >= u.ready_at and not u.pending:
            target = self.nearest_target(u)
            if target is not None and self.dist(u, target) <= self.archer_range(u, target) * 0.95:
                self.begin_attack(u, target)

    def detonate_bomber(self, u: Unit):
        u.fuse = None
        if u.dead:
            return
        self.explode(u.x, u.z, 3.5, 70.0, 20.0, u.team, u)
        u.dead = True
        u.dead_t = self.t
        u.hp = 0
        self.event("explode", u.id, round(u.x, 1), round(u.z, 1))

    # ---------------- 伤害 ----------------
    def damage(self, target, amount: float, kind: str, src_team: int, src=None,
               kb: Tuple[float, float] = (0.0, 0.0), ignore_shield: bool = False):
        if target is None:
            return
        if getattr(target, "dead", False) or getattr(target, "broken", False):
            return
        if src_team == 1:
            amount *= self.enemy_dmg_scale
        is_unit = isinstance(target, Unit)
        # 盾卫正面减伤
        if is_unit and target.kind == "shield" and not ignore_shield and kind in ("melee", "arrow", "charge"):
            if not target.down(self.t) and src is not None:
                sx = src.x if hasattr(src, "x") else 0.0
                sz = src.z if hasattr(src, "z") else 0.0
                ang = math.atan2(sz - target.z, sx - target.x)
                diff = abs((ang - target.facing + math.pi) % (2 * math.pi) - math.pi)
                if diff <= math.radians(60):
                    amount *= 0.3
                    kb = (kb[0] * 0.35, kb[1] * 0.35)
        # 镇山兽正面减伤 / 眩晕增伤
        if is_unit and target.kind == "boss":
            if target.boss["state"] == "stun":
                amount *= 1.5
            elif src is not None:
                sx = src.x if hasattr(src, "x") else 0.0
                sz = src.z if hasattr(src, "z") else 0.0
                ang = math.atan2(sz - target.z, sx - target.x)
                diff = abs((ang - target.facing + math.pi) % (2 * math.pi) - math.pi)
                if diff <= math.radians(60):
                    amount *= 0.5
        if is_unit:
            target.hp -= amount
            target.hit_flash = self.t
            target.last_hit_by = src.id if src is not None and hasattr(src, "id") else 0
            target.last_hit_t = self.t
            if target.boss is not None and amount > 0:
                target.boss["last_hit"] = self.t
            # 击退
            if kb != (0.0, 0.0) and not target.kind == "boss" and target.kind != "giant":
                mind = math.hypot(kb[0], kb[1])
                if mind > 0:
                    imp = min(mind, 3000.0) / max(1.0, target.mass)
                    imp = min(imp, MAX_KNOCK)
                    kx, kz, kd = _norm(kb[0], kb[1])
                    target.vx += kx * imp
                    target.vz += kz * imp
                    if kd > 50 and target.down_until < self.t:
                        target.down_until = self.t + 2.5
                        target.brace_since = -1.0
                        self.event("down", target.id)
            if kb != (0.0, 0.0):
                target.stun_until = max(target.stun_until, self.t + 0.25)
            if target.hp <= 0:
                self.kill(target, src, kind)
            # 守军出击判定
            if target.team == 1 and target.squad and target.sortie and target.ai == "hold":
                if kind in ("arrow", "stone", "boom", "snowball") and src is not None:
                    srcx = src.x if hasattr(src, "x") else 0.0
                    srcz = src.z if hasattr(src, "z") else 0.0
                    reach = 0.0
                    if isinstance(src, Unit):
                        reach = (self.archer_range(src, target) if src.kind == "archer"
                                 else src.spec.rng + 0.6)
                    if math.hypot(srcx - target.x, srcz - target.z) > reach:
                        self.sortie(target.squad)
        else:
            target.hp -= amount
            if target.kind == "barrel" and target.fuse is None:
                target.fuse = self.t + 0.6
                self.event("ignite", target.id)
            if target.kind == "flag":
                self.event("flag_hit", round(target.hp))
            if target.kind == "fence" and target.hp <= 0:
                self.break_fence(target)
            if target.hp <= 0 and target.kind == "barrel":
                target.broken = True
                self.explode(target.x, target.z, 3.5, 70.0, 20.0, -1, None)
                self.event("barrel_boom", target.id)
                self.collapse_bridge_check(target)
            elif target.hp <= 0 and target.kind == "flag":
                self.event("flag_down")
        if isinstance(src, Unit) and src.team == 0 and is_unit:
            self.stats["dealt"] += amount

    def kill(self, u: Unit, src=None, kind: str = ""):
        if u.dead:
            return
        if u.kind == "bomber" and u.fuse is None:
            u.fuse = self.t + 0.6  # 阵亡也会点着
            u.hp = 1
            u.down_until = 0
            self.event("ignite", u.id)
            return
        u.dead = True
        u.dead_t = self.t
        u.hp = 0
        u.goal = None
        u.pending = 0
        self.event("die", u.id, u.kind)
        if u.team == 1:
            self.stats["kills"] += 1
        else:
            self.stats["lost"] += u.spec.cost

    def sortie(self, squad: str):
        moved = False
        for u in self.units:
            if u.dead or u.squad != squad or u.ai != "hold":
                continue
            u.ai = "default"
            u.order = None
            moved = True
        if moved:
            self.event("sortie", squad)

    def break_fence(self, it: Item):
        it.broken = True
        it.hp = 0
        self.event("fence_down", it.id, it.name)

    def explode(self, x: float, z: float, radius: float, dmg: float, edge: float,
                team: int, src=None):
        self.effects.append(Effect("boom", x, z, radius, 0.55, team))
        self.event("boom", round(x, 1), round(z, 1), round(radius, 1))
        for u in self.units:
            if u.dead:
                continue
            d = math.hypot(u.x - x, u.z - z)
            if d > radius + u.radius:
                continue
            k = 1.0 - max(0.0, (d - u.radius)) / radius
            amount = edge + (dmg - edge) * k
            dirx, dirz, _ = _norm(u.x - x, u.z - z)
            self.damage(u, amount, "boom", team, src,
                        kb=(dirx * 60.0, dirz * 60.0), ignore_shield=True)
        for it in self.items:
            if it.broken:
                continue
            d = math.hypot(it.x - x, it.z - z)
            if d > radius + it.radius:
                continue
            if it.kind == "barrel" and it.fuse is None:
                it.fuse = self.t + 0.15
            elif it.kind == "flag":
                self.damage(it, 40.0, "boom", team, src, ignore_shield=True)
            elif it.kind == "fence":
                self.damage(it, 60.0, "boom", team, src)
            elif it.kind == "snowball" and not it.rolling and it.push_t > -1:
                # 被爆炸波及：雪球松开
                it.rolling = True
                it.speed = 6.0
                it.vx = it.dirx * 6.0
                it.vz = it.dirz * 6.0

    # ---------------- 物理 ----------------
    def integrate(self):
        t = self.t
        terrain = self.terrain
        for u in self.units:
            if u.dead:
                continue
            self.resolve_pending(u)
            if u.kind == "boss" and u.boss["state"] == "charge":
                u.x += u.vx * DT
                u.z += u.vz * DT
                continue
            if u.down_until > t:
                u.vx *= 0.94
                u.vz *= 0.94
                u.action = "down"
            else:
                if u.goal is not None:
                    gx, gz = u.goal
                    dx, dz = gx - u.x, gz - u.z
                    dist = math.hypot(dx, dz)
                    if dist > 0.12:
                        spd = u.max_speed_now(t, terrain)
                        if u.kind == "cavalry" and u.charge_cd > t:
                            spd *= 0.6
                        k = min(1.0, 0.25)
                        dvx, dvz = dx / dist * spd, dz / dist * spd
                        u.vx += (dvx - u.vx) * k
                        u.vz += (dvz - u.vz) * k
                        u.facing = math.atan2(dz, dx)
                        if u.action != "attack":
                            u.action = "move"
                    else:
                        u.vx *= 0.7
                        u.vz *= 0.7
                        if u.action == "move":
                            u.action = "idle"
                else:
                    u.vx *= 0.82
                    u.vz *= 0.82
                    if u.action == "move":
                        u.action = "idle"
            if u.pending and u.action != "attack":
                pass
            if u.action == "attack" and t > u.windup_until + 0.05:
                u.action = "idle"
            # 冰面打滑 & 架枪计时
            if terrain.in_zone("ice", u.x, u.z) and u.down_until <= t:
                u.vx *= 0.995
                u.vz *= 0.995
            spd = math.hypot(u.vx, u.vz)
            if spd > MAX_SPEED:
                u.vx *= MAX_SPEED / spd
                u.vz *= MAX_SPEED / spd
                spd = MAX_SPEED
            if u.kind in ("spear",) and spd < 0.3 and u.down_until <= t:
                if u.brace_since < 0:
                    u.brace_since = t
            else:
                if u.kind == "spear":
                    u.brace_since = -1.0
            nx = u.x + u.vx * DT
            nz = u.z + u.vz * DT
            walk_ok = terrain.walkable(nx, nz)
            ramp_ok = not terrain.ramp_blocked(nx, nz, u.kind)
            if not (walk_ok and ramp_ok):
                # 只有真的没地面（深谷/台地外）才算掉下去；
                # 只是兵种上不去的坡道，就挡住。
                if not walk_ok and spd > 3.2:
                    self.fall(u, nx, nz)
                    continue
                # 贴着障碍滑动
                if terrain.walkable(nx, u.z) and not terrain.ramp_blocked(nx, u.z, u.kind):
                    nz = u.z
                    u.vz = 0.0
                elif terrain.walkable(u.x, nz) and not terrain.ramp_blocked(u.x, nz, u.kind):
                    nx = u.x
                    u.vx = 0.0
                else:
                    nx, nz = u.x, u.z
                    u.vx = u.vz = 0.0
            u.x, u.z = nx, nz
            # 泥塘计时
            if terrain.in_zone("mud", u.x, u.z):
                u.mud_until = t + 4.0
            # 落水
            if terrain.water and terrain.water_level(t) > 0.3:
                if terrain.water_level(t) > 0.3 and terrain._in_water_zone(u.x, u.z):
                    self.kill(u, None, "drown")
                    self.event("drown", u.id)
                    continue
            self.brace_check(u)
            self.collide_walls(u)
        self.collide_units()
        self.collide_fences()
        self.separation_stones()

    def fall(self, u: Unit, nx: float, nz: float):
        land = self.terrain.landing_point(nx, nz)
        self.effects.append(Effect("dust", u.x, u.z, 1.0, 0.4))
        if land is None:
            self.kill(u, None, "fall")
            self.event("fell_out", u.id)
            u.x, u.z = nx, nz
            return
        h = self.terrain.height_at(u.x, u.z) - self.terrain.height_at(land[0], land[1])
        u.x, u.z = land
        u.vx = u.vz = 0.0
        if h > 2.0:
            u.hp -= 25
            u.down_until = self.t + 2.0
            self.event("fall", u.id)
            if u.hp <= 0:
                self.kill(u, None, "fall")

    def collide_walls(self, u: Unit):
        cell, grid = self._wall_grid
        cx, cz = int(u.x // cell), int(u.z // cell)
        buckets = [grid.get((cx + dx, cz + dz)) for dx in (-1, 0, 1) for dz in (-1, 0, 1)]
        for bucket in buckets:
            if not bucket:
                continue
            for kind, obj in bucket:
                if kind == "wall":
                    ax, az = obj["a"]
                    bx, bz = obj["b"]
                    pad = obj.get("thick", 0.15) + u.radius
                    d2 = _point_seg_dist2(u.x, u.z, ax, az, bx, bz)
                    if d2 < pad * pad and d2 > 1e-12:
                        d = math.sqrt(d2)
                        nx = (u.x - ax) / d
                        nz = (u.z - az) / d
                        # 最近点在两端时方向可能反，用最近点算
                        px = ax + (bx - ax) * 0.0
                        # 简化：沿段法线推出
                        segx, segz = bx - ax, bz - az
                        seglen = math.hypot(segx, segz)
                        if seglen > 1e-6:
                            t = ((u.x - ax) * segx + (u.z - az) * segz) / (seglen * seglen)
                            t = max(0.0, min(1.0, t))
                            qx, qz = ax + segx * t, az + segz * t
                            dx, dz, dd = _norm(u.x - qx, u.z - qz)
                            if dd > 1e-6:
                                push = pad - dd
                                u.x += dx * push
                                u.z += dz * push
                                dot = u.vx * dx + u.vz * dz
                                if dot < 0:
                                    u.vx -= dx * dot
                                    u.vz -= dz * dot
                else:
                    o = obj
                    rr = float(o["r"]) + u.radius
                    dx, dz = u.x - o["x"], u.z - o["z"]
                    d2 = dx * dx + dz * dz
                    if d2 < rr * rr and d2 > 1e-12:
                        d = math.sqrt(d2)
                        push = rr - d
                        u.x += dx / d * push
                        u.z += dz / d * push
                        dot = u.vx * dx / d + u.vz * dz / d
                        if dot < 0:
                            u.vx -= dx / d * dot
                            u.vz -= dz / d * dot

    def collide_units(self):
        units = [u for u in self.units if not u.dead]
        n = len(units)
        for i in range(n):
            a = units[i]
            for j in range(i + 1, n):
                b = units[j]
                dx, dz = b.x - a.x, b.z - a.z
                rr = a.radius + b.radius
                d2 = dx * dx + dz * dz
                if d2 >= rr * rr or d2 < 1e-12:
                    continue
                d = math.sqrt(d2)
                overlap = rr - d
                nx, nz = dx / d, dz / d
                total = a.mass + b.mass
                wa, wb = b.mass / total, a.mass / total
                if a.kind in ("hero", "boss", "giant"):
                    wa = 0.0
                    wb = 1.0
                if b.kind in ("hero", "boss", "giant"):
                    wb = 0.0
                    wa = 1.0
                if wa + wb > 0:
                    a.x -= nx * overlap * wa
                    a.z -= nz * overlap * wa
                    b.x += nx * overlap * wb
                    b.z += nz * overlap * wb
                a_speed = math.hypot(a.vx, a.vz)
                b_speed = math.hypot(b.vx, b.vz)
                # 骑兵冲锋
                for rider, victim, spd in ((a, b, a_speed), (b, a, b_speed)):
                    if rider.kind != "cavalry" or spd <= 3.5 or rider.team == victim.team:
                        continue
                    if rider.charge_cd > self.t:
                        continue
                    if victim.mass > 1000:
                        continue
                    dmg = 5.0 * spd
                    rider.charge_cd = self.t + 0.75
                    rider.vx *= 0.4
                    rider.vz *= 0.4
                    self.damage(victim, dmg, "charge", rider.team, rider,
                                kb=(nx * 55.0, nz * 55.0), ignore_shield=False)
                    self.event("charge", rider.id, victim.id)
                if a.kind == "giant" or b.kind == "giant":
                    continue

    def collide_fences(self):
        for it in self.items:
            if it.kind != "fence" or it.broken or not it.rect:
                continue
            x0, z0, x1, z1 = it.rect
            for u in self.units:
                if u.dead:
                    continue
                # 木栅是薄板：用线段表示，中心线 z = z0
                pad = 0.25 + u.radius
                if x0 - u.radius <= u.x <= x1 + u.radius and abs(u.z - (z0 + z1) * 0.5) < pad + (z1 - z0) * 0.5:
                    sign = 1.0 if u.z >= (z0 + z1) * 0.5 else -1.0
                    u.z = (z0 + z1) * 0.5 + sign * (pad + (z1 - z0) * 0.5)
                    if u.vz * sign < 0:
                        u.vz = 0.0

    def separation_stones(self):
        pass

    # ---------------- 架枪 ----------------
    def brace_check(self, u: Unit):
        if u.kind != "spear" or u.brace_since < 0:
            return
        if self.t - u.brace_since < 0.5 or u.brace_cd > self.t:
            return
        for o in self.units:
            if o.dead or o.team == u.team or o.mass > 1000:
                continue
            spd = math.hypot(o.vx, o.vz)
            if spd <= 3.5:
                continue
            dx, dz = o.x - u.x, o.z - u.z
            d = math.hypot(dx, dz)
            if d > 2.6:
                continue
            ang = math.atan2(dz, dx)
            diff = abs((ang - u.facing + math.pi) % (2 * math.pi) - math.pi)
            if diff > math.radians(40):
                continue
            dmg = 26.0 * (1.0 + spd / 3.0)
            o.vx *= 0.3
            o.vz *= 0.3
            self.damage(o, dmg, "spear", u.team, u, kb=(0.0, 0.0), ignore_shield=True)
            self.event("brace", u.id, o.id)
            u.brace_cd = self.t + 1.5
            break

    # ---------------- 投射物 ----------------
    def update_projectiles(self):
        alive = []
        for p in self.projectiles:
            if p.kind == "arrow":
                p.x += p.vx * DT
                p.z += p.vz * DT
                p.t += DT
                hit = None
                for u in self.units:
                    if u.dead:
                        continue
                    if u.id == p.owner and p.t < 0.15:
                        continue
                    if (u.x - p.x) ** 2 + (u.z - p.z) ** 2 <= (u.radius + p.r) ** 2:
                        hit = u
                        break
                if hit is not None:
                    dirx, dirz, _ = _norm(p.vx, p.vz)
                    self.damage(hit, p.damage, "arrow", p.team, self.unit(p.owner),
                                kb=(dirx * 8.0, dirz * 8.0))
                    self.effects.append(Effect("hit", p.x, p.z, 0.3, 0.2))
                    continue
                # 箭也会打到道具：火药桶、军旗、木栅
                item_hit = None
                for it in self.items:
                    if it.broken or it.kind not in ("barrel", "flag", "fence"):
                        continue
                    if it.kind == "fence" and it.rect:
                        x0, z0, x1, z1 = it.rect
                        if x0 <= p.x <= x1 and z0 <= p.z <= z1:
                            item_hit = it
                            break
                    elif (it.x - p.x) ** 2 + (it.z - p.z) ** 2 <= (it.radius + p.r) ** 2:
                        item_hit = it
                        break
                if item_hit is not None:
                    self.damage(item_hit, p.damage, "arrow", p.team, self.unit(p.owner))
                    self.effects.append(Effect("hit", p.x, p.z, 0.3, 0.2))
                    continue
                if p.t > p.life or not self.terrain.walkable(p.x, p.z) or self.terrain.blocked_point(p.x, p.z, 0.1):
                    self.effects.append(Effect("hit", p.x, p.z, 0.3, 0.2))
                    continue
                alive.append(p)
            elif p.kind == "stone":
                p.t += DT
                k = min(1.0, p.t / p.flight)
                p.x = p.sx + (p.tx - p.sx) * k
                p.z = p.sz + (p.tz - p.sz) * k
                p.y = 1.2 + math.sin(k * math.pi) * 9.0
                if p.t >= p.flight:
                    self.explode(p.tx, p.tz, 2.6, 75.0, 25.0, p.team, self.unit(p.owner))
                    continue
                alive.append(p)
        self.projectiles = alive

    # ---------------- 道具 ----------------
    def update_items(self):
        t = self.t
        for it in self.items:
            if it.broken:
                continue
            if it.kind == "barrel":
                if it.fuse is not None and t >= it.fuse:
                    it.broken = True
                    self.explode(it.x, it.z, 3.5, 70.0, 20.0, -1, None)
                    self.event("barrel_boom", it.id)
                    self.collapse_bridge_check(it)
            elif it.kind == "snowball" and it.rolling:
                it.speed = min(30.0, it.speed + 4.0 * DT)
                it.vx = it.dirx * it.speed
                it.vz = it.dirz * it.speed
                nx = it.x + it.vx * DT
                nz = it.z + it.vz * DT
                if not self.terrain.walkable(nx, nz):
                    it.broken = True
                    self.event("snowball_gone", it.id)
                    continue
                it.x, it.z = nx, nz
                for u in self.units:
                    if u.dead:
                        continue
                    if it.hit_cd.get(u.id, -9) > t:
                        continue
                    if (u.x - it.x) ** 2 + (u.z - it.z) ** 2 <= (it.radius + u.radius) ** 2:
                        dmg = min(90.0, 6.0 * it.speed)
                        dirx, dirz, _ = _norm(u.x - it.x, u.z - it.z)
                        self.damage(u, dmg, "snowball", -1, None,
                                    kb=(dirx * 70.0, dirz * 70.0), ignore_shield=True)
                        it.hit_cd[u.id] = t + 1.0
                        self.event("snowball_hit", u.id, round(dmg))
                for other in self.items:
                    if other is it or other.broken:
                        continue
                    if (other.x - it.x) ** 2 + (other.z - it.z) ** 2 > (it.radius + other.radius) ** 2:
                        continue
                    if other.kind == "fence":
                        self.damage(other, 500, "snowball", -1, None)
                        it.speed *= 0.7
                    elif other.kind == "barrel" and other.fuse is None:
                        other.fuse = t + 0.2
            elif it.kind == "flag":
                if it.hp <= 0 and not it.broken:
                    it.broken = True
                    self.event("flag_down")

    def collapse_bridge_check(self, it: Item):
        # 火药桶炸了：塌掉对应的桥
        for b in self.terrain.bridges:
            if b.get("collapse_at") and not b["broken"]:
                if math.hypot(it.x - b["collapse_at"][0], it.z - b["collapse_at"][1]) < 12.0:
                    pass
        # 简化：第 2 关的桶全挂在桥中段，任何一只炸了都塌
        if getattr(self.level, "collapse_bridges", False):
            for b in self.terrain.bridges:
                if not b["broken"]:
                    b["broken"] = True
                    self.event("bridge_down", b.get("name", "桥"))
                    self.effects.append(Effect("dust", 0.0, 30.0, 6.0, 1.2))
                    for u in self.units:
                        if u.dead:
                            continue
                        if b["rect"][0] <= u.x <= b["rect"][2] and b["rect"][1] <= u.z <= b["rect"][3]:
                            self.fall(u, u.x, u.z)

    # ---------------- Boss ----------------
    def think_boss(self, u: Unit):
        t = self.t
        b = u.boss
        if u.down_until > t:
            return
        enemies = [e for e in self.units if not e.dead and e.team != u.team]
        if not enemies:
            u.goal = None
            return
        if b["state"] == "stun":
            if t >= b["stun_until"]:
                b["state"] = "walk"
                b["charge_cd"] = 12.0
                u.goal = None
            return
        if b["state"] == "dig":
            # 转向最远的敌人
            far = max(enemies, key=lambda e: (e.x - u.x) ** 2 + (e.z - u.z) ** 2)
            u.facing = math.atan2(far.z - u.z, far.x - u.x)
            u.goal = None
            if t >= b["dig_until"]:
                b["state"] = "charge"
                b["dir"] = (math.cos(u.facing), math.sin(u.facing))
                b["left"] = math.hypot(far.x - u.x, far.z - u.z) + 8.0
                b["hit"] = set()
                self.event("boss_charge", u.id)
            return
        if b["state"] == "charge":
            dx, dz = b["dir"]
            u.vx = dx * 13.0
            u.vz = dz * 13.0
            b["left"] -= 13.0 * DT
            u.facing = math.atan2(dz, dx)
            for o in self.units:
                if o.dead or o is u or o.id in b["hit"]:
                    continue
                if (o.x - u.x) ** 2 + (o.z - u.z) ** 2 <= (u.radius + o.radius + 0.2) ** 2:
                    b["hit"].add(o.id)
                    dirx, dirz, _ = _norm(o.x - u.x, o.z - u.z)
                    self.damage(o, 50.0, "boss", u.team, u,
                                kb=(dirx * 120.0, dirz * 120.0), ignore_shield=True)
            # 撞立石/石墙
            for stone in self.terrain.obstacles:
                if stone.get("dead") or not stone.get("breakable"):
                    continue
                if (stone["x"] - u.x) ** 2 + (stone["z"] - u.z) ** 2 <= (u.radius + stone["r"]) ** 2:
                    b["state"] = "stun"
                    b["stun_until"] = t + 4.0
                    stone["hits"] = stone.get("hits", 0) + 1
                    if stone["hits"] >= 2:
                        stone["dead"] = True
                        self.event("stone_break", round(stone["x"], 1), round(stone["z"], 1))
                    self.effects.append(Effect("stun", u.x, u.z, 2.0, 0.6))
                    u.vx = u.vz = 0.0
                    self.event("boss_stun", u.id)
                    return
            for w in self.terrain.walls:
                ax, az = w["a"]
                bx, bz = w["b"]
                if _point_seg_dist2(u.x, u.z, ax, az, bx, bz) <= (u.radius + 0.6) ** 2:
                    b["state"] = "stun"
                    b["stun_until"] = t + 4.0
                    u.vx = u.vz = 0.0
                    self.effects.append(Effect("stun", u.x, u.z, 2.0, 0.6))
                    self.event("boss_stun", u.id)
                    return
            if b["left"] <= 0:
                b["state"] = "walk"
                b["charge_cd"] = 12.0
                u.vx *= 0.2
                u.vz *= 0.2
            return
        # 游走
        b["charge_cd"] -= DT
        near = min(enemies, key=lambda e: (e.x - u.x) ** 2 + (e.z - u.z) ** 2)
        u.facing = math.atan2(near.z - u.z, near.x - u.x)
        self.move_towards(u, near.x, near.z, route=True)
        if t >= u.ready_at:
            cands = []
            for o in enemies:
                d = math.hypot(o.x - u.x, o.z - u.z)
                if d <= 3.6:
                    ang = math.atan2(o.z - u.z, o.x - u.x)
                    diff = abs((ang - u.facing + math.pi) % (2 * math.pi) - math.pi)
                    if diff <= math.radians(55):
                        cands.append((d, o))
            if cands:
                cands.sort(key=lambda p: p[0])
                for _, o in cands[:4]:
                    dirx, dirz, _ = _norm(o.x - u.x, o.z - u.z)
                    self.damage(o, 22.0, "melee", u.team, u,
                                kb=(dirx * 45.0, dirz * 45.0), ignore_shield=True)
                u.ready_at = t + 3.2
                u.action = "attack"
                u.anim = t
        if b["charge_cd"] <= 0:
            b["state"] = "dig"
            b["dig_until"] = t + 1.2
            self.event("boss_dig", u.id)

    # ---------------- 收尾 ----------------
    def cleanup(self):
        for u in self.units:
            if u.dead and self.t - u.dead_t > CORPSE_KEEP:
                pass
        self.effects = [e for e in self.effects if e.t < e.life]
        for e in self.effects:
            e.t += DT

    def check_objectives(self):
        if self.status != "running":
            return
        obj = getattr(self.level, "objective", {"type": "eliminate"})
        kind = obj.get("type")
        alive_enemy = self.alive_units(1)
        if kind == "eliminate":
            if not alive_enemy:
                self.win("全歼敌军")
        elif kind == "eliminate_flag":
            flag = self.flags[0] if self.flags else None
            if flag is not None and flag.hp <= 0:
                self.lose("军旗倒了")
                return
            if not alive_enemy:
                self.win("全歼来敌，军旗不倒")
        elif kind == "boss":
            boss = next((u for u in self.units if u.kind == "boss"), None)
            if boss is None or boss.dead:
                self.win("镇山兽已倒下")
        elif kind == "hero":
            hero = next((u for u in self.units if u.kind == "hero"), None)
            if hero is not None and hero.dead:
                self.lose("主帅阵亡")
                return
            if not alive_enemy:
                self.win("全歼守军")
        if self.status == "running" and self.t >= self.time_limit:
            self.lose("时间到")

    def win(self, reason: str):
        self.status = "win"
        self.reason = reason
        self.event("win", reason)

    def lose(self, reason: str):
        self.status = "lose"
        self.reason = reason
        self.event("lose", reason)

    # ---------------- 回放 / 实时快照 ----------------
    def _frame_data(self) -> dict:
        units = []
        for u in self.units:
            if u.dead and self.t - u.dead_t > CORPSE_KEEP:
                continue
            flags = 0
            if u.down_until > self.t:
                flags |= 1
            if u.fuse is not None:
                flags |= 2
            if u.action == "attack":
                flags |= 4
            if u.kind == "spear" and u.brace_since >= 0:
                flags |= 8
            if u.kind == "boss" and u.boss["state"] == "charge":
                flags |= 16
            if u.dead:
                flags |= 32
            units.append([u.id, round(u.x, 2), round(u.z, 2), round(u.facing, 2),
                          int(max(0, round(u.hp))), flags])
        proj = []
        for p in self.projectiles:
            proj.append([p.kind, round(p.x, 2), round(p.z, 2), round(p.y, 2)])
        items = []
        for it in self.items:
            if it.broken and it.kind in ("barrel", "fence", "snowball"):
                continue
            items.append([it.id, round(it.x, 2), round(it.z, 2), int(max(0, round(it.hp))),
                          1 if it.fuse is not None else (2 if it.rolling else 0)])
        fx = []
        for e in self.effects:
            fx.append([e.kind, round(e.x, 2), round(e.z, 2), round(e.r, 2),
                       round(1.0 - e.t / max(1e-6, e.life), 2)])
        return {"t": round(self.t, 2), "u": units, "p": proj,
                "i": items, "fx": fx, "e": self.events}

    def record_frame(self):
        self.frames.append(self._frame_data())
        self.events = []

    def snapshot(self) -> dict:
        """实时游戏用：拿一份当前快照，然后清空事件。"""
        data = self._frame_data()
        self.events = []
        return data

    def order(self, uid: int, raw) -> bool:
        u = self.unit(int(uid))
        if u is None or u.dead or u.team != 0:
            return False
        norm = normalize_order(raw)
        if norm is None:
            return False
        self.apply_order(u, norm)
        return True

    # ---------------- 结果 ----------------
    def summary(self) -> dict:
        return {
            "status": self.status,
            "reason": self.reason,
            "time": round(self.t, 2),
            "commander_error": self.commander_error,
            "commander_ms": round(self.commander_cost_ms, 1),
            "kills": self.stats["kills"],
            "lost": self.stats["lost"],
        }



