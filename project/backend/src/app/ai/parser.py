"""结构化输出解析（T2.5.2）。

只负责**格式与结构**：
- JSON 语法是否合法；
- 顶层是否为对象、是否有 `looks`；
- `looks` 是否为非空/可为空的数组；
- 每项的 `garment_ids` 是否为字符串数组、`reason` 是否为字符串或缺失。

**不负责**业务验证（那是 T2.5.3）：
- ID 是否属于候选集；
- 品类组合是否合法；
- Look 数量是否超过 3；
- 是否满足三套的业务一致性。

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
    reason: str | None = None


@dataclass(frozen=True)
class ParsedOutput:
    looks: tuple[ParsedLook, ...]
    insufficient_note: str | None = None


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

        note = data.get("insufficient_note")
        if note is not None and not isinstance(note, str):
            raise OutputFormatError("insufficient_note 必须是字符串或 null")

        # 未知字段直接忽略：这是向前兼容的选择，不让模型多给一个字段就失败。
        return ParsedOutput(looks=looks, insufficient_note=note)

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

        reason = raw.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise OutputFormatError(f"looks[{index}].reason 必须是字符串或缺失")

        return ParsedLook(garment_ids=tuple(ids), reason=reason)


__all__ = [
    "LookOutputParser",
    "OutputFormatError",
    "ParsedLook",
    "ParsedOutput",
]
