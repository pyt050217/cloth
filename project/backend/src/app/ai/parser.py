"""结构化输出解析（T2.5.2）。

协议（T2.5.2-R 修订）：
模型**只**输出 `looks`，每套含 `garment_ids` 与 `reason`。
缺项说明 `insufficient_note` 由规则引擎在调用模型**之前**算出（MVD R3），
不依赖模型输出，因此这里既不解析也不返回它。

本模块只负责**格式与结构**：
- JSON 语法是否合法；
- 顶层是否为对象、是否有 `looks`；
- `looks` 是否为数组；
- 每项的 `garment_ids` 是否为非空字符串数组、`reason` 是否为非空字符串。

**不负责**业务验证（那是 T2.5.3）：
- ID 是否属于候选集；
- 品类组合是否合法；
- Look 数量是否超过 3；
- 同套/跨套重复衣物（同套去重已在 `core.looks` 实现，不在此重复）。

解析器不调模型、不碰网络、不碰数据库——它只吃一个字符串。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping


class OutputFormatError(ValueError):
    """模型输出不符合约定的 JSON 结构。"""


@dataclass(frozen=True)
class ParsedLook:
    """一套 Look 的原始结构；`garment_ids` 顺序保留。"""

    garment_ids: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ParsedOutput:
    """解析结果。

    刻意**不含** `insufficient_note`：它由规则引擎计算（MVD R3），
    不属于模型输出协议。
    """

    looks: tuple[ParsedLook, ...]


class LookOutputParser:
    """把 `ChatResponse.content` 解析成 `ParsedOutput`。"""

    def parse(self, content: str) -> ParsedOutput:
        if not isinstance(content, str) or not content.strip():
            raise OutputFormatError("模型返回为空")

        try:
            data = json.loads(content)
        except (ValueError, TypeError) as exc:
            raise OutputFormatError("模型返回的不是合法 JSON") from exc

        if not isinstance(data, Mapping):
            raise OutputFormatError("模型返回的 JSON 顶层必须是对象")

        if "looks" not in data:
            raise OutputFormatError("模型返回缺少 looks 字段")

        raw_looks = data["looks"]
        if not isinstance(raw_looks, list):
            raise OutputFormatError("looks 必须是数组")

        looks = tuple(
            self._parse_look(raw, index) for index, raw in enumerate(raw_looks)
        )
        # 未知字段（含模型自作主张的 insufficient_note）直接忽略：
        # 向前兼容的选择，不让模型多给一个字段就整份失败。
        return ParsedOutput(looks=looks)

    def _parse_look(self, raw: Any, index: int) -> ParsedLook:
        if not isinstance(raw, Mapping):
            raise OutputFormatError(f"looks[{index}] 必须是对象")

        if "garment_ids" not in raw:
            raise OutputFormatError(f"looks[{index}] 缺少 garment_ids")

        raw_ids = raw["garment_ids"]
        if not isinstance(raw_ids, list):
            raise OutputFormatError(f"looks[{index}].garment_ids 必须是数组")
        if not raw_ids:
            raise OutputFormatError(f"looks[{index}].garment_ids 不能为空")
        ids: list[str] = []
        for value in raw_ids:
            if not isinstance(value, str) or not value.strip():
                raise OutputFormatError(
                    f"looks[{index}].garment_ids 必须是非空字符串数组"
                )
            ids.append(value)

        # 协议修订：reason 现在是必需的非空字符串。
        if "reason" not in raw:
            raise OutputFormatError(f"looks[{index}] 缺少 reason")
        reason = raw["reason"]
        if not isinstance(reason, str) or not reason.strip():
            raise OutputFormatError(f"looks[{index}].reason 必须是非空字符串")

        return ParsedLook(garment_ids=tuple(ids), reason=reason)


__all__ = [
    "LookOutputParser",
    "OutputFormatError",
    "ParsedLook",
    "ParsedOutput",
]
