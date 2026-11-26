from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.agent.judge import JudgeValidator
from app.agent.llm_client import AnthropicLlmClient, QaPromptBudgeter, estimate_tokens
from app.agent.retriever import LocalGraphRagSynthesizer
from app.core.config import Settings
from app.graph.memory_repo import InMemoryGraphRepository
from app.schemas.qa import ChatTurn, DensityMode, QueryPayload

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
ONTOLOGY_DIR = DATA_DIR / "ontology"


def _build_quacks_query(history_chars: int = 0) -> QueryPayload:
    recent_history: list[ChatTurn] = []
    if history_chars > 0:
        unit = "이전 대화에서 하얀 칩과 호박 칩 효과를 길게 논의했습니다. "
        per_turn = (unit * (4000 // len(unit) + 1))[:4000]
        turns_needed = min(20, max(2, (history_chars + len(per_turn) - 1) // len(per_turn)))
        recent_history = [
            ChatTurn(role="user" if i % 2 == 0 else "assistant", content=per_turn)
            for i in range(turns_needed)
        ]
    return QueryPayload(
        query_id="q-llm-budget-1",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        player_count=3,
        edition="Korean 2nd",
        expansion_ids=["herb_witches"],
        slide_id="qck_act_1",
        linked_node_ids=["qck:mech:pot_draw"],
        density_mode=DensityMode.DENSE,
        locale="ko",
        recent_history=recent_history,
        question="하얀 칩 8이 되어서 폭발했는데 플라스크를 쓸 수 있나요?",
    )


def test_qa_prompt_budgeter_enforces_5000_input_token_cap() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    query = _build_quacks_query(history_chars=80_000)
    context = synthesizer.retrieve(query)

    budgeter = QaPromptBudgeter(max_input_tokens=5000, similarity_threshold=0.72)
    prompt = budgeter.build(query, context)

    assert prompt.estimated_input_tokens <= 5000
    assert estimate_tokens(prompt.system_prompt) + estimate_tokens(prompt.user_prompt) <= 5000
    assert prompt.trimmed_history_turns >= 1
    assert "qck:exc:explosion_over_seven" in prompt.user_prompt


@pytest.mark.asyncio
async def test_anthropic_llm_client_caps_output_logs_usage_and_escalates_once(
    tmp_path: Path,
) -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)
    query = _build_quacks_query()
    context = synthesizer.retrieve(query)

    seen_calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_calls.append(body)
        if len(seen_calls) == 1:
            # First call returns empty mechanics -> fails JudgeValidator -> triggers 1 escalation
            text = json.dumps({"mechanics": "", "delta": None, "used_node_ids": []})
            usage = {
                "input_tokens": 1200,
                "output_tokens": 45,
                "cache_creation_input_tokens": 600,
                "cache_read_input_tokens": 0,
            }
        else:
            text = json.dumps(
                {
                    "mechanics": (
                        "- 폭발(하얀 칩 합계 8 이상) 직전에는 플라스크를 사용할 수 없습니다."
                    ),
                    "delta": "- 예외: 7 이하일 때만 플라스크로 직전 하얀 칩을 되돌릴 수 있습니다.",
                    "used_node_ids": [
                        "qck:exc:explosion_over_seven",
                        "qck:ruling:flask_white_only",
                    ],
                },
                ensure_ascii=False,
            )
            usage = {
                "input_tokens": 1350,
                "output_tokens": 180,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 600,
            }
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": text}], "usage": usage},
        )

    settings = Settings(
        app_env="test",
        internal_api_token="test-internal-token",
        data_dir=tmp_path,
        anthropic_api_key="test-key-local",
        llm_qa_model="claude-haiku-4-5-20251001",
        llm_escalation_model="claude-sonnet-4-5-20250929",
        llm_qa_max_input_tokens=5000,
        llm_qa_max_output_tokens=1500,
    )
    client = AnthropicLlmClient(
        settings=settings,
        transport=httpx.MockTransport(handler),
    )

    answer = await client.generate_qa_answer_with_escalation(
        query=query,
        context=context,
        synthesizer=synthesizer,
        judge=judge,
    )

    assert len(seen_calls) == 2
    assert seen_calls[0]["max_tokens"] <= 1500
    assert seen_calls[1]["max_tokens"] <= 1500
    assert seen_calls[0]["model"] == "claude-haiku-4-5-20251001"
    assert seen_calls[1]["model"] == "claude-sonnet-4-5-20250929"
    assert seen_calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}  # type: ignore[index]
    assert answer.judge_passed is True
    assert answer.condition_label_ko == "3인 · Korean 2nd · 확장 1종 포함"

    ledger_path = settings.queue_dir / "llm_usage.jsonl"
    lines = ledger_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    first_rec = json.loads(lines[0])
    second_rec = json.loads(lines[1])
    assert first_rec["purpose"] == "qa_primary"
    assert first_rec["cache_creation_tokens"] == 600
    assert first_rec["estimated_cost_krw"] > 0
    assert second_rec["purpose"] == "qa_escalation"
    assert second_rec["cache_read_tokens"] == 600
