from datetime import UTC, datetime
from pathlib import Path

from app.agent.judge import JudgeValidator
from app.agent.retriever import LocalGraphRagSynthesizer
from app.graph.memory_repo import InMemoryGraphRepository
from app.schemas.qa import DensityMode, PlayedGameEntry, QueryPayload, SkillLevel

ONTOLOGY_DIR = Path(__file__).resolve().parents[2] / "data" / "ontology"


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


def test_explainable_canonical_mechanic_recommendations() -> None:
    repo = InMemoryGraphRepository.from_directory(ONTOLOGY_DIR)

    recs_spl = repo.recommend_games(["splendor"], limit=2)
    assert recs_spl[0].game_id == "century_spice_road"

    recs_gp = repo.recommend_games(["gaia_project"], limit=2)
    assert recs_gp[0].game_id == "age_of_innovation"
