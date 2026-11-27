from datetime import UTC, datetime
from pathlib import Path

from app.agent.judge import JudgeValidator
from app.agent.retriever import LocalGraphRagSynthesizer
from app.core.recipes import RecipeCatalog
from app.graph.memory_repo import InMemoryGraphRepository
from app.schemas.qa import DensityMode, Locale, PlayedGameEntry, QueryPayload, SkillLevel

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
ONTOLOGY_DIR = DATA_DIR / "ontology"
RECIPES_DIR = DATA_DIR / "recipes"


def test_override_and_ruling_priority_retrieval() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)

    query = QueryPayload(
        query_id="q-quacks-1",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        player_count=3,
        slide_id="qck_act_1",
        linked_node_ids=["qck:mech:pot_draw"],
        density_mode=DensityMode.DENSE,
        player_profile=[
            PlayedGameEntry(
                game_id="orleans",
                title="오를레앙",
                skill_level=SkillLevel.MASTERED,
                play_count=5,
            )
        ],
        question="하얀 칩 8이 되어서 폭발했는데 플라스크를 쓸 수 있나요?",
    )

    ctx = synthesizer.retrieve(query)
    assert any(n.node_id == "qck:exc:explosion_over_seven" for n in ctx.override_exceptions)
    assert any(n.node_id == "qck:ruling:flask_white_only" for n in ctx.clarifying_rulings)
    assert ctx.anchor_match is not None
    assert ctx.anchor_match.anchor_game_id == "orleans"
    assert ctx.anchor_match.similarity >= 0.72

    draft = synthesizer.synthesize(query, ctx)
    validated = judge.validate(draft, ctx)
    assert validated.judge_passed is True
    assert validated.structured.anchor is not None
    assert validated.citations


def test_forced_analogy_guardrail_omits_low_similarity_anchor() -> None:
    from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge

    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    # Inject a temporary <0.72 edge in-memory to verify guardrail without polluting curated JSON
    repo.load_bundle(
        GameOntologyBundle(
            game_id="century_spice_road",
            nodes=[],
            edges=[
                GraphEdge(
                    source_id="cen:mech:spice_upgrade",
                    target_id="gp:mech:power_bowls",
                    edge_type=EdgeType.SIMILAR_TO,
                    similarity=0.42,
                    delta_note="유사도 임계치 미달 테스트용 엣지",
                )
            ],
        )
    )
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)

    # century -> gaia_project has similarity 0.42 (< 0.72), so anchor must be omitted
    query = QueryPayload(
        query_id="q-cen-low-sim",
        created_at=datetime.now(UTC),
        game_id="century_spice_road",
        player_count=4,
        slide_id="cen_act_upgrade",
        linked_node_ids=["cen:mech:spice_upgrade"],
        density_mode=DensityMode.CONCISE,
        player_profile=[
            PlayedGameEntry(
                game_id="gaia_project",
                title="가이아 프로젝트",
                skill_level=SkillLevel.MASTERED,
                play_count=10,
            )
        ],
        question="큐브가 10개를 넘으면 어떻게 되나요?",
    )

    ctx = synthesizer.retrieve(query)
    assert ctx.anchor_match is None
    draft = synthesizer.synthesize(query, ctx)
    validated = judge.validate(draft, ctx)
    assert validated.judge_passed is True
    assert validated.structured.anchor is None

    # Now force a bogus low-similarity anchor manually and confirm Judge rejects it
    bad_answer = validated.model_copy(
        update={
            "structured": validated.structured.model_copy(
                update={"anchor": "억지 비유", "anchor_similarity": 0.42}
            )
        }
    )
    judged_bad = judge.validate(bad_answer, ctx)
    assert judged_bad.judge_passed is False
    assert any("forced_analogy" in reason for reason in judged_bad.judge_reasons)

    # Delta before Mechanics must fail structure_order check
    swapped = validated.model_copy(
        update={
            "structured": validated.structured.model_copy(
                update={"anchor": None, "anchor_similarity": None, "delta": "차이점 설명"}
            ),
            "rendered_markdown": f"차이점 설명\n{validated.structured.mechanics}",
        }
    )
    judged_swapped = judge.validate(swapped, ctx)
    assert judged_swapped.judge_passed is False
    assert any("Mechanics must precede Delta" in r for r in judged_swapped.judge_reasons)


def test_global_exception_label_and_rulebook_accuracy_fixes() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    titles = RecipeCatalog(RECIPES_DIR).title_map()
    synthesizer = LocalGraphRagSynthesizer(repo, game_titles=titles)
    judge = JudgeValidator()

    # Global caravan limit must NOT be mislabeled "[5인/예외 규칙]" and must allow mid-turn >10
    cen_q = QueryPayload(
        query_id="cen-global-exc",
        created_at=datetime.now(UTC),
        game_id="century_spice_road",
        player_count=5,
        slide_id="cen_act_2",
        linked_node_ids=["cen:mech:spice_upgrade"],
        question="캐러밴 큐브가 10개를 넘으면 어떻게 되나요?",
    )
    cen_ctx = synthesizer.retrieve(cen_q)
    cen_ans = judge.validate(synthesizer.synthesize(cen_q, cen_ctx), cen_ctx)
    assert cen_ans.judge_passed is True
    assert "[5인/예외 규칙]" not in cen_ans.rendered_markdown
    assert "[예외 규칙]" in cen_ans.rendered_markdown
    assert "일시적으로 10개를 넘길 수 있으나" in cen_ans.rendered_markdown
    assert cen_ans.structured.mechanics.startswith("- **핵심 요약")
    assert "캐러밴 큐브 10개 한도 제한" in cen_ans.structured.mechanics
    assert "캐러밴 큐브 10개 한도 제한" not in (cen_ans.structured.delta or "")

    # Orléans Monk ruling must state Beneficial Deeds substitution is forbidden
    monk_node = repo.get_node("orl:ruling:monk_joker")
    assert monk_node is not None
    assert "불가" in monk_node.title and "대체할 수 없으며" in monk_node.description

    # Game titles resolve dynamically from recipe metadata files
    assert synthesizer.game_titles["splendor"] == "스플렌더"
    assert synthesizer.game_titles["gaia_project"] == "가이아 프로젝트"


def test_judge_validates_used_node_ids_paraphrase_and_citation_grounding() -> None:
    from app.schemas.qa import Citation

    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    titles = RecipeCatalog(RECIPES_DIR).title_map()
    synthesizer = LocalGraphRagSynthesizer(repo, game_titles=titles)
    judge = JudgeValidator()

    q = QueryPayload(
        query_id="judge-grounding-1",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        player_count=3,
        slide_id="qck_act_1",
        linked_node_ids=["qck:mech:pot_draw"],
        question="하얀 칩 8이면 폭발하고 플라스크 못 쓰나요?",
    )
    ctx = synthesizer.retrieve(q)
    base = judge.validate(synthesizer.synthesize(q, ctx), ctx)
    assert base.judge_passed is True

    # 1. Paraphrased wording passes when OVERRIDES node_id stays attributed in used_node_ids
    paraphrased_mech = (
        "완두콩 합이 7을 넘기면 솥이 터지지만 직전 단계라면 플라스크로 되돌릴 수 있습니다."
    )
    paraphrased_delta = (
        "- [예외] 흰 칩 누계 8 이상 도달 시 즉시 종료되며 해당 칩 회수는 불가합니다."
    )
    paraphrased = base.model_copy(
        update={
            "structured": base.structured.model_copy(
                update={"mechanics": paraphrased_mech, "delta": paraphrased_delta}
            ),
            "rendered_markdown": (
                f"### 정석 동작\n{paraphrased_mech}\n\n### 차이점\n{paraphrased_delta}"
            ),
        }
    )
    assert judge.validate(paraphrased, ctx).judge_passed is True

    # 2. Missing OVERRIDES node_id from used_node_ids must fail even if title appears in text
    missing_node_attr = base.model_copy(
        update={
            "used_node_ids": [
                nid for nid in base.used_node_ids if nid != "qck:exc:explosion_over_seven"
            ]
        }
    )
    res_missing_exc = judge.validate(missing_node_attr, ctx)
    assert res_missing_exc.judge_passed is False
    assert any("missing_exception" in r for r in res_missing_exc.judge_reasons)

    # 3. Hallucinated citation page or unknown label must fail cross-validation
    fake_page_cite = base.model_copy(
        update={
            "citations": [
                Citation(
                    source_type="rulebook",
                    label=base.citations[0].label,
                    page_number=99,
                )
            ]
        }
    )
    res_fake_page = judge.validate(fake_page_cite, ctx)
    assert res_fake_page.judge_passed is False
    assert any("ungrounded_citation_page" in r for r in res_fake_page.judge_reasons)

    fake_label_cite = base.model_copy(
        update={
            "citations": [
                Citation(
                    source_type="rulebook",
                    label="존재하지 않는 허위 룰북 조항",
                    page_number=base.citations[0].page_number,
                )
            ]
        }
    )
    res_fake_label = judge.validate(fake_label_cite, ctx)
    assert res_fake_label.judge_passed is False
    assert any("ungrounded_citation_label" in r for r in res_fake_label.judge_reasons)


def test_bilingual_en_qa_synthesis_and_judge_citation_validation() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    # Attach explicit English title/description on a splendor node to verify bilingual lookup
    gem_node = repo.get_node("spl:mech:take_gems")
    assert gem_node is not None
    localized_gem = gem_node.model_copy(
        update={
            "title_en": "Take Gem Tokens",
            "description_en": "Take 3 different colored gems or 2 of the same color if 4+ remain.",
        }
    )
    repo._nodes[localized_gem.node_id] = localized_gem

    exc_node = repo.get_node("spl:exc:same_color_four")
    assert exc_node is not None
    repo._nodes[exc_node.node_id] = exc_node.model_copy(
        update={
            "title_en": "Minimum 4 Gems for Taking 2 of Same Color",
            "description_en": "Taking 2 identical gems requires at least 4 of that color left.",
        }
    )

    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)
    query = QueryPayload(
        query_id="q-spl-en-1",
        created_at=datetime.now(UTC),
        game_id="splendor",
        player_count=2,
        slide_id="spl_act_1",
        linked_node_ids=["spl:mech:take_gems"],
        density_mode=DensityMode.DENSE,
        locale="en",
        question="When can I take 2 gems of the same color?",
    )
    ctx = synthesizer.retrieve(query)
    raw = synthesizer.synthesize(query, ctx)
    validated = judge.validate(raw, ctx)

    assert validated.judge_passed is True, validated.judge_reasons
    assert validated.ai_disclosure.locale == "en"
    assert validated.ai_disclosure.notice_en is not None
    assert "AI" in validated.ai_disclosure.notice_en
    assert validated.structured.conclusion
    assert "### Core Mechanics" not in validated.rendered_markdown
    assert "### 정석 동작" not in validated.rendered_markdown
    assert "Take Gem Tokens" in validated.rendered_markdown
    assert any(c.label == "Minimum 4 Gems for Taking 2 of Same Color" for c in validated.citations)

    empty_conclusion = validated.model_copy(
        update={
            "structured": validated.structured.model_copy(update={"conclusion": ""}),
        }
    )
    empty_res = judge.validate(empty_conclusion, ctx)
    assert empty_res.judge_passed is False
    assert any("empty_conclusion" in r for r in empty_res.judge_reasons)


def test_age_of_innovation_bilingual_detailed_qa() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)

    scenarios: list[tuple[Locale, int, list[str], str, str]] = [
        (
            "en",
            2,
            ["aoi:mech:end_scoring", "aoi:exc:two_player_dummy_scoring"],
            "How does the 2-player dummy faction advance on science tracks and score?",
            "Key",
        ),
        (
            "ko",
            2,
            ["aoi:mech:end_scoring", "aoi:exc:two_player_dummy_scoring"],
            "2인 게임에서 가상 세력 더미는 열쇠 없이도 8레벨에 가나요?",
            "열쇠",
        ),
        (
            "en",
            4,
            ["aoi:mech:building_upgrades", "aoi:exc:adjacent_guild_discount"],
            "When does upgrading a Workshop to a Guild cost 3 Coins instead of 6?",
            "3",
        ),
        (
            "en",
            4,
            ["aoi:mech:book_innovation", "aoi:exc:innovation_no_palace_cost"],
            "Do I pay extra Coins to develop an Innovation without a Palace?",
            "5 Coins",
        ),
        (
            "ko",
            3,
            ["aoi:mech:send_scholar", "aoi:exc:city_key_level8"],
            "과학 트랙 8레벨에 올라가려면 도시 열쇠가 꼭 필요한가요?",
            "도시 열쇠",
        ),
        (
            "ko",
            4,
            ["aoi:setup:draft_distribution"],
            "드래프트 변형 세팅에서는 몇 바퀴 돌며 무엇을 고르나요?",
            "3바퀴",
        ),
        (
            "en",
            4,
            [
                "aoi:setup:personal_board",
                "aoi:setup:starting_workshops",
                "aoi:exc:faction_setup_exceptions",
            ],
            "How are initial Workshops placed and how does Forest/Swamp/Monks setup differ?",
            "Swamp",
        ),
        (
            "ko",
            4,
            ["aoi:mech:bridges_neutral_buildings", "aoi:ruling:neutral_building_timing"],
            "중립 건물을 얻을 때 무료 삽으로 지형 변경해서 바로 지을 수 있나요?",
            "도구",
        ),
    ]

    for idx, (locale, pc, linked, question, expected_term) in enumerate(scenarios):
        q = QueryPayload(
            query_id=f"q-aoi-{idx}",
            created_at=datetime.now(UTC),
            game_id="age_of_innovation",
            player_count=pc,
            slide_id="aoi_test",
            linked_node_ids=linked,
            density_mode=DensityMode.DENSE,
            locale=locale,
            question=question,
        )
        ctx = synthesizer.retrieve(q)
        ans = judge.validate(synthesizer.synthesize(q, ctx), ctx)
        assert ans.judge_passed is True, f"{question}: {ans.judge_reasons}"
        assert expected_term in ans.rendered_markdown
        assert len(ans.citations) >= 1


def test_multiturn_followup_disambiguation_uses_recent_history() -> None:
    from app.schemas.qa import ChatTurn

    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)

    followup_query = QueryPayload(
        query_id="q-multiturn-1",
        created_at=datetime.now(UTC),
        game_id="age_of_innovation",
        player_count=2,
        slide_id="aoi_end_1",
        linked_node_ids=["aoi:mech:end_scoring"],
        density_mode=DensityMode.DENSE,
        locale="ko",
        recent_history=[
            ChatTurn(role="user", content="2인 게임에서 가상 세력 더미는 어떻게 계산하나요?"),
            ChatTurn(
                role="assistant",
                content="### 정석 동작\n가상 세력 더미는 순위 정산에 개입합니다.",
            ),
        ],
        question="그럼 그 경우 열쇠 없이도 8레벨에 올라갈 수 있나요?",
    )
    ctx = synthesizer.retrieve(followup_query)
    ans = judge.validate(synthesizer.synthesize(followup_query, ctx), ctx)
    assert ans.judge_passed is True, ans.judge_reasons
    assert "aoi:exc:two_player_dummy_scoring" in ans.used_node_ids
    assert "열쇠" in ans.rendered_markdown


def test_cross_lingual_glossary_alias_expansion_resolves_foreign_and_legacy_terms() -> None:
    from app.core.recipes import RecipeCatalog

    recipes_dir = Path(__file__).resolve().parents[2] / "data" / "recipes"
    catalog = RecipeCatalog(recipes_dir)
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(
        repo,
        similarity_threshold=0.72,
        glossary_by_game=catalog.glossary_map(),
    )
    judge = JudgeValidator(similarity_threshold=0.72)

    q = QueryPayload(
        query_id="q-glossary-alias-1",
        created_at=datetime.now(UTC),
        game_id="age_of_innovation",
        player_count=4,
        slide_id="aoi_setup_draft",
        linked_node_ids=["aoi:setup:draft_distribution"],
        density_mode=DensityMode.DENSE,
        locale="ko",
        question="Planning Display랑 기획 보드는 언제 가져가나요?",
    )
    ctx = synthesizer.retrieve(q)
    ans = judge.validate(synthesizer.synthesize(q, ctx), ctx)
    assert ans.judge_passed is True, ans.judge_reasons
    assert "설계판" in ans.rendered_markdown
    assert "기획 보드" not in ans.rendered_markdown


def test_semantic_cache_isolates_edition_and_expansions_and_sets_condition_labels() -> None:
    from app.agent.cache import TwoStageSemanticCache

    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)
    synthesizer = LocalGraphRagSynthesizer(repo, similarity_threshold=0.72)
    judge = JudgeValidator(similarity_threshold=0.72)
    cache = TwoStageSemanticCache(graph_repo=repo, judge=judge)

    base_query = QueryPayload(
        query_id="q-cache-base",
        created_at=datetime.now(UTC),
        game_id="quacks_of_quedlinburg",
        player_count=3,
        edition="base",
        expansion_ids=[],
        slide_id="qck_act_1",
        linked_node_ids=["qck:mech:pot_draw"],
        density_mode=DensityMode.DENSE,
        question="하얀 칩이 7을 넘으면 어떻게 되나요?",
    )
    ctx = synthesizer.retrieve(base_query)
    ans = judge.validate(synthesizer.synthesize(base_query, ctx), ctx)
    assert ans.judge_passed is True
    assert ans.condition_label_ko == "3인 · 기본판 기준"
    assert ans.cache_hit is False
    cache.put(base_query, ans)

    # Same game/player_count/question with different expansion order hits the SAME isolated key
    # only when expansions match; different expansions or edition MUST miss.
    same_base_whitespace = base_query.model_copy(
        update={
            "query_id": "q-cache-hit",
            "question": "하얀칩이 7을넘으면 어떻게되나요?",
        }
    )
    hit = cache.lookup(same_base_whitespace)
    assert hit is not None
    assert hit.cache_hit is True
    assert hit.condition_label_ko == "3인 · 기본판 기준"

    with_expansion = base_query.model_copy(
        update={
            "query_id": "q-cache-exp",
            "expansion_ids": ["herb_witches"],
        }
    )
    assert cache.lookup(with_expansion) is None

    with_edition = base_query.model_copy(
        update={
            "query_id": "q-cache-edition",
            "edition": "Big Box",
        }
    )
    assert cache.lookup(with_edition) is None

    exp_ans = judge.validate(synthesizer.synthesize(with_expansion, ctx), ctx)
    cache.put(with_expansion, exp_ans)
    exp_hit = cache.lookup(
        with_expansion.model_copy(update={"expansion_ids": ["herb_witches", "herb_witches"]})
    )
    assert exp_hit is not None
    assert exp_hit.cache_hit is True
    assert exp_hit.condition_label_ko == "3인 · 확장 1종 포함"
