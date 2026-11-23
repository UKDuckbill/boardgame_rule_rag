from datetime import UTC, datetime

from app.schemas.qa import AiDisclosureMeta, Locale

DEFAULT_AI_NOTICE_KO = (
    "이 답변은 온톨로지 그래프 및 룰북 근거를 바탕으로 AI가 생성한 안내입니다. "
    "실제 플레이 시 함께 표기된 공식 룰북 페이지 및 FAQ 출처를 확인해 주세요."
)

DEFAULT_AI_NOTICE_EN = (
    "This answer is AI-generated from the ontology graph and rulebook citations. "
    "Verify the referenced rulebook pages and official FAQ sources during play."
)


def build_ai_disclosure(
    worker_name: str = "local-subagent-graphrag",
    locale: Locale = "ko",
) -> AiDisclosureMeta:
    """Create standardized AI transparency metadata per 2026 AI Basic Act requirements."""
    return AiDisclosureMeta(
        generated_by_ai=True,
        notice_ko=DEFAULT_AI_NOTICE_KO,
        notice_en=DEFAULT_AI_NOTICE_EN,
        locale=locale,
        generated_at=datetime.now(UTC),
        model_or_worker=worker_name,
    )
