from pathlib import Path

import pymupdf
from PIL import Image

from app.ingestion.component_layout import (
    ComponentLayout,
    contact_sheet,
    draw_grid,
    draw_zones,
    render_region,
)
from app.ingestion.prompt_loader import load_prompt_template


def _make_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=300)
    page.draw_rect(pymupdf.Rect(50, 75, 150, 225), color=(0, 0, 1), fill=(0, 0, 1))
    doc.save(path)
    doc.close()


def test_render_region_crops_normalized_bbox(tmp_path: Path) -> None:
    pdf = tmp_path / "sample.pdf"
    _make_pdf(pdf)
    img = render_region(pdf, 0, (0.25, 0.25, 0.5, 0.5), dpi=72)
    assert img.size == (100, 150)
    r, g, b = img.getpixel((50, 75))
    assert b > 200 and r < 50 and g < 50


def test_layout_validates_and_draws_zones_with_path() -> None:
    layout = ComponentLayout.model_validate(
        {
            "ref_id": "x_card",
            "shape": "card_std",
            "zones": [
                {
                    "zone_id": "top",
                    "label": "목표 A",
                    "role": "reward",
                    "rect": [0.05, 0.04, 0.9, 0.44],
                    "rotate": 180,
                    "order": 1,
                },
                {
                    "zone_id": "track",
                    "label": "트랙",
                    "role": "track",
                    "rect": [0.1, 0.5, 0.8, 0.4],
                    "order": 2,
                    "path": [[0.2, 0.6], [0.5, 0.7], [0.8, 0.8]],
                },
                {
                    "zone_id": "art",
                    "label": "그림",
                    "role": "decor",
                    "rect": [0.0, 0.0, 1.0, 1.0],
                    "explain": False,
                    "order": 3,
                },
            ],
        }
    )
    assert layout.zones[0].rotate == 180
    assert layout.component_rect == (0.0, 0.0, 1.0, 1.0)
    base = Image.new("RGB", (120, 160), (255, 255, 255))
    out = draw_zones(base, layout.zones)
    assert out.size == base.size
    assert out.getpixel((60, 2)) != (255, 255, 255)
    assert draw_grid(base).size == base.size


def test_contact_sheet_and_prompt_template(tmp_path: Path) -> None:
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    Image.new("RGB", (100, 200)).save(a)
    Image.new("RGB", (300, 100)).save(b)
    sheet = Image.open(contact_sheet([a, b], tmp_path / "s.png", height=100))
    assert sheet.size == (50 + 300 + 16 * 3, 100 + 32)

    tpl = load_prompt_template("ingest_component_layout")
    assert "grid_crop_image" in tpl.inputs
    assert "{ref_id}" not in tpl.render(ref_id="spl_ref_cards", component_label="개발 카드")


def test_check_track_flags_gaps_unreadable_and_count() -> None:
    import pytest
    from pydantic import ValidationError

    from app.ingestion.component_layout import TrackSpec, check_track, fill_sequential_values

    with pytest.raises(ValidationError, match="Unreadable track cell"):
        TrackSpec.model_validate(
            {
                "track_id": "bad",
                "topology": "line",
                "cells": [{"i": 0, "value": 99, "readable": False}],
            }
        )

    spec = TrackSpec.model_validate(
        {
            "track_id": "pot",
            "topology": "spiral",
            "cell_count_stated": 6,
            "cells": [
                {"i": 0, "value": 0, "source_image": 0},
                {"i": 1, "value": 1, "source_image": 0},
                {"i": 2, "value": None, "readable": False, "source_image": 0},
                {"i": 4, "value": 4, "source_image": 0},
            ],
        }
    )
    filled = fill_sequential_values(spec)
    assert filled.cells[2].value is None
    assert filled.cells[2].source_image == 0
    problems = check_track(filled)
    assert any("missing cells: [3]" in p for p in problems)
    assert any("stated 6" in p for p in problems)
    assert any("unreadable" in p for p in problems)


def test_interpolate_path_and_image_regions(tmp_path: Path) -> None:
    from app.ingestion.component_layout import interpolate_path, list_image_regions

    pts = interpolate_path([(0.0, 0.0), (1.0, 0.0)], 5)
    assert pts == [(0.0, 0.0), (0.25, 0.0), (0.5, 0.0), (0.75, 0.0), (1.0, 0.0)]

    pdf = tmp_path / "img.pdf"
    png = tmp_path / "x.png"
    Image.new("RGB", (400, 400), (200, 30, 30)).save(png)
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=200)
    page.insert_image(pymupdf.Rect(20, 20, 120, 120), filename=str(png))
    doc.save(pdf)
    doc.close()
    regions = list_image_regions(pdf)
    assert regions and regions[0]["effective_dpi"] == 288
    assert regions[0]["x"] == 0.1 and regions[0]["w"] == 0.5


def test_sanitize_recipe_payload_and_split_stage_ingestion(tmp_path: Path) -> None:
    import json

    import httpx

    from app.agent.llm_client import QaPromptBudgeter
    from app.agent.retriever import LocalGraphRagSynthesizer
    from app.core.config import Settings
    from app.graph.memory_repo import InMemoryGraphRepository
    from app.ingestion.llm_ingest import IngestionLlmRunner, sanitize_recipe_payload
    from app.ingestion.pdf_parser import ParsedRulebook, ParsedTextChunk
    from app.schemas.graph import GameOntologyBundle
    from app.schemas.qa import QueryPayload
    from app.schemas.recipe import ChapterId, GameRecipe, NormalizedBBox

    sanitized = sanitize_recipe_payload(
        {
            "components": [
                {
                    "component_id": "x:comp:card",
                    "label": "개발 카드",
                    "kind": "card",
                    "icon": {
                        "shape": "unknown_triangle",
                        "color_hex": "red",
                        "label": "매우긴라벨이름입니다",
                        "variants": [{"variant_id": "v1", "label": "초록", "color_hex": "#3C9A5A"}],
                    },
                }
            ],
            "icon_legend": [{"icon_id": "ic_coin", "label": "코인"}],
            "component_layouts": {
                "x:comp:card": {
                    "anatomy_class": "card",
                    "shape": "card_std",
                    "zones": [
                        {
                            "zone_id": "z_cost",
                            "label": "비용",
                            "role": "cost",
                            "rect": [0, 0.5, 0.3, 0.5],
                            "icon_ids": ["ic_coin", "missing_ic"],
                            "note": "카드를 살 때 내는 비용입니다.",
                        }
                    ],
                },
                "orphan:comp": {"anatomy_class": "board", "shape": "board", "zones": []},
            },
            "chapters": [
                {
                    "chapter_id": cid.value,
                    "title": cid.value,
                    "summary": "s",
                    "steps": [
                        {
                            "step_id": f"st_{cid.value}",
                            "title": cid.value,
                            "subtitle_dense": "설명",
                            "subtitle_concise": "요약",
                            "mutations": [
                                {
                                    "verb": "place",
                                    "target_component_id": "x:comp:card",
                                    "variant_id": "bad_variant",
                                    "to_component_id": "x:comp:card",
                                    "to_zone_id": "bad_zone",
                                }
                            ],
                            "scene": {
                                "type": "anatomy",
                                "focus_component_ids": ["x:comp:card", "missing_c"],
                                "focus_zone_ids": ["z_cost", "bad_zone"],
                            },
                            "action_variants": [{"label": "A", "mutation_indexes": [0, 99]}],
                        }
                    ],
                }
                for cid in ChapterId
            ],
        }
    )
    comp = sanitized["components"][0]
    assert comp["icon"]["shape"] == "card_std"
    assert comp["icon"]["color_hex"] is None
    assert len(comp["icon"]["label"]) <= 4
    assert "orphan:comp" not in sanitized["component_layouts"]
    assert sanitized["component_layouts"]["x:comp:card"]["zones"][0]["icon_ids"] == ["ic_coin"]
    st_setup = sanitized["chapters"][1]["steps"][0]
    assert st_setup["mutations"][0]["variant_id"] is None
    assert st_setup["mutations"][0]["to_zone_id"] is None
    assert st_setup["scene"]["focus_component_ids"] == ["x:comp:card"]
    assert st_setup["scene"]["focus_zone_ids"] == ["z_cost"]
    assert st_setup["action_variants"][0]["mutation_indexes"] == [0]
    assert len(sanitized["review_notes"]) >= 5

    # Test Stage 4a + Stage 2.5 + split Stage 4b with mocked Anthropic HTTP transport
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sys_txt = body["system"][0]["text"]
        calls.append({"sys": sys_txt, "max_tokens": body["max_tokens"]})
        if "Stage 4a" in body["messages"][0]["content"][-1]["text"]:
            content = json.dumps(
                {
                    "components": [
                        {
                            "component_id": "t:comp:card",
                            "label": "액션 카드",
                            "kind": "card",
                            "role": "deck",
                            "default_zone": "center",
                            "has_anatomy": True,
                            "icon": {"shape": "card_std", "color_hex": "#3C9A5A", "label": "카드"},
                        }
                    ]
                }
            )
        elif "ComponentLayout" in body["messages"][0]["content"][-1]["text"]:
            content = json.dumps(
                {
                    "icon_legend": [
                        {
                            "icon_id": "ic_pts",
                            "label": "점수",
                            "kind": "score",
                            "meaning": "게임 종료 시 점수에 더합니다.",
                        }
                    ],
                    "layout": {
                        "anatomy_class": "card",
                        "shape": "card_std",
                        "zones": [
                            {
                                "zone_id": "pts",
                                "label": "점수",
                                "short": "점수",
                                "role": "info",
                                "rect": [0.0, 0.0, 0.4, 0.25],
                                "icon_ids": ["ic_pts"],
                                "note": "왼쪽 위에 적힌 승점입니다.",
                            }
                        ],
                    },
                }
            )
        else:
            user_txt = body["messages"][0]["content"][-1]["text"]
            for grp in (
                ["overview", "setup"],
                ["core_concepts", "round_flow"],
                ["core_actions", "end_game"],
            ):
                if grp[0] in user_txt:
                    chs = [
                        {
                            "chapter_id": cid,
                            "title": cid,
                            "summary": "요약",
                            "steps": [
                                {
                                    "step_id": f"st_{cid}",
                                    "title": cid,
                                    "subtitle_dense": "상세 설명",
                                    "subtitle_concise": "간결 설명",
                                    "scene": {
                                        "type": "anatomy"
                                        if cid == "core_concepts"
                                        else "table",
                                        "focus_component_ids": ["t:comp:card"],
                                    },
                                }
                            ],
                        }
                        for cid in grp
                    ]
                    payload_dict: dict[str, object] = {
                        "game_id": "test_split",
                        "slug": "test-split",
                        "title_ko": "테스트",
                        "title_en": "Test Split",
                        "tagline_ko": "태그라인",
                        "official_pdf": {"publisher": "Pub"},
                        "chapters": chs,
                        "player_aid": {"turn_checklist": ["행동 1개"], "goal_and_scoring": "15점"},
                    }
                    content = json.dumps(payload_dict, ensure_ascii=False)
                    break
            else:
                raise AssertionError(f"Unexpected split request: {user_txt}")

        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": content}], "usage": {}},
        )

    settings = Settings(app_env="local", anthropic_api_key="test-key", queue_dir=tmp_path)
    runner = IngestionLlmRunner(settings, transport=httpx.MockTransport(handler))
    parsed = ParsedRulebook(
        source_pdf=tmp_path / "t.pdf",
        total_pages=2,
        text_chunks=[
            ParsedTextChunk(
                page_number=1,
                text="Rules sample",
                bbox=NormalizedBBox(page_index=0, x=0.1, y=0.1, w=0.8, h=0.2),
            )
        ],
        visual_regions=[],
        glossary_entries=[],
    )
    glossary = {"title_ko": "테스트", "supported_player_counts": [2, 3], "glossary": []}
    comps = runner.run_components_stage(game_id="test_split", parsed=parsed, glossary_data=glossary)
    layouts, legend = runner.run_component_layout_stage(
        game_id="test_split",
        parsed=parsed,
        glossary_data=glossary,
        components=comps,
    )
    assert "t:comp:card" in layouts and len(legend) == 1
    recipe = runner.run_recipe_stage(
        game_id="test_split",
        parsed=parsed,
        glossary_data=glossary,
        catalog_data={"catalog": []},
        ontology=GameOntologyBundle(game_id="test_split", nodes=[], edges=[]),
        components=comps,
        component_layouts=layouts,
        icon_legend=legend,
    )
    assert isinstance(recipe, GameRecipe)
    assert [ch.chapter_id for ch in recipe.chapters] == list(ChapterId)
    assert any(c["max_tokens"] == 8192 for c in calls)

    from datetime import UTC, datetime

    # Test Q&A retriever & budgeter expose component_layouts zone notes + icon_legend
    repo = InMemoryGraphRepository()
    synth = LocalGraphRagSynthesizer(
        graph_repo=repo,
        recipes_by_game={"test_split": recipe},
    )
    q_anat = QueryPayload(
        query_id="q-anat",
        created_at=datetime.now(UTC),
        game_id="test_split",
        player_count=2,
        slide_id="st_core_concepts",
        linked_node_ids=[],
        question="카드 왼쪽 위 숫자가 뭔가요?",
    )
    ctx = synth.retrieve(q_anat)
    assert any("[ANATOMY]" in line and "승점" in line for line in ctx.component_notes)
    assert any("[ICON]" in line and "점수" in line for line in ctx.component_notes)
    prompt = QaPromptBudgeter().build(q_anat, ctx)
    assert "[ANATOMY]" in prompt.user_prompt
    assert "[ICON]" in prompt.user_prompt
