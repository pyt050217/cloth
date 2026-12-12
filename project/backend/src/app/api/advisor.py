"""购衣推荐 API（D29，Shopping Advisor）。

    POST /api/advisor/suggestions   基于本人衣橱生成 3–6 条购衣建议

流程：取本人衣物 → `core.advisor.analyze` 生成结构化画像 → DeepSeek →
`ai.advisor.parse_raw` 结构解析 → `core.advisor.parse_suggestions` 业务校验 →
返回建议。**无副作用**：不写任何表，不修改衣橱。

边界：
- 只读当前用户自己的衣物；绝不读取他人衣橱。
- 衣橱资料不足 → 200 + 空建议 + 明确说明，不强行生成。
- 模型不可用 → 503；输出不合规 → 502；均不返回半份结果。
"""

from __future__ import annotations

from typing import Any

import psycopg
from fastapi import APIRouter, Depends, Request

from app.ai.advisor import AdvisorFormatError, SYSTEM_PROMPT, build_user_prompt, parse_raw
from app.ai.client import (
    ChatMessage,
    ChatRequest,
    Client,
    DeepSeekClient,
    InvalidResponse,
    ModelUnavailable,
)
from app.api.deps import CurrentUser, current_user, get_db
from app.api.errors import (
    ERROR_MODEL_OUTPUT_INVALID,
    ERROR_MODEL_UNAVAILABLE,
    ApiError,
)
from app.core.advisor import (
    AdvisorViolation,
    CATEGORY_LABELS,
    analyze,
    parse_suggestions,
)
from app.db.garments import list_garments

router = APIRouter(prefix="/api/advisor", tags=["advisor"])


def _client(request: Request) -> Client:
    client = getattr(request.app.state, "advisor_client", None)
    if client is None:
        from app.settings import load_deepseek_settings

        client = DeepSeekClient(settings=load_deepseek_settings())
        request.app.state.advisor_client = client
    return client


def _call_model(client: Client, prompt: str) -> str:
    request = ChatRequest(
        messages=(
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(role="user", content=prompt),
        ),
        json_object=True,
    )
    try:
        return client.complete(request).content
    except ModelUnavailable:
        raise ApiError(
            ERROR_MODEL_UNAVAILABLE, "购衣推荐服务暂不可用，请稍后重试"
        ) from None
    except InvalidResponse:
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "模型返回的内容不符合约定格式"
        ) from None


@router.post("/suggestions")
def suggestions(
    request: Request,
    conn: psycopg.Connection = Depends(get_db),
    current: CurrentUser = Depends(current_user),
) -> dict[str, Any]:
    garments = list_garments(conn, user_id=current.user.id)
    profile = analyze(garments)

    payload: dict[str, Any] = {
        "profile": {
            "total": profile.total,
            "by_category": profile.by_category,
            "by_color": profile.by_color,
            "by_warmth": profile.by_warmth,
            "by_fit": profile.by_fit,
            "missing_basic_colors": profile.missing_basic_colors,
        },
        "suggestions": [],
        "note": None,
    }

    if not profile.has_enough_data:
        payload["note"] = (
            "衣橱资料不足（至少需要两类、两件衣物），暂时无法给出有依据的购衣建议。"
            "先补充几件衣物后再试。"
        )
        return payload

    content = _call_model(_client(request), build_user_prompt(profile))
    try:
        raw = parse_raw(content)
        parsed = parse_suggestions(raw, profile=profile)
    except (AdvisorFormatError, AdvisorViolation):
        raise ApiError(
            ERROR_MODEL_OUTPUT_INVALID, "购衣建议不合规，请重试"
        ) from None

    payload["suggestions"] = [
        {
            "name": s.name,
            "category": s.category,
            "category_label": CATEGORY_LABELS[s.category],
            "color": s.color,
            "warmth_level": s.warmth_level,
            "fit": s.fit,
            "priority": s.priority,
            "reason": s.reason,
            "gap": s.gap,
        }
        for s in parsed
    ]
    if not parsed:
        payload["note"] = "根据当前衣橱，没有发现明显需要补充的衣物。"
    return payload


__all__ = ["router"]
