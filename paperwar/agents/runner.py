"""加载用户自己写的指挥程序（一个 .py 文件）。"""
from __future__ import annotations

import importlib.util
import os
import sys
import traceback
from typing import Optional

from .base import Commander


class LoadError(RuntimeError):
    pass


def load_commander_file(path: str) -> Commander:
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise LoadError(f"找不到文件：{path}")
    name = "user_commander_" + str(abs(hash(path)) % 10_000_000)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise LoadError(f"加载不了：{path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        raise LoadError("指挥程序导入出错：\n" + traceback.format_exc())
    if hasattr(mod, "make_commander"):
        cm = mod.make_commander()
        if isinstance(cm, Commander):
            return cm
    best = None
    for obj in vars(mod).values():
        if isinstance(obj, type) and issubclass(obj, Commander) and obj is not Commander:
            if obj.__module__ != mod.__name__:
                continue
            best = obj
            break
    if best is None:
        raise LoadError("文件里没有 Commander 的子类，也没有 make_commander()")
    return best()


def describe_commander(cm: Optional[Commander]) -> str:
    if cm is None:
        return "只摆阵（默认行为）"
    try:
        return cm.describe()
    except Exception:
        return getattr(cm, "name", "指挥官")
