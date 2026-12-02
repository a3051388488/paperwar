"""基本测试：python -m unittest discover -s tests"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from paperwar.agents import get_builtin
from paperwar.battle import run_level
from paperwar.deployment import auto_deploy, total_cost, validate
from paperwar.levels import ALL_LEVELS, get_level
from paperwar.sim import World
from paperwar.units import spec


class TestLevels(unittest.TestCase):
    def test_auto_deploy_is_valid(self):
        for lv in ALL_LEVELS:
            units = auto_deploy(lv)
            errs = validate(lv, units)
            self.assertEqual(errs, [], f"第 {lv.index} 关自动布阵不合法：{errs}")
            self.assertLessEqual(total_cost(units), lv.budget)
            self.assertGreaterEqual(len(units), 5)

    def test_auto_deploy_has_catapult_when_affordable(self):
        lv = get_level(3)
        kinds = [u["kind"] for u in auto_deploy(lv)]
        self.assertIn("catapult", kinds)

    def test_budget_rejected(self):
        lv = get_level(1)
        units = [{"kind": "giant", "x": 0.0, "z": 0.0},
                 {"kind": "giant", "x": 3.0, "z": 0.0},
                 {"kind": "giant", "x": -3.0, "z": 0.0}]
        self.assertTrue(validate(lv, units))

    def test_overlap_rejected(self):
        lv = get_level(1)
        units = [{"kind": "shield", "x": 0.0, "z": 2.0},
                 {"kind": "shield", "x": 0.0, "z": 2.0}]
        self.assertTrue(any("重叠" in e for e in validate(lv, units)))

    def test_outside_deploy_rejected(self):
        lv = get_level(1)
        units = [{"kind": "militia", "x": 0.0, "z": 40.0}]
        self.assertTrue(any("布阵区" in e for e in validate(lv, units)))


class TestBattle(unittest.TestCase):
    def test_deterministic(self):
        lv = get_level(1)
        units = auto_deploy(lv)
        a = run_level(lv, units, None, record=False)["result"]
        b = run_level(lv, units, None, record=False)["result"]
        self.assertEqual((a["status"], a["time"], a["kills"]), (b["status"], b["time"], b["kills"]))

    def test_all_levels_win_on_easy(self):
        for lv in ALL_LEVELS:
            units = auto_deploy(lv)
            res = run_level(lv, units, get_builtin("quartermaster"), record=False)["result"]
            self.assertTrue(res["win"], f"第 {lv.index} 关没过：{res['reason']}")

    def test_boss_takes_damage(self):
        lv = get_level(5)
        units = auto_deploy(lv)
        world = World(lv, units, commander=get_builtin("quartermaster"), record=False)
        world.run()
        boss = [u for u in world.units if u.kind == "boss"]
        self.assertTrue(boss)
        self.assertLess(boss[0].hp, boss[0].max_hp)

    def test_friendly_fire_explosion(self):
        lv = get_level(1)
        units = [{"kind": "bomber", "x": 0.0, "z": 5.0},
                 {"kind": "militia", "x": 0.0, "z": 5.8}]
        world = World(lv, units, record=False)
        world.step()
        world.explode(0.0, 5.4, 3.5, 70, 20, 0, None)
        self.assertLess(world.units[1].hp, world.units[1].max_hp)


class TestTerrain(unittest.TestCase):
    def test_bridge_blocks_and_breaks(self):
        lv = get_level(2)
        self.assertTrue(lv.terrain.walkable(0.0, 30.0))
        world = World(lv, auto_deploy(lv), record=False)
        self.assertTrue(world.terrain.walkable(0.0, 30.0))
        world.terrain.bridges[0]["broken"] = True
        self.assertFalse(world.terrain.walkable(0.0, 30.0))

    def test_ramp_route(self):
        lv = get_level(3)
        route = lv.terrain.route(0.0, 10.0, 0.0, 50.0, "shield")
        self.assertGreaterEqual(len(route), 3, "上高台应该绕坡道")
        self.assertAlmostEqual(route[1][1], 46.0, places=1)
        # 骑兵走不了西侧碎石坡
        cav = lv.terrain.route(-27.0, 20.0, -27.0, 50.0, "cavalry")
        self.assertTrue(cav[1][0] != -27.0 or cav[0][1] != 32.0)
        inf = lv.terrain.route(-27.0, 20.0, -27.0, 50.0, "shield")
        self.assertAlmostEqual(inf[0][0], -27.0, places=1)

    def test_rubble_ramp_infantry_only(self):
        lv = get_level(3)
        self.assertTrue(lv.terrain.ramp_blocked(-27.0, 38.0, "cavalry"))
        self.assertFalse(lv.terrain.ramp_blocked(-27.0, 38.0, "shield"))
        self.assertFalse(lv.terrain.ramp_blocked(26.0, 38.0, "cavalry"))

    def test_spec_lookup(self):
        self.assertEqual(spec("盾卫").kind, "shield")
        self.assertEqual(spec("militia").cost, 10)
        with self.assertRaises(KeyError):
            spec("不存在的兵")


if __name__ == "__main__":
    unittest.main()
