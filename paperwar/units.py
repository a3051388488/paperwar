"""兵种数据表。

数值参考《纸上谈兵》第 10 期的公开规则，为了 2.5D 简化做过少量调整。
所有数值都写在这里，规则、界面、平衡都从这里取。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class UnitType:
    kind: str
    name: str
    cost: int
    hp: float
    dmg: float
    cd: float          # 两次出手之间隔多久（秒）
    windup: float      # 起手时间（秒）
    rng: float         # 攻击距离（米）
    speed: float       # 最高速度（米/秒）
    mass: float        # 质量（公斤）
    radius: float      # 占地半径（米）
    hits: int = 1      # 一次最多打几个人
    ranged: bool = False
    ignore_shield: bool = False
    buyable: bool = True
    color: str = "#8ea1b5"
    rng_max: float = 0.0   # 远程最大射程（米），0 表示按 rng
    notes: str = ""


_TYPES = [
    UnitType("militia", "新兵", 10, 45, 9, 1.2, 0.3, 1.0, 3.4, 60, 0.32,
             color="#93a6bb", notes="最便宜、最轻，挨一下飞得最远"),
    UnitType("shield", "盾卫", 25, 110, 16, 1.3, 0.3, 1.1, 3.0, 90, 0.38,
             color="#4d7fd0", notes="正面挨刀箭吃三成伤害"),
    UnitType("spear", "长枪兵", 25, 80, 26, 1.7, 0.4, 2.3, 3.0, 70, 0.34,
             color="#3fae86", notes="站定架枪，迎击冲过来的人和马"),
    UnitType("archer", "弓手", 30, 60, 16, 2.4, 0.5, 3.0, 3.4, 60, 0.32,
             ranged=True, rng_max=28.0, color="#e0b04a",
             notes="射程 28 米，站得高射得更远，箭不认人"),
    UnitType("cavalry", "骑兵", 80, 160, 20, 1.3, 0.3, 1.6, 7.5, 450, 0.60,
             color="#b56bd6", notes="冲锋伤害 = 5 × 速度"),
    UnitType("hammer", "大锤", 40, 130, 30, 2.4, 0.6, 1.6, 2.8, 90, 0.40,
             hits=3, ignore_shield=True, color="#cf7040",
             notes="一锤最多打 3 人、无视盾"),
    UnitType("bomber", "炮仗兵", 35, 50, 70, 1.0, 0.0, 0.4, 3.6, 70, 0.32,
             ignore_shield=True, color="#e2564f",
             notes="贴上就点火，爆炸不分敌我"),
    UnitType("catapult", "投石车", 120, 150, 70, 5.0, 0.0, 0.0, 0.0, 3000, 1.10,
             ranged=True, rng_max=45.0, color="#9a7a55",
             notes="不能动，每 5 秒砸最密的一团"),
    UnitType("giant", "大块头", 350, 2000, 40, 2.8, 0.6, 4.6, 1.6, 2500, 0.80,
             hits=8, ignore_shield=True, color="#6f7f8f",
             notes="2000 血、不会被打倒，一扫最多 8 人"),
]

UNIT_TYPES: Dict[str, UnitType] = {t.kind: t for t in _TYPES}
UNIT_TYPES["boss"] = UnitType(
    "boss", "镇山兽", 0, 1000, 50, 2.6, 0.3, 4.0, 2.2, 6000, 1.30,
    hits=6, buyable=False, color="#8b5e3c", notes="不会被打倒，冲撞不分敌我")
UNIT_TYPES["hero"] = UnitType(
    "hero", "主帅", 0, 1200, 0, 1.0, 0.0, 0.0, 3.0, 400, 0.36,
    buyable=False, color="#f2d24b", notes="不会攻击，阵亡即判负")

# 中文名 / 英文 id 双向可查
_ALIASES = {}
for _t in UNIT_TYPES.values():
    _ALIASES[_t.kind] = _t.kind
    _ALIASES[_t.name] = _t.kind

BUYABLE = tuple(t.kind for t in _TYPES)

# 布阵界面里的展示顺序
PALETTE_ORDER = ["militia", "shield", "spear", "archer", "cavalry",
                 "hammer", "bomber", "catapult", "giant"]


def resolve_kind(value: str) -> str:
    """把中文名或英文 id 统一成英文 id；不认识就抛 KeyError。"""
    if value is None:
        raise KeyError("空兵种")
    key = str(value).strip()
    if key in _ALIASES:
        return _ALIASES[key]
    lowered = key.lower()
    if lowered in UNIT_TYPES:
        return lowered
    raise KeyError(f"不认识的兵种：{value}")


def spec(kind: str) -> UnitType:
    return UNIT_TYPES[resolve_kind(kind)]


def display_name(kind: str) -> str:
    return spec(kind).name



