"""指挥程序接口。

写一个指挥程序只要继承 Commander，实现 on_tick(game)，返回
{单位 id: 指令}。指令是普通 dict，所以也能从 JSON / LLM 里来。

    from paperwar.agents.base import Commander, attack, move, hold

    class MyBot(Commander):
        name = "我的机器人"
        def on_tick(self, game):
            orders = {}
            for u in game.allies(0):
                target = game.nearest_enemy(u.x, u.z, 0)
                if target:
                    orders[u.id] = attack(target.id)
            return orders

game 是只读快照：game.units / game.items / game.boss / game.time_left /
game.map / game.events / game.height_at / game.walkable / game.in_score_zone。
"""
from __future__ import annotations


class Commander:
    name = "指挥官"
    team = 0

    def on_start(self, game):
        """开打前调用一次，game 是初始快照。"""

    def on_tick(self, game):
        """每 0.1 秒调用一次，返回 {unit_id: 指令}。"""
        return {}

    def describe(self) -> str:
        return self.name


# ---- 指令构造函数：返回普通 dict，方便序列化 ----
def move(u, x, z):
    return {"order": "move", "x": round(float(x), 2), "z": round(float(z), 2)}


def move_straight(u, x, z):
    return {"order": "move_straight", "x": round(float(x), 2), "z": round(float(z), 2)}


def attack(u, target_id):
    return {"order": "attack", "target": int(target_id)}


def hold(u):
    return {"order": "hold"}


def free(u):
    return {"order": "free"}


def aim(u, x, z):
    return {"order": "aim", "x": round(float(x), 2), "z": round(float(z), 2)}


def detonate(u):
    return {"order": "detonate"}


def push(u, item_id):
    return {"order": "push", "target": int(item_id)}


class FunctionCommander(Commander):
    """把一个函数包成指挥官，方便快速试招。"""

    def __init__(self, fn, name="函数指挥官"):
        self.fn = fn
        self.name = name

    def on_tick(self, game):
        return self.fn(game) or {}


class LLMCommander(Commander):
    """占位基类，真正的实现在 agents/llm.py。"""

    def __init__(self, *args, **kwargs):
        self.name = "LLM 指挥官"
