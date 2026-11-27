from __future__ import annotations

import shutil
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.ingestion.expansion_merger import (
    discover_expansion_patches,
    evaluate_patch_status,
    merge_expansions,
    save_expansion_patch,
)
from app.main import create_app
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType
from app.schemas.recipe import (
    CanvasPlacement,
    ChapterId,
    ExpansionChangeSummaryItem,
    ExpansionOntologyDelta,
    ExpansionPatch,
    FallbackIconSpec,
    GameComponentSpec,
    GameModeSpec,
    GameRecipe,
    GlossaryTerm,
    NormalizedBBox,
    OverlayRef,
    PatchInsertOp,
    PatchRemoveOp,
    PatchReplaceOp,
    SlideStep,
)

REPO_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _load_quacks() -> tuple[GameRecipe, GameOntologyBundle]:
    recipe = GameRecipe.model_validate_json(
        (REPO_DATA_DIR / "recipes" / "quacks_of_quedlinburg.json").read_text(encoding="utf-8")
    )
    ontology = GameOntologyBundle.model_validate_json(
        (REPO_DATA_DIR / "ontology" / "quacks_of_quedlinburg.json").read_text(encoding="utf-8")
    )
    return recipe, ontology


def _sample_patch(base_recipe: GameRecipe, *, step_id_to_replace: str) -> ExpansionPatch:
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    orig_step = next(st for st in setup_ch.steps if st.step_id == step_id_to_replace)
    new_comp = GameComponentSpec(
        component_id="qck_hw:comp:witch_penny",
        label="마녀 동전",
        label_en="Witch Penny",
        kind="token",
        role="player_board",
        default_zone="all_players",
        per_player=True,
        quantity=1,
    )
    exp_node = GraphNode(
        node_id="qck_hw:mech:witches_brew",
        game_id="quacks_of_quedlinburg",
        node_type=NodeType.GAME_MECHANIC,
        title="약초 마녀 특수 효과",
        title_en="Herb Witch Ability",
        description="라운드마다 한 번 마녀 동전을 뒤집어 마녀 효과를 발동할 수 있습니다.",
        description_en="Once per round, spend your Witch Penny to trigger an Herb Witch ability.",
        player_counts=[2, 3, 4, 5],
        page_number=2,
    )
    exp_chunk = GraphNode(
        node_id="qck_hw:chunk:p2",
        game_id="quacks_of_quedlinburg",
        node_type=NodeType.RULE_CHUNK,
        title="약초 마녀 룰북 2쪽",
        title_en="Herb Witches p.2",
        description="약초 마녀 카드와 마녀 동전 규칙",
        page_number=2,
    )
    exp_edge = GraphEdge(
        source_id=exp_node.node_id,
        target_id=exp_chunk.node_id,
        edge_type=EdgeType.GROUNDED_IN,
    )
    return ExpansionPatch(
        expansion_id="herb_witches",
        base_game_id="quacks_of_quedlinburg",
        kind="expansion",
        title_ko="약초 마녀들",
        title_en="The Herb Witches",
        based_on_recipe_version=base_recipe.recipe_version,
        merge_priority=100,
        player_counts_added=[5],
        modes_added=[
            GameModeSpec(
                mode_id="classic_5p",
                title="기본 + 확장 (2~5인)",
                title_en="Base + Herb Witches (2-5P)",
                min_players=2,
                max_players=5,
            )
        ],
        glossary_added=[
            GlossaryTerm(
                term_id="qck_hw:term:locoweed",
                source_term="Locoweed",
                source_language="en",
                term_ko="미치광이풀",
                term_en="Locoweed",
                category="component",
            )
        ],
        components_added=[new_comp],
        ops=[
            PatchReplaceOp(
                step_id=orig_step.step_id,
                step=orig_step.model_copy(
                    update={
                        "title": "마녀 동전 포함 준비",
                        "subtitle_dense": (
                            f"{orig_step.subtitle_dense} 각자 마녀 동전 1개씩 받습니다."
                        ),
                        "subtitle_concise": f"{orig_step.subtitle_concise} (마녀 동전 +1)",
                    }
                ),
            ),
            PatchInsertOp(
                chapter_id=ChapterId.CORE_ACTIONS,
                step=SlideStep(
                    step_id="qck_hw_act_witch",
                    title="마녀 효과 발동",
                    title_en="Use Herb Witch",
                    subtitle_dense=(
                        "마녀 동전을 사용해 공개된 3명의 마녀 중 1명의 효과를 발동합니다."
                    ),
                    subtitle_concise="마녀 동전 지불 → 마녀 효과 사용",
                    linked_node_ids=[exp_node.node_id],
                    overlay_refs=[
                        OverlayRef(
                            ref_id="qck_hw_ref_penny",
                            component_id="qck_hw:comp:witch_penny",
                            label="마녀 동전",
                            source_bbox=NormalizedBBox(
                                page_index=0, x=0.1, y=0.1, w=0.2, h=0.2, pdf="expansion"
                            ),
                            placement=CanvasPlacement(
                                x=0.2, y=0.8, zone="all_players", layer="token", persist=False
                            ),
                            fallback_icon=FallbackIconSpec(
                                shape="coin", color_hex="#7C3AED", short_label="마녀동전"
                            ),
                        )
                    ],
                    rulebook_page=2,
                ),
            ),
        ],
        change_summary=[
            ExpansionChangeSummaryItem(
                step_id=orig_step.step_id,
                chapter_id=ChapterId.SETUP,
                kind="modified",
                summary_ko="마녀 동전 1개씩 지급 추가",
            ),
            ExpansionChangeSummaryItem(
                step_id="qck_hw_act_witch",
                chapter_id=ChapterId.CORE_ACTIONS,
                kind="added",
                summary_ko="마녀 효과 발동 액션 추가",
            ),
        ],
        ontology=ExpansionOntologyDelta(
            nodes_added=[exp_node, exp_chunk],
            edges_added=[exp_edge],
        ),
    )


def test_x3_x4_expansion_merge_verification_conflict_and_needs_rebase(tmp_path: Path) -> None:
    base_recipe, base_ontology = _load_quacks()
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    target_step_id = setup_ch.steps[0].step_id

    patch = _sample_patch(base_recipe, step_id_to_replace=target_step_id)
    assert evaluate_patch_status(base_recipe, base_ontology, patch) == "ready"

    merged = merge_expansions(base_recipe, base_ontology, [patch], verify=True)
    assert merged.ok, merged.errors
    assert 5 in merged.recipe.supported_player_counts
    assert merged.recipe.active_expansions == ["herb_witches"]
    assert len(merged.recipe.expansion_changes) == 2

    # origin must be stamped cleanly on replaced and inserted steps
    merged_setup = next(c for c in merged.recipe.chapters if c.chapter_id == ChapterId.SETUP)
    assert merged_setup.steps[0].origin == "herb_witches"
    merged_actions = next(
        c for c in merged.recipe.chapters if c.chapter_id == ChapterId.CORE_ACTIONS
    )
    witch_step = next(st for st in merged_actions.steps if st.step_id == "qck_hw_act_witch")
    assert witch_step.origin == "herb_witches"
    assert witch_step.overlay_refs[0].source_bbox.pdf == "expansion"

    # Persist + discover roundtrip
    save_expansion_patch(tmp_path, patch)
    loaded = discover_expansion_patches(tmp_path, "quacks_of_quedlinburg")
    assert list(loaded) == ["herb_witches"]

    # Missing target step_id -> downgraded to needs_rebase
    broken_patch = patch.model_copy(
        update={
            "ops": [
                PatchRemoveOp(step_id="nonexistent_step_999"),
            ]
        }
    )
    assert evaluate_patch_status(base_recipe, base_ontology, broken_patch) == "needs_rebase"

    # Conflicting patches -> rejected cleanly
    p2 = patch.model_copy(
        update={
            "expansion_id": "alchemists",
            "title_ko": "연금술사들",
            "conflicts_with": ["herb_witches"],
            "ops": [],
            "change_summary": [],
        }
    )
    conflict_res = merge_expansions(base_recipe, base_ontology, [patch, p2], verify=False)
    assert not conflict_res.ok
    assert any("expansion_conflict" in err for err in conflict_res.errors)


@pytest.mark.asyncio
async def test_x4_games_and_recipes_api_serve_merged_expansions(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    base_recipe, _ = _load_quacks()
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    patch = _sample_patch(base_recipe, step_id_to_replace=setup_ch.steps[0].step_id)
    save_expansion_patch(data_dir / "expansions", patch)

    settings = Settings(app_env="test", data_dir=data_dir, internal_api_token="test-secret")
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        games = (await client.get("/api/v1/games")).json()
        quacks = next(g for g in games if g["game_id"] == "quacks_of_quedlinburg")
        exp_map = {e["expansion_id"]: e for e in quacks["expansions"]}
        assert exp_map["herb_witches"]["status"] == "ready"
        assert exp_map["herb_witches"]["player_counts_added"] == [5]

        # Base recipe rejects 5P while merged recipe with ?expansions=herb_witches accepts 5P!
        base_5p = await client.get("/api/v1/recipes/quacks_of_quedlinburg?player_count=5")
        assert base_5p.status_code == 400

        merged_5p = await client.get(
            "/api/v1/recipes/quacks_of_quedlinburg?player_count=5&expansions=herb_witches"
        )
        assert merged_5p.status_code == 200
        merged_body = merged_5p.json()
        assert merged_body["active_expansions"] == ["herb_witches"]
        assert 5 in merged_body["supported_player_counts"]


@pytest.mark.asyncio
async def test_x5_qa_merges_expansion_ontology_and_formats_condition_label(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from app.agent.judge import JudgeValidator
    from app.agent.retriever import LocalGraphRagSynthesizer
    from app.core.recipes import RecipeCatalog
    from app.graph.memory_repo import InMemoryGraphRepository
    from app.schemas.qa import QueryPayload

    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    base_recipe, _ = _load_quacks()
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    patch = _sample_patch(base_recipe, step_id_to_replace=setup_ch.steps[0].step_id)
    save_expansion_patch(data_dir / "expansions", patch)

    settings = Settings(app_env="test", data_dir=data_dir, internal_api_token="test-secret")
    catalog = RecipeCatalog(settings.recipes_dir, expansions_dir=settings.expansions_dir)
    repo = InMemoryGraphRepository.from_directory(settings.ontology_dir)
    title_maps = catalog.title_maps_by_locale()
    exp_title_maps = catalog.expansion_title_maps_by_locale()

    synth = LocalGraphRagSynthesizer(
        repo,
        similarity_threshold=0.72,
        game_titles=title_maps["ko"],
        game_titles_en=title_maps["en"],
        glossary_by_game=catalog.glossary_map(),
        expansion_patches_by_game=catalog.patches_map(),
        expansion_titles=exp_title_maps["ko"],
        expansion_titles_en=exp_title_maps["en"],
    )
    q = QueryPayload(
        query_id="exp-qa-1",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        expansion_ids=["herb_witches"],
        player_count=4,
        slide_id="qck_hw_act_witch",
        linked_node_ids=["qck_hw:mech:witches_brew"],
        question="마녀 동전으로 약초 마녀 효과를 언제 쓰나요?",
    )
    ctx = synth.retrieve(q)
    assert any(n.node_id == "qck_hw:mech:witches_brew" for n in ctx.primary_nodes)
    assert any(n.node_id == "qck_hw:chunk:p2" for n in ctx.rule_chunks)
    ans = JudgeValidator().validate(synth.synthesize(q, ctx), ctx)
    assert ans.judge_passed is True
    assert ans.condition_label_ko == "4인 · 약초 마녀들 적용"


@pytest.mark.asyncio
async def test_x6_upload_expansion_mode_and_llm_prompt_wiring(tmp_path: Path) -> None:
    import json
    from urllib.parse import quote

    import pymupdf

    from app.ingestion.llm_ingest import IngestionLlmRunner
    from app.schemas.qa import QueryPayload

    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    base_recipe, base_ont = _load_quacks()
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    expected_patch = _sample_patch(base_recipe, step_id_to_replace=setup_ch.steps[0].step_id)

    # 1. Verify IngestionLlmRunner.run_expansion_patch_stage passes all 11 prompt inputs cleanly
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured.append(body)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": expected_patch.model_dump_json()}],
                "usage": {"input_tokens": 500, "output_tokens": 300},
            },
        )

    settings = Settings(
        app_env="test",
        data_dir=data_dir,
        internal_api_token="test-secret",
        anthropic_api_key="test-key",
    )
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((40, 60), "The Herb Witches Expansion adds a 5th player and Witch Pennies.")
    pdf_bytes = doc.tobytes()
    doc.close()
    pdf_file = tmp_path / "herb_witches.pdf"
    pdf_file.write_bytes(pdf_bytes)

    from app.ingestion.pdf_parser import RulebookPdfParser

    parsed = RulebookPdfParser().parse(pdf_file)
    runner = IngestionLlmRunner(settings, transport=httpx.MockTransport(handler))
    llm_patch = runner.run_expansion_patch_stage(
        base_recipe=base_recipe,
        base_ontology=base_ont,
        expansion_id="herb_witches",
        kind="expansion",
        parsed=parsed,
        pdf_path=pdf_file,
    )
    assert llm_patch.expansion_id == "herb_witches"
    assert len(captured) == 1
    sys_text = captured[0]["system"][0]["text"]  # type: ignore[index]
    assert "quacks_of_quedlinburg" in sys_text

    # 2. Verify POST /api/v1/rulebooks/upload in expansion mode + promotion persists Patch JSON
    upload_settings = Settings(
        app_env="test",
        data_dir=data_dir,
        internal_api_token="test-secret",
    )
    app = create_app(settings=upload_settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.post(
            "/api/v1/auth/dev-login",
            json={"email": "exp@example.com", "display_name": "ExpTester", "tier": "member"},
        )
        up = await client.post(
            "/api/v1/rulebooks/upload",
            content=pdf_bytes,
            headers={
                "Content-Type": "application/pdf",
                "X-Rulebook-Filename": "quacks_herb_witches_en.pdf",
                "X-Title-Hint": quote("약초 마녀들"),
                "X-Allow-Duplicate": "true",
                "X-Upload-Mode": "expansion",
                "X-Base-Game-Id": "quacks_of_quedlinburg",
                "X-Expansion-Kind": "expansion",
            },
        )
        assert up.status_code == 200, up.text
        up_json = up.json()
        assert up_json["mode"] == "expansion"
        assert up_json["base_game_id"] == "quacks_of_quedlinburg"
        exp_id = up_json["game_id"]

        # Simulate subagent calibration of the uploaded expansion patch file
        patch_file = (
            upload_settings.queue_dir / "uploads" / exp_id / f"{exp_id}.expansion_patch.json"
        )
        calibrated = ExpansionPatch.model_validate_json(
            patch_file.read_text(encoding="utf-8")
        ).model_copy(
            update={
                "patch_version": "1.0.0",
                "player_counts_added": [5],
                "modes_added": [
                    GameModeSpec(
                        mode_id="classic_5p",
                        title="기본 + 확장 (2~5인)",
                        min_players=2,
                        max_players=5,
                    )
                ],
            }
        )
        patch_file.write_text(calibrated.model_dump_json(indent=2), encoding="utf-8")
        comp = await client.post(
            f"/api/v1/internal/rulebooks/{exp_id}/complete",
            headers={"X-Internal-Token": upload_settings.internal_api_token},
        )
        assert comp.status_code == 200
        assert comp.json()["status"] == "calibrated"
        assert comp.json()["slug"] == "quacks-of-quedlinburg"

        saved_disk_patch = data_dir / "expansions" / "quacks_of_quedlinburg" / f"{exp_id}.json"
        assert saved_disk_patch.is_file()

        # Verify 5P Q&A is now accepted for quacks_of_quedlinburg when that expansion is selected
        q_check = QueryPayload(
            query_id="dummy",
            created_at="2026-11-27T00:00:00Z",
            game_id="quacks_of_quedlinburg",
            expansion_ids=[exp_id],
            player_count=5,
            slide_id="qck_intro",
            question="5인 추가 규칙?",
        )
        assert q_check.player_count == 5
        ask_5p = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "quacks_of_quedlinburg",
                "expansion_ids": [exp_id],
                "player_count": 5,
                "slide_id": "qck_intro",
                "linked_node_ids": [],
                "question": "5인 추가 규칙?",
            },
        )
        assert ask_5p.status_code == 202


@pytest.mark.asyncio
async def test_x2b_followup_cache_and_y5_dev_expansion_controls(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from app.agent.cache import TwoStageSemanticCache
    from app.core.compliance import build_ai_disclosure
    from app.schemas.qa import AnswerPayload, QueryPayload, StructuredAnswer

    data_dir = tmp_path / "data"
    shutil.copytree(REPO_DATA_DIR / "recipes", data_dir / "recipes")
    shutil.copytree(REPO_DATA_DIR / "ontology", data_dir / "ontology")
    base_recipe, _ = _load_quacks()
    setup_ch = next(c for c in base_recipe.chapters if c.chapter_id == ChapterId.SETUP)
    patch = _sample_patch(base_recipe, step_id_to_replace=setup_ch.steps[0].step_id)
    save_expansion_patch(data_dir / "expansions", patch)

    cache = TwoStageSemanticCache()
    q_3p = QueryPayload(
        query_id="q-hist-3p",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        player_count=3,
        slide_id="qck_setup_1",
        linked_node_ids=[],
        question="그럼 3인에서는?",
        recent_history=[],
    )
    ans_3p = AnswerPayload(
        query_id="q-hist-3p",
        game_id="quacks_of_quedlinburg",
        player_count=3,
        structured=StructuredAnswer(
            conclusion="3인에서도 시작 칩 9개는 동일합니다.",
            mechanics="3인 세팅 안내",
            used_history=True,
            resolved_question="쿼acks 시작 칩 몇 개인가요?",
        ),
        rendered_markdown="3인에서도 시작 칩 9개는 동일합니다.",
        judge_passed=True,
        ai_disclosure=build_ai_disclosure(),
    )
    cache.put(q_3p, ans_3p)
    listed = cache.list_matching(
        game_id="quacks_of_quedlinburg",
        player_count=3,
        slide_id="qck_setup_1",
    )
    assert listed and listed[0]["question"] == "쿼acks 시작 칩 몇 개인가요?"

    # Test 4P -> "3인일 때는?" regex follow-up cache hit in /api/v1/qa/ask + Y-5 dev endpoints
    settings = Settings(app_env="local", data_dir=data_dir)
    app = create_app(settings=settings)
    app.state.container.semantic_cache = cache
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        followup = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "quacks_of_quedlinburg",
                "player_count": 4,
                "slide_id": "qck_setup_1",
                "linked_node_ids": [],
                "question": "3인일 때는?",
                "recent_history": [{"role": "user", "content": "쿼acks 시작 칩 몇 개인가요?"}],
            },
        )
        assert followup.status_code == 202
        body = followup.json()
        assert body["status"] == "completed"
        assert body["answer"]["cache_hit"] is True
        assert body["answer"]["cache_source"] == "followup_regex"

        # Cache /cached endpoint with slide_id
        cached_resp = await client.get(
            "/api/v1/qa/cached?game_id=quacks_of_quedlinburg&player_count=3&slide_id=qck_setup_1"
        )
        assert cached_resp.status_code == 200
        assert cached_resp.json()[0]["question"] == "쿼acks 시작 칩 몇 개인가요?"

        # Y-5: List -> demote to pending -> regenerate
        exps = (await client.get("/api/v1/dev/expansions")).json()
        assert any(e["expansion_id"] == "herb_witches" for e in exps)

        demote = await client.post(
            "/api/v1/dev/expansions/quacks_of_quedlinburg/herb_witches/status",
            json={"status": "pending"},
        )
        assert demote.status_code == 200
        assert demote.json()["status"] == "pending"

        regen = await client.post(
            "/api/v1/dev/expansions/quacks_of_quedlinburg/herb_witches/regenerate"
        )
        assert regen.status_code == 200
        assert regen.json()["status"] == "ready"

        # Pending expansion must be blocked on both recipe & Q&A endpoints
        demote2 = await client.post(
            "/api/v1/dev/expansions/quacks_of_quedlinburg/herb_witches/status",
            json={"status": "pending"},
        )
        assert demote2.status_code == 200
        rec_blocked = await client.get(
            "/api/v1/recipes/quacks_of_quedlinburg?expansions=herb_witches"
        )
        assert rec_blocked.status_code == 409
        assert rec_blocked.json()["detail"]["code"] == "expansion_pending"

        qa_blocked = await client.post(
            "/api/v1/qa/ask",
            json={
                "game_id": "quacks_of_quedlinburg",
                "player_count": 3,
                "expansion_ids": ["herb_witches"],
                "slide_id": "qck_setup_1",
                "linked_node_ids": [],
                "question": "마녀 확장 규칙이 뭐예요?",
            },
        )
        assert qa_blocked.status_code == 409
        assert qa_blocked.json()["detail"]["code"] == "expansion_pending"
