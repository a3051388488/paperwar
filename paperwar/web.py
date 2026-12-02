"""本地游戏服务器：浏览器里布阵、开打、实时下命令。

    python play.py          # 打开浏览器就能玩
"""
from __future__ import annotations

import json
import mimetypes
import os
import random
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .battle import make_result
from .deployment import auto_deploy, normalize, total_cost, validate
from .levels import ALL_LEVELS, get_level
from .sim import DT, World
from .units import PALETTE_ORDER, spec

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")

_sessions = {}
_lock = threading.Lock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


DIFFICULTY = {
    "easy": (0.55, 0.65),
    "normal": (0.70, 0.80),
    "hard": (0.90, 1.00),
}


def unit_meta():
    out = []
    for kind in PALETTE_ORDER:
        s = spec(kind)
        out.append({
            "kind": s.kind, "name": s.name, "cost": s.cost, "hp": s.hp,
            "dmg": s.dmg, "rng": s.rng if not s.ranged else s.rng_max,
            "speed": s.speed, "radius": s.radius, "hits": s.hits,
            "ranged": s.ranged, "color": s.color, "notes": s.notes,
        })
    return out


def level_meta(lv):
    meta = lv.to_meta()
    meta["enemies_preview"] = [
        {"kind": e["kind"], "x": e["x"], "z": e["z"],
         "name": spec(e["kind"]).name, "color": spec(e["kind"]).color}
        for e in lv.enemies
    ]
    meta["items_preview"] = [
        {"kind": it["kind"], "x": it["x"], "z": it["z"],
         "name": it.get("name", ""), "rect": it.get("rect")}
        for it in lv.items if it["kind"] != "bridge"
    ]
    meta["heroes_preview"] = list(lv.heroes)
    return meta


class GameServer:
    def __init__(self):
        self.httpd = None
        self.port = None

    # ---------- API ----------
    def api_meta(self):
        return {
            "levels": [level_meta(lv) for lv in ALL_LEVELS],
            "units": unit_meta(),
        }

    def new_game(self, payload):
        lv = get_level(payload.get("level"))
        units = normalize(payload.get("units") or [])
        errs = validate(lv, units)
        if errs:
            return 400, {"errors": errs}
        hp_s, dmg_s = DIFFICULTY.get(str(payload.get("difficulty") or "easy"), DIFFICULTY["easy"])
        world = World(lv, units, commander=None, record=False,
                      enemy_hp_scale=hp_s, enemy_dmg_scale=dmg_s)
        snap = world.snapshot()
        sid = uuid.uuid4().hex[:12]
        with _lock:
            _sessions[sid] = {"world": world, "level": lv, "units": units,
                              "created": time.time()}
            if len(_sessions) > 24:
                oldest = sorted(_sessions.items(), key=lambda kv: kv[1]["created"])[:8]
                for k, _ in oldest:
                    _sessions.pop(k, None)
        roster = [{
            "id": u.id, "team": u.team, "kind": u.kind, "name": u.spec.name,
            "tag": u.tag, "max_hp": int(u.max_hp), "radius": u.radius,
            "x0": round(u.x, 2), "z0": round(u.z, 2),
        } for u in world.units]
        items = [{
            "id": it.id, "kind": it.kind, "x": round(it.x, 2), "z": round(it.z, 2),
            "hp": it.max_hp, "radius": it.radius, "name": it.name,
            "rect": list(it.rect) if it.rect else None,
        } for it in world.items]
        return 200, {
            "id": sid,
            "level": level_meta(lv),
            "units": roster,
            "items": items,
            "snapshot": snap,
        }

    def step(self, payload):
        sid = payload.get("id")
        sess = _sessions.get(sid)
        if sess is None:
            return 404, {"error": "这一局已经结束了，刷新页面重新开始"}
        world: World = sess["world"]
        if world.status == "running":
            orders = payload.get("orders") or {}
            for uid, order in orders.items():
                try:
                    world.order(int(uid), order)
                except (TypeError, ValueError):
                    continue
            seconds = float(payload.get("seconds") or DT)
            seconds = max(DT, min(0.2, seconds))
            n = max(1, int(round(seconds / DT)))
            for _ in range(n):
                world.step()
                if world.status != "running":
                    break
        snap = world.snapshot()
        result = None
        if world.status != "running":
            result = make_result(sess["level"], sess["units"], world, "玩家")
        return 200, {"snapshot": snap, "status": world.status, "result": result,
                     "time_left": round(max(0.0, world.time_limit - world.t), 2)}

    def order(self, payload):
        sess = _sessions.get(payload.get("id"))
        if sess is None:
            return 404, {"error": "这一局已经结束了"}
        for uid, order in (payload.get("orders") or {}).items():
            try:
                sess["world"].order(int(uid), order)
            except (TypeError, ValueError):
                pass
        return 200, {"ok": True}

    def check(self, payload):
        lv = get_level(payload.get("level"))
        units = normalize(payload.get("units") or [])
        return 200, {"errors": validate(lv, units), "cost": total_cost(units),
                     "count": len(units), "budget": lv.budget, "limit": lv.limit}

    def auto(self, payload):
        lv = get_level(payload.get("level"))
        return 200, {"units": auto_deploy(lv)}

    # ---------- HTTP ----------
    def make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "PaperWar/1.0"

            def log_message(self, fmt, *args):
                pass

            def _send(self, code, body=b"", ctype="application/json; charset=utf-8", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if extra:
                    for k, v in extra.items():
                        self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _json(self, code, obj):
                self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

            def do_GET(self):
                path = urllib.parse.urlparse(self.path).path
                if path == "/api/meta":
                    return self._json(200, outer.api_meta())
                if path == "/favicon.ico":
                    return self._send(204)
                if path == "/":
                    path = "/index.html"
                if path.startswith("/static/"):
                    rel = path[len("/static/"):]
                else:
                    rel = path.lstrip("/")
                rel = rel.replace("\\", "/").lstrip("/")
                if ".." in rel.split("/"):
                    return self._json(403, {"error": "forbidden"})
                full = os.path.join(STATIC, *rel.split("/"))
                if not os.path.isfile(full):
                    return self._json(404, {"error": "not found"})
                ext = os.path.splitext(full)[1].lower()
                with open(full, "rb") as f:
                    data = f.read()
                return self._send(200, data, MIME.get(ext, "application/octet-stream"))

            def do_POST(self):
                path = urllib.parse.urlparse(self.path).path
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    raw = self.rfile.read(length) if length else b"{}"
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except Exception:
                    return self._json(400, {"error": "bad json"})
                try:
                    if path == "/api/new":
                        code, obj = outer.new_game(payload)
                    elif path == "/api/step":
                        code, obj = outer.step(payload)
                    elif path == "/api/order":
                        code, obj = outer.order(payload)
                    elif path == "/api/check":
                        code, obj = outer.check(payload)
                    elif path == "/api/auto":
                        code, obj = outer.auto(payload)
                    else:
                        code, obj = 404, {"error": "not found"}
                except KeyError as exc:
                    code, obj = 400, {"error": f"参数不对：{exc}"}
                except Exception as exc:  # 不要把服务器搞崩
                    import traceback
                    traceback.print_exc()
                    code, obj = 500, {"error": f"服务器出错：{exc}"}
                return self._json(code, obj)

        return Handler

    def start(self, port: int = 0, open_browser: bool = True):
        handler = self.make_handler()
        port = int(port or 0)
        candidates = [port] if port else list(range(8765, 8790))
        last = None
        for p in candidates:
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", p), handler)
                self.port = p
                break
            except OSError as exc:
                last = exc
        if self.httpd is None:
            raise RuntimeError(f"端口被占用：{last}")
        url = f"http://127.0.0.1:{self.port}/"
        print("=" * 56)
        print("  纸上谈兵 · Python 版")
        print(f"  打开浏览器：{url}")
        print("  按 Ctrl+C 结束")
        print("=" * 56)
        if open_browser:
            import webbrowser
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        try:
            self.httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n结束。")
        finally:
            self.httpd.server_close()


def main(port: int = 0, open_browser: bool = True):
    GameServer().start(port, open_browser)
