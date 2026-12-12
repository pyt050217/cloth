"""演示 seed 的安全边界（阶段 1）。

只测纯函数/边界，不连库：
- 拒绝写入非 `ai_wardrobe_demo` 的库；
- 演示规格的字段值域合法（category/wash_status/warmth）；
- 演示素材目录存在且每件衣物都有对应照片。

真正的幂等性由脚本自身的 «已存在，已对齐属性» 路径保证，
端到端验证见 `project/docs/demo.md` 的手工步骤。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_demo.py"


def _load():
    import sys

    spec = importlib.util.spec_from_file_location("seed_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # dataclasses 需要在执行前能从 sys.modules 找到模块（Python 3.12 要求）。
    sys.modules["seed_demo"] = module
    spec.loader.exec_module(module)
    return module


def test_seed_refuses_a_database_other_than_the_demo():
    module = _load()

    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            assert "current_database" in sql

        def fetchone(self):
            return ("ai_wardrobe", "ai_wardrobe")

    class _Conn:
        def cursor(self):
            return _Cursor()

    with pytest.raises(SystemExit) as exc:
        module._check_database(_Conn())

    assert exc.value.code == module.EXIT_UNSAFE_DB


def test_seed_accepts_the_demo_database():
    module = _load()

    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return ("ai_wardrobe_demo", "ai_wardrobe")

    class _Conn:
        def cursor(self):
            return _Cursor()

    assert module._check_database(_Conn()) == "ai_wardrobe_demo"


def test_every_demo_garment_has_a_photo_asset():
    module = _load()
    for spec in module.DEMO_GARMENTS:
        path = module.ASSET_DIR / spec.asset
        assert path.is_file(), f"缺少素材：{path}"
        assert path.stat().st_size > 0


def test_demo_garments_cover_all_categories_and_a_wash_state():
    module = _load()
    categories = {spec.category for spec in module.DEMO_GARMENTS}
    assert categories == {"top", "bottom", "dress", "shoes"}
    assert {spec.wash_status for spec in module.DEMO_GARMENTS} == {
        "available",
        "needs_wash",
    }


def test_demo_garment_values_match_schema_constraints():
    module = _load()
    for spec in module.DEMO_GARMENTS:
        assert spec.category in {"top", "bottom", "dress", "shoes"}
        assert spec.wash_status in {"available", "needs_wash"}
        assert 1 <= spec.warmth_level <= 5
        assert spec.name.strip()
        assert spec.color.strip()
