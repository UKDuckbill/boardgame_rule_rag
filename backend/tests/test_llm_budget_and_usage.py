from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.agent.judge import JudgeValidator
from app.agent.llm_client import (
    AnthropicLlmClient,
    QaPromptBudgeter,
    estimate_anthropic_cost,
    estimate_tokens,
)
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


def test_haiku_5_5_unit_cost_and_exact_model_pricing() -> None:
    usd, krw = estimate_anthropic_cost(
        model="claude-haiku-5-5",
        input_tokens=5000,
        output_tokens=1500,
        usd_to_krw=1400.0,
    )
    assert usd == pytest.approx(0.00125)
    assert krw == pytest.approx(1.75)

    # Older Haiku 4.5 ID is 10x more expensive than 5.5 -> model ID must alter cost cleanly
    _, krw_45 = estimate_anthropic_cost(
        model="claude-haiku-4-5-20251001",
        input_tokens=5000,
        output_tokens=1500,
        usd_to_krw=1400.0,
    )
    assert krw_45 == pytest.approx(17.5)

    # Unknown model name containing "haiku" must NOT match substring pricing; falls back to max rate
    _, krw_unknown = estimate_anthropic_cost(
        model="custom-haiku-unknown-v99",
        input_tokens=5000,
        output_tokens=1500,
        usd_to_krw=1400.0,
    )
    _, krw_max = estimate_anthropic_cost(
        model="claude-sonnet-4-5-20250929",
        input_tokens=5000,
        output_tokens=1500,
        usd_to_krw=1400.0,
    )
    assert krw_unknown == krw_max


@pytest.mark.asyncio
async def test_anthropic_llm_client_caps_output_and_never_escalates_qa_on_judge_fail(
    tmp_path: Path,
) -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)
    query = _build_quacks_query()
    context = synthesizer.retrieve(query)

    seen_calls: list[dict[str, object]] = []
    return_empty = True

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_calls.append(body)
        if return_empty:
            text = json.dumps(
                {"conclusion": "", "mechanics": "", "delta": None, "used_node_ids": []}
            )
            usage = {
                "input_tokens": 1200,
                "output_tokens": 45,
                "cache_creation_input_tokens": 600,
                "cache_read_input_tokens": 0,
            }
        else:
            text = json.dumps(
                {
                    "conclusion": (
                        "하얀 칩 합계가 7 이하일 때만 플라스크로 직전 하얀 칩을 되돌릴 수 있으며, "
                        "합계 8 이상으로 폭발하면 플라스크를 쓸 수 없습니다."
                    ),
                    "other_count_notes": [],
                    "mechanics": "",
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
        llm_qa_max_input_tokens=5000,
        llm_qa_max_output_tokens=1500,
    )
    assert settings.llm_qa_model == "claude-haiku-5-5"
    assert settings.llm_ingest_model == "claude-haiku-5-5"
    client = AnthropicLlmClient(
        settings=settings,
        transport=httpx.MockTransport(handler),
    )

    # 1. Judge fail MUST make exactly 1 LLM call (zero escalation on Q&A) so quota refunds
    failed_answer = await client.generate_qa_answer(
        query=query,
        context=context,
        synthesizer=synthesizer,
        judge=judge,
    )
    assert len(seen_calls) == 1
    assert failed_answer.judge_passed is False
    assert seen_calls[0]["max_tokens"] <= 1500
    assert seen_calls[0]["model"] == "claude-haiku-5-5"
    assert seen_calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}  # type: ignore[index]

    # 2. Valid primary Haiku 5.5 Q&A succeeds on first call with exact condition labels
    return_empty = False
    ok_answer = await client.generate_qa_answer(
        query=query,
        context=context,
        synthesizer=synthesizer,
        judge=judge,
    )
    assert len(seen_calls) == 2
    assert ok_answer.judge_passed is True
    assert ok_answer.condition_label_ko == "3인 · Korean 2nd · 확장 1종 포함"

    ledger_path = settings.queue_dir / "llm_usage.jsonl"
    lines = ledger_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    first_rec = json.loads(lines[0])
    second_rec = json.loads(lines[1])
    assert first_rec["purpose"] == "qa_primary"
    assert first_rec["model"] == "claude-haiku-5-5"
    assert first_rec["cache_creation_tokens"] == 600
    assert first_rec["estimated_cost_krw"] > 0
    assert second_rec["purpose"] == "qa_primary"
    assert second_rec["cache_read_tokens"] == 600


def test_p1_8_llm_ingest_runner_executes_stages_1_to_4_with_som_images(tmp_path: Path) -> None:
    import pymupdf
    from PIL import Image, ImageDraw

    from app.ingestion.llm_ingest import IngestionLlmRunner
    from app.ingestion.run_pipeline import run_checkpoint_pipeline

    pdf_path = tmp_path / "ingest_demo.pdf"
    img_path = tmp_path / "piece.png"
    img = Image.new("RGB", (240, 160), (240, 235, 225))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 220, 140], fill=(35, 95, 130))
    img.save(img_path)

    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    page.insert_text((36, 40), "SETUP: Place the Central Board and distribute Coins.")
    page.insert_image(pymupdf.Rect(50, 70, 290, 230), filename=str(img_path))
    doc.save(pdf_path)
    doc.close()

    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        idx = len(calls)
        if idx == 1:
            payload = {
                "game_id": "ingest_demo",
                "title_ko": "데모 게임",
                "title_en": "Ingest Demo",
                "asymmetry_level": "symmetric",
                "supported_player_counts": [2, 3, 4],
                "modes": [
                    {
                        "mode_id": "standard",
                        "title": "기본",
                        "min_players": 2,
                        "max_players": 4,
                    }
                ],
                "components": [
                    {
                        "component_id": "ing:comp:board",
                        "label": "중앙 보드",
                        "label_en": "Central Board",
                        "kind": "board",
                        "role": "main_board",
                        "default_zone": "center",
                        "per_player": False,
                        "quantity": 1,
                        "ref_id": "ing_ref_board",
                    }
                ],
                "glossary": [
                    {
                        "term_id": "ing:term:board",
                        "source_term": "Central Board",
                        "source_language": "en",
                        "term_ko": "중앙 보드",
                        "term_en": "Central Board",
                        "category": "component",
                    }
                ],
            }
        elif idx == 2:
            # Verify Stage 2 sends Set-of-Mark image blocks to Vision API
            user_content = body["messages"][0]["content"]
            assert any(isinstance(b, dict) and b.get("type") == "image" for b in user_content)
            payload = {
                "catalog": [
                    {
                        "ref_id": "ing_ref_board",
                        "source_bbox": {
                            "page_index": 0,
                            "x": 0.08,
                            "y": 0.17,
                            "w": 0.4,
                            "h": 0.4,
                            "blend_mode": "multiply",
                        },
                        "is_n_of_m": False,
                    }
                ]
            }
        elif idx == 3:
            payload = {
                "game_id": "ingest_demo",
                "nodes": [
                    {
                        "node_id": "ing:setup:board",
                        "game_id": "ingest_demo",
                        "node_type": "SetupStep",
                        "title": "중앙 보드 배치",
                        "description": "중앙에 보드를 둡니다.",
                        "page_number": 1,
                    }
                ],
                "edges": [],
            }
        elif idx == 4:
            payload = {
                "components": [
                    {
                        "component_id": "ing:comp:board",
                        "label": "중앙 보드",
                        "label_en": "Central Board",
                        "kind": "board",
                        "role": "main_board",
                        "default_zone": "center",
                        "per_player": False,
                        "quantity": 1,
                        "ref_id": "ing_ref_board",
                    }
                ]
            }
        else:
            payload = {
                "game_id": "ingest_demo",
                "slug": "ingest-demo",
                "title_ko": "데모 게임",
                "title_en": "Ingest Demo",
                "bgg_id": 0,
                "supported_player_counts": [2, 3, 4],
                "modes": [
                    {
                        "mode_id": "standard",
                        "title": "기본",
                        "min_players": 2,
                        "max_players": 4,
                    }
                ],
                "canonical_mechanics": ["cm:set_collection"],
                "tagline_ko": "요약",
                "official_pdf": {"publisher": "Demo", "total_pages": 1},
                "components": [
                    {
                        "component_id": "ing:comp:board",
                        "label": "중앙 보드",
                        "label_en": "Central Board",
                        "kind": "board",
                        "role": "main_board",
                        "default_zone": "center",
                        "per_player": False,
                        "quantity": 1,
                        "ref_id": "ing_ref_board",
                    }
                ],
                "chapters": [
                    {
                        "chapter_id": ch_id.value,
                        "title": ch_id.value,
                        "summary": ch_id.value,
                        "steps": [
                            {
                                "step_id": f"ing_{ch_id.value}",
                                "title": ch_id.value,
                                "subtitle_dense": "상세 설명",
                                "subtitle_concise": "요약 설명",
                                "linked_node_ids": (
                                    ["ing:setup:board"] if ch_id.value == "setup" else []
                                ),
                                "mutations": (
                                    [
                                        {
                                            "verb": "place",
                                            "target_component_id": "ing:comp:board",
                                            "to_zone": "center",
                                            "amount": 1,
                                        }
                                    ]
                                    if ch_id.value == "setup"
                                    else []
                                ),
                                "rulebook_page": 1,
                            }
                        ],
                    }
                    for ch_id in __import__("app.schemas.recipe", fromlist=["ChapterId"]).ChapterId
                ],
                "coverage": [{"node_id": "ing:setup:board", "step_id": "ing_setup"}],
                "recipe_version": "1.0.0",
            }
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "usage": {"input_tokens": 500, "output_tokens": 250},
            },
        )

    settings = Settings(
        app_env="test",
        internal_api_token="test-internal-token",
        data_dir=tmp_path,
        anthropic_api_key="test-key-local",
    )
    runner = IngestionLlmRunner(settings=settings, transport=httpx.MockTransport(handler))
    report = run_checkpoint_pipeline(
        "ingest_demo",
        pdf_path,
        tmp_path / "stages",
        llm_runner=runner,
        title_en="Ingest Demo",
    )
    assert report["verification_passed"] is True, report["verification_errors"]
    assert len(calls) == 7
    ledger = (settings.queue_dir / "llm_usage.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(ledger) == 7
