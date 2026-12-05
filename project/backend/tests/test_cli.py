"""W10 Core CLI 测试：CLI-01～CLI-06（只读本地输入，不连共享数据库）。

追溯：``weeks/week09/test-plan.md`` §3.3 与 §2.2.2，测试路径名与用例行一致：

- CLI-01 ``tests/test_cli.py::test_garment_check_ok``
- CLI-02 ``::test_garment_check_missing_field``
- CLI-03 ``::test_candidate_list_filters``
- CLI-04 ``::test_candidate_list_bad_location``
- CLI-05 ``::test_outfit_validate_rejects_out_of_set``
- CLI-06 ``::test_outfit_validate_complete``
- CLI-09 ``::test_candidate_list_uses_current_location``（2026-12-04 新增，修补
  ``current_location_id → 候选地点`` 的覆盖漏洞）

期望值来自 PRD 原文与 test-plan，不由被 CLI 调用生成：
- CLI-01/02：PRD §6.1 ``WardrobeItem`` 必填列（与 C-01 同规则）；
- CLI-03：PRD §4.1/§4.2（用户/地点/状态三重过滤 + 待洗单列）；
- CLI-04：PRD §2.3「仅允许选择已有的衣橱地点标识」（与 C-12 同规则）；
- CLI-05/06：PRD §4.3（越界 ID 整份拒绝）与 §5.1（完整 Look 结构，与 C-09/C-10 同规则）；
- CLI-09：F-CLI-08（``candidate list`` 省略 ``--location`` 时由
  ``current_location_id`` 决定候选地点）+ PRD §4.2 条件 3。

**输入格式（项目负责人冻结，见 test-plan §2.2.3 与附录 C.2/C.5）：**
- 夹具 JSON 顶层为 ``{"users": [...], "locations": [...], "items": [...]}``：
  - ``users[]``：``{"user_id", "current_location_id"}``。夹具结构由
    F-CLI-07 定义并被 F-CLI-08 复用；``current_location_id`` 是该用户的
    **当前衣橱地点**，地点来源规则分别由 F-CLI-07（``outfit validate``）与
    F-CLI-08（``candidate list``）规定；
  - ``locations[]``：``{"location_id", "name", "user_id"}``。此处的
    ``location_id`` 是**衣橱地点实体自身的主键**，与衣物上的地点外键
    语义不同，不得混用（F-CLI-FIELD）；
  - ``items[]``：``item_id, user_id, wardrobe_location_id, name, category,
    confirmed, status, deleted_at``。衣物所属地点统一用
    ``wardrobe_location_id``（F-CLI-FIELD）；``deleted_at`` 可空，
    非空表示已软删除、不得进入候选集（F-CLI-DELETE）。
- ``outfit validate`` 的 Look JSON 为角色到 ``item_id`` 的对象，如
  ``{"top": "A-TOP-01", "bottom": "A-BOT-01", "shoes": "A-SHOE-01"}``。
- ``garment check`` 的衣物 JSON 沿用 PRD §6.1 ``WardrobeItem`` 模型字段
  ``wardrobe_location_id``（与 C-01 的 Core 输入一致）。

> **文档引用订正：** ``WardrobeItem`` 字段表在 PRD **§6.1**（PRD.md:233–249），
> 不是 §7.1（§7.1 是 ``get_weather_forecast``）。文件名与本文件此前写作
> “§7.1”的引用一并订正为 §6.1，PRD 本身未修改。

**执行方式：** 一律真实子进程 ``python -m app …``（``sys.executable``），
``cwd`` 固定为后端根目录，严格区分 ``returncode`` / ``stdout`` / ``stderr``。
不 mock CLI，不连接任何数据库，所有输入文件由 ``tmp_path`` 创建。

**不作断言的未冻结项：** stdout 的展示格式与成功文案（Q-CLI-02）、失败退出码
的具体数值（Q-CLI-02，故只断言“非 0”）、错误信息的具体措辞（Q-CLI-03）。
因此本文件只断言可观察的数据事实（退出码类别、通道分离、是否点名具体
字段名 / 地点 ID / 越界 ID、是否含 ``complete``），不断言精确文案。

Red 阶段说明：``garment check`` / ``candidate list`` / ``outfit validate``
子命令均尚未实现，当前失败应为 argparse ``unrecognized arguments``（退出码 2）
——如实记录为“CLI 接口未实现”，不伪装成业务断言失败，也不使用 skip/xfail。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# 后端根目录：tests/ 的上一级，即 `python -m app` 的工作目录。
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    """用当前解释器真实执行 ``python -m app <args>``。"""
    return subprocess.run(
        [sys.executable, "-m", "app", *args],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
    )


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# --- 输入夹具（test-plan §3.1 / §3.3；纯本地文件） -----------------------


def _valid_garment() -> dict:
    """PRD §6.1 必填齐全的衣物（用户可填项；不含系统生成列）。"""
    return {
        "name": "白衬衫",
        "category": "top",
        "wardrobe_location_id": "wardrobe-main",
        "status": "available",
        "confirmed": True,
    }


def _candidate_fixture() -> dict:
    """CLI-03/05/06 共用夹具：U-A 主衣橱 + 跨地点 + 跨用户 + 待洗 + 已删除。

    结构由负责人冻结（test-plan §2.2.3 / §C.5）：

    - ``users[]`` 的 ``current_location_id`` 是该用户的当前衣橱地点
      （夹具结构 F-CLI-07；地点来源规则按命令分别见 F-CLI-07/F-CLI-08），
      故 U-A 的当前地点是 ``wardrobe-main``；
    - 衣物的地点统一写 ``wardrobe_location_id``（F-CLI-FIELD）；
    - ``deleted_at`` 可空（F-CLI-DELETE），``A-DEL-01`` 故意设为非空，
      用于验证已删除衣物不进入候选集。

    U-A 当前地点 ``wardrobe-main`` 内的合法候选恰为 5 件：
    A-TOP-01、A-BOT-01、A-SHOE-01、A-OUT-01、A-DRESS-01。
    反例：``A-OTHER-LOC-01``（跨地点）、``B-TOP-01``（跨用户）、
    ``A-WASH-01``（needs_wash）、``A-DEL-01``（已删除）。
    """
    return {
        "users": [
            {"user_id": "U-A", "current_location_id": "wardrobe-main"},
            {"user_id": "U-B", "current_location_id": "wardrobe-main"},
        ],
        "locations": [
            {"location_id": "wardrobe-main", "name": "主衣橱", "user_id": "U-A"},
            {"location_id": "travel-box", "name": "旅行箱", "user_id": "U-A"},
        ],
        "items": [
            _fixture_item("A-TOP-01", "U-A", "wardrobe-main", "top", "available"),
            _fixture_item("A-BOT-01", "U-A", "wardrobe-main", "bottom", "available"),
            _fixture_item("A-SHOE-01", "U-A", "wardrobe-main", "shoes", "available"),
            _fixture_item("A-OUT-01", "U-A", "wardrobe-main", "outerwear", "available"),
            _fixture_item("A-DRESS-01", "U-A", "wardrobe-main", "dress", "available"),
            _fixture_item("A-OTHER-LOC-01", "U-A", "travel-box", "top", "available"),
            _fixture_item("B-TOP-01", "U-B", "wardrobe-main", "top", "available"),
            _fixture_item("A-WASH-01", "U-A", "wardrobe-main", "outerwear", "needs_wash"),
            _fixture_item(
                "A-DEL-01",
                "U-A",
                "wardrobe-main",
                "top",
                "available",
                deleted_at="2026-11-30",
            ),
        ],
    }


def _fixture_item(
    item_id: str,
    user_id: str,
    wardrobe_location_id: str,
    category: str,
    status: str,
    *,
    deleted_at: str | None = None,
) -> dict:
    """按负责人冻结的夹具字段名构造一件衣物。

    地点键为 ``wardrobe_location_id``（F-CLI-FIELD）；``deleted_at=None``
    表示未删除（F-CLI-DELETE）。

    ``deleted_at`` 的具体字符串格式（此处为 ``"YYYY-MM-DD"``）**仅为本测试
    夹具采用的表示方式**，PRD §6.1 只规定该列为 ``datetime/null``，未规定
    字符串格式，故不得将本格式表述为 PRD 已冻结的业务规则。
    """
    return {
        "item_id": item_id,
        "user_id": user_id,
        "wardrobe_location_id": wardrobe_location_id,
        "name": item_id,
        "category": category,
        "confirmed": True,
        "status": status,
        "deleted_at": deleted_at,
    }


# --- CLI-01：合法衣物检查成功 --------------------------------------------


def test_garment_check_ok(tmp_path):
    """CLI-01：合法衣物 → 退出码 0，stdout 有成功输出，stderr 为空。

    独立依据（PRD §6.1）：必填项齐全即校验通过，CLI 应成功退出且不向
    stderr 输出错误。成功文案未冻结（Q-CLI-02），故只断言 stdout 非空
    （确实有成功输出），不断言具体措辞。
    """
    garment = _write_json(tmp_path / "good.json", _valid_garment())

    result = _run_cli("garment", "check", str(garment))

    # §5.3：成功路径先排除 argparse 噪声，区分“子命令未实现”与“校验未通过”。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode == 0
    assert result.stdout.strip() != ""
    assert result.stderr == ""


# --- CLI-02：缺 category 被拒绝 ------------------------------------------


def test_garment_check_missing_field(tmp_path):
    """CLI-02：缺 ``category`` → 非 0，stderr 点名该字段，无 Traceback，stdout 空。

    独立依据（PRD §6.1 + C-01）：``category`` 必填，缺失须明确报出。失败
    退出码的具体数值未冻结（Q-CLI-02），故只断言“非 0”。stderr 必须点名
    ``category`` 这一**数据字段名**（非文案）；同时不得出现 Python
    Traceback（业务拒绝不是崩溃）。
    """
    payload = _valid_garment()
    del payload["category"]
    garment = _write_json(tmp_path / "bad.json", payload)

    result = _run_cli("garment", "check", str(garment))

    # test-plan §5.3：先排除“子命令未实现导致的 unrecognized arguments”噪声，
    # 否则本用例可能在子命令缺失时假通过。放在业务断言之前，使 Red 阶段的
    # 失败原因直接可读（结构性 Red），而不是看起来像业务断言失败。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode != 0
    assert "category" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


# --- CLI-03：夹具过滤候选 ------------------------------------------------


def test_candidate_list_filters(tmp_path):
    """CLI-03：只返回 U-A 主衣橱 available 衣物；待洗单列；不连共享 DB。

    独立依据（PRD §4.2 五条件 + §4.1）：候选必须同时属于当前用户、已确认、
    当前地点、``available``、未删除。故 ``A-OTHER-LOC-01``（跨地点）、
    ``B-TOP-01``（跨用户）、``A-DEL-01``（``deleted_at`` 非空）必须缺席；
    ``A-WASH-01`` 属待洗，单独返回而不得混入正常候选。此用例只用
    ``--fixture`` 指定的本地文件，不传任何数据库参数，因此实现不可能读到
    共享数据库（AUTH-2）。

    输出格式未冻结，故只断言“各 ID 是否出现在 stdout”这一数据事实，不解析
    分区样式；``A-WASH-01`` 出现在输出即证明它被单独返回。
    """
    fixture = _write_json(tmp_path / "fixture.json", _candidate_fixture())

    result = _run_cli(
        "candidate",
        "list",
        "--location",
        "wardrobe-main",
        "--fixture",
        str(fixture),
        "--fixture-user",
        "U-A",
    )

    # §5.3：成功路径先排除 argparse 噪声。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode == 0
    stdout = result.stdout
    for item_id in ("A-TOP-01", "A-BOT-01", "A-SHOE-01", "A-OUT-01", "A-DRESS-01"):
        assert item_id in stdout, f"主衣橱合法衣物 {item_id} 应出现"
    assert "A-OTHER-LOC-01" not in stdout, "跨地点衣物不得出现"
    assert "B-TOP-01" not in stdout, "跨用户衣物不得出现"
    assert "A-DEL-01" not in stdout, "已软删除衣物不得出现（PRD §4.2 条件 5）"
    assert "A-WASH-01" in stdout, "待洗衣物应单独返回"


# --- CLI-04：无效地点被拒绝 ----------------------------------------------


def test_candidate_list_bad_location(tmp_path):
    """CLI-04：不存在的地点 → 非 0，stderr 点名该地点，无 Traceback。

    独立依据（PRD §2.3 + C-12）：MVP 只允许选择已有地点标识，未知 ID 必须
    被拒绝并给出可读原因。stderr 必须点名 ``nope`` 这一**数据标识**，表明
    拒绝针对的是该地点本身（而非其他错误）；措辞与退出码数值未冻结。
    """
    fixture = _write_json(tmp_path / "fixture.json", _candidate_fixture())

    result = _run_cli(
        "candidate",
        "list",
        "--location",
        "nope",
        "--fixture",
        str(fixture),
        "--fixture-user",
        "U-A",
    )

    assert result.returncode != 0
    assert "nope" in result.stderr
    assert "Traceback" not in result.stderr
    # 关键：argparse 的 “unrecognized arguments: … nope …” 也会打印 nope，
    # 若不排除，子命令未实现时本用例会以假通过（§5.3）。
    assert "unrecognized arguments" not in result.stderr


# --- CLI-05：越界 ID 被拒绝 ----------------------------------------------


def test_outfit_validate_rejects_out_of_set(tmp_path):
    """CLI-05：Look 含候选集外 ``B-TOP-01`` → 非 0，stderr 点名该越界 ID。

    独立依据（PRD §4.3 + C-09）：Look 中每个 ID 必须属于本次候选集，任一
    越界即整份无效。``B-TOP-01`` 属 U-B，即便地点同为 ``wardrobe-main`` 也
    不在 U-A 的候选内（PRD §4.2 条件 1），故 CLI 必须拒绝并点名该 ID
    （数据事实，非文案）。退出码数值未冻结，只断言非 0；不得出现 Traceback。

    调用形式按 test-plan §2.2.3（Q-CLI-06 + F-CLI-07 冻结）：
    ``outfit validate <path> --fixture <file> --fixture-user U-A``。
    **不使用** ``--location``——当前地点由夹具中 U-A 的
    ``current_location_id`` 决定（F-CLI-07，仅覆盖 ``outfit validate``）。

    反推防护：候选集由 CLI 从同一份夹具独立生成；若实现改为“把 Look 中的
    ID 当作候选集”，则本用例会错误地放行 ``B-TOP-01`` 而使退出码变 0，
    测试随之失败——即本断言同时证明候选集不是从 Look 反推的。
    """
    fixture = _write_json(tmp_path / "fixture.json", _candidate_fixture())
    look = _write_json(
        tmp_path / "look.json",
        {"top": "A-TOP-01", "bottom": "A-BOT-01", "shoes": "B-TOP-01"},
    )

    result = _run_cli(
        "outfit",
        "validate",
        str(look),
        "--fixture",
        str(fixture),
        "--fixture-user",
        "U-A",
    )

    # §5.3：先排除 argparse 噪声，保证 Red 阶段的失败原因可读。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode != 0
    assert "B-TOP-01" in result.stderr
    assert "Traceback" not in result.stderr


# --- CLI-06：完整 Look 验证成功 ------------------------------------------


def test_outfit_validate_complete(tmp_path):
    """CLI-06：完整合法 Look（方案 A）→ 退出码 0，输出含 ``complete``。

    独立依据（PRD §5.1 + C-10）：``{top, bottom, shoes}`` 满足方案 A，判定为
    完整。三件 ID 均属 U-A 当前地点 ``wardrobe-main`` 的合法候选，故除结构
    完整外还通过了候选集校验。CLI-06 要求 stdout 含 ``complete`` 且不含
    ``incomplete``：后者含有前者的子串，若不显式排除，输出 ``incomplete``
    时本用例会假通过。其余措辞未冻结，用大小写归一比较避免绑定未冻结的
    展示大小写。

    同 CLI-05：使用**同一** ``_candidate_fixture()`` 构造机制、``--fixture``
    与 ``--fixture-user U-A``，**不使用** ``--location``。

    反推防护：若实现从 Look 反推候选集，CLI-05 会放行越界 ID 而失败；两条
    用例共用同一候选来源，故“拒绝越界 / 接受合法”是对称可比的。
    """
    fixture = _write_json(tmp_path / "fixture.json", _candidate_fixture())
    look = _write_json(
        tmp_path / "good.json",
        {"top": "A-TOP-01", "bottom": "A-BOT-01", "shoes": "A-SHOE-01"},
    )

    result = _run_cli(
        "outfit",
        "validate",
        str(look),
        "--fixture",
        str(fixture),
        "--fixture-user",
        "U-A",
    )

    # §5.3：成功路径同样要排除 argparse 噪声——否则“子命令未实现（退出码 2）”
    # 与“校验未通过”在只看 returncode 时无法区分。此处显式声明前置条件：
    # 参数解析必须已成功，后续失败才可归因于业务。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode == 0
    normalized = result.stdout.lower()
    assert "complete" in normalized
    # "incomplete" 含有 "complete" 子串；不排除它会让 incomplete 输出假通过。
    assert "incomplete" not in normalized


# --- CLI-09：current_location_id 决定候选地点（覆盖漏洞修复） -------------


def _two_location_fixture() -> dict:
    """CLI-09 专用夹具：U-A 的两个地点各放**可区分**的衣物。

    与 ``_candidate_fixture()`` 同一结构（test-plan §2.2.3），但把
    ``current_location_id`` 指向 ``travel-box``，并让两个地点各自持有
    完全不重叠的衣物 ID，使“候选来自哪个地点”成为可观察事实：

    - ``wardrobe-main``：``MAIN-TOP-01``、``MAIN-BOT-01``、``MAIN-SHOE-01``
    - ``travel-box``：``TRAVEL-TOP-01``、``TRAVEL-BOT-01``、``TRAVEL-SHOE-01``

    两个地点都属 U-A、衣物都是 ``available`` + ``confirmed`` + 未删除，
    因此**唯一能决定候选集合的变量只有 ``current_location_id``**。
    """
    return {
        "users": [
            {"user_id": "U-A", "current_location_id": "travel-box"},
        ],
        "locations": [
            {"location_id": "wardrobe-main", "name": "主衣橱", "user_id": "U-A"},
            {"location_id": "travel-box", "name": "旅行箱", "user_id": "U-A"},
        ],
        "items": [
            _fixture_item("MAIN-TOP-01", "U-A", "wardrobe-main", "top", "available"),
            _fixture_item("MAIN-BOT-01", "U-A", "wardrobe-main", "bottom", "available"),
            _fixture_item("MAIN-SHOE-01", "U-A", "wardrobe-main", "shoes", "available"),
            _fixture_item("TRAVEL-TOP-01", "U-A", "travel-box", "top", "available"),
            _fixture_item("TRAVEL-BOT-01", "U-A", "travel-box", "bottom", "available"),
            _fixture_item("TRAVEL-SHOE-01", "U-A", "travel-box", "shoes", "available"),
        ],
    }


def test_candidate_list_uses_current_location(tmp_path):
    """CLI-09：候选地点由夹具 ``users[].current_location_id`` 决定。

    独立依据：
    - **F-CLI-08**（test-plan §C.5，2026-12-04 补充冻结）：``candidate list``
      省略 ``--location`` 时，使用夹具用户的 ``current_location_id`` 确定
      当前候选地点，**不跨地点合并**候选；
    - **PRD §4.2 条件 3**：``item.wardrobe_location_id`` 必须等于用户本次
      明确选择的地点 ID；本用例中“本次选择的地点”即 ``current_location_id``。

    本用例修补的覆盖漏洞：CLI-03 用显式 ``--location wardrobe-main``，
    而 CLI-05/06 虽走夹具推导，其夹具里 ``current_location_id`` 与
    ``locations[0]`` 恰好同为 ``wardrobe-main``——因此**“实现完全忽略
    ``current_location_id``、硬取第一个地点”时既有 6 条 CLI 测试仍全绿**。
    本用例把 ``current_location_id`` 指向 ``travel-box``（``locations`` 数组
    中**不是**第一个），并让两个地点衣物完全不重叠，使该缺陷无法隐藏。

    **不传 ``--location``**：若实现要求显式地点参数，本条会以非 0 退出或
    用法错误暴露，而不是被改写成“显式指定 travel-box”的等价测试——那会
    让本用例失去意义（它要证的正是**该参数不是地点来源**）。

    输出格式未冻结（Q-CLI-02），故只断言各 ID 是否出现在 stdout 这一数据
    事实。
    """
    fixture = _write_json(tmp_path / "fixture.json", _two_location_fixture())

    result = _run_cli(
        "candidate",
        "list",
        "--fixture",
        str(fixture),
        "--fixture-user",
        "U-A",
    )

    # §5.3：先排除 argparse 噪声，使 Red 阶段失败原因可读（结构性 Red）。
    assert "unrecognized arguments" not in result.stderr
    assert result.returncode == 0
    stdout = result.stdout

    for item_id in ("TRAVEL-TOP-01", "TRAVEL-BOT-01", "TRAVEL-SHOE-01"):
        assert item_id in stdout, f"current_location_id=travel-box 的 {item_id} 应出现"

    for item_id in ("MAIN-TOP-01", "MAIN-BOT-01", "MAIN-SHOE-01"):
        assert item_id not in stdout, (
            f"{item_id} 属 wardrobe-main，不得出现在 travel-box 的候选里"
            "（F-CLI-08：candidate list 省略 --location 时不跨地点合并）"
        )
