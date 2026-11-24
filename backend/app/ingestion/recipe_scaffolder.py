from app.ingestion.pdf_parser import ParsedRulebook, ParsedTextChunk
from app.ingestion.wikidata_etl import WikidataGameMeta
from app.schemas.recipe import (
    CanvasPlacement,
    ChapterId,
    ChapterSlide,
    FallbackIconSpec,
    GameRecipe,
    NormalizedBBox,
    OfficialPdfInfo,
    OverlayRef,
    SlideStep,
    TableLayer,
    TableZone,
)

_CHAPTER_DEFAULTS: tuple[tuple[ChapterId, str, str], ...] = (
    (ChapterId.OVERVIEW, "1. 게임 개요", "게임의 승리 목표와 핵심 승점 구조를 요약합니다."),
    (
        ChapterId.SETUP,
        "2. 게임 세팅",
        "메인(공용) 보드 세팅 → 개인판·시작 자원 세팅 순으로 배치합니다.",
    ),
    (
        ChapterId.CORE_CONCEPTS,
        "3. 기본 개념",
        "게임 내내 적용되는 핵심 원리(자원·거리·한도 등)를 먼저 익힙니다.",
    ),
    (
        ChapterId.ROUND_FLOW,
        "4. 라운드 진행",
        "수입 → 행동 → 라운드 정리까지 한 라운드의 전체 흐름을 안내합니다.",
    ),
    (ChapterId.CORE_ACTIONS, "5. 세부 행동", "선택 가능한 주요 세부 행동들을 하나씩 설명합니다."),
    (
        ChapterId.END_GAME,
        "6. 잔룰 & 게임 종료",
        "예외/잔룰과 종료 조건, 최종 점수 합산 규칙입니다.",
    ),
)

_SAFE_SLOTS: tuple[tuple[float, float, float, float], ...] = (
    (0.39, 0.48, 0.22, 0.28),
    (0.62, 0.48, 0.18, 0.28),
    (0.49, 0.36, 0.18, 0.14),
    (0.49, 0.62, 0.18, 0.14),
)


def _pick_chunk(parsed: ParsedRulebook, chapter_id: ChapterId) -> ParsedTextChunk | None:
    for chunk in parsed.text_chunks:
        if chunk.chapter_hint == chapter_id:
            return chunk
    return parsed.text_chunks[0] if parsed.text_chunks else None


def build_draft_recipe(
    game_id: str,
    title_en: str,
    parsed: ParsedRulebook,
    refined_boxes_by_page: dict[int, list[NormalizedBBox]],
    wikidata_meta: WikidataGameMeta | None = None,
    bgg_id: int = 0,
    supported_player_counts: list[int] | None = None,
) -> GameRecipe:
    """Build a schema-valid 6-chapter draft GameRecipe ready for HITL calibration."""
    prefix = game_id[:3]
    slug = game_id.replace("_", "-")
    counts = supported_player_counts or [2, 3, 4]
    title_ko = (
        wikidata_meta.label if wikidata_meta and wikidata_meta.label else title_en
    ) or game_id
    year_note = (
        f" ({wikidata_meta.publication_year})"
        if wikidata_meta and wikidata_meta.publication_year
        else ""
    )

    overlay_refs_for_setup: list[OverlayRef] = []
    flat_boxes: list[NormalizedBBox] = []
    for page_idx in sorted(refined_boxes_by_page):
        flat_boxes.extend(refined_boxes_by_page[page_idx])

    for idx, bbox in enumerate(flat_boxes[: len(_SAFE_SLOTS)]):
        px, py, pw, ph = _SAFE_SLOTS[idx]
        overlay_refs_for_setup.append(
            OverlayRef(
                ref_id=f"{prefix}_draft_ref_{idx + 1}",
                component_id=f"{prefix}:comp:draft_{idx + 1}",
                label=f"추출 도표 #{idx + 1} (p.{bbox.page_index + 1})",
                source_bbox=bbox,
                placement=CanvasPlacement(
                    x=px,
                    y=py,
                    w=pw,
                    h=ph,
                    scale=1.0,
                    highlight=True,
                    zone=TableZone.CENTER,
                    layer=TableLayer.BOARD if idx < 2 else TableLayer.PIECE,
                    persist=True,
                    count_badge="검수 필요",
                ),
                fallback_icon=FallbackIconSpec(
                    shape="board" if idx < 2 else "tile",
                    color_hex="#0F766E" if idx % 2 == 0 else "#D97706",
                    short_label=f"도표 {idx + 1}",
                    quantity_label="초안",
                ),
            )
        )

    chapters: list[ChapterSlide] = []
    for ch_id, ch_title, ch_summary in _CHAPTER_DEFAULTS:
        sample = _pick_chunk(parsed, ch_id)
        dense_text = (
            f"[{ch_title} 초안] {sample.text[:140]}"
            if sample is not None
            else f"[{ch_title} 초안] 룰북 원문을 요약해 한국어 상세 자막으로 보완하세요."
        )
        concise_text = dense_text[:80]
        if ch_id == ChapterId.SETUP:
            steps = [
                SlideStep(
                    step_id=f"{prefix}_draft_setup_shared",
                    title="1) 공용 보드 & 타일 세팅 (인원별 차이 분기)",
                    subtitle_dense=dense_text,
                    subtitle_concise=concise_text,
                    linked_node_ids=[],
                    overlay_refs=overlay_refs_for_setup,
                    rulebook_page=sample.page_number if sample is not None else 1,
                ),
                SlideStep(
                    step_id=f"{prefix}_draft_setup_personal",
                    title="2) 개인 보드 & 시작 자원 세팅 (전 인원 공통)",
                    subtitle_dense=(
                        "인원별 차이가 크지 않은 개인 보드, 시작 자원, 초기 기물 세팅을 "
                        "이 공통 스텝에 정리하세요."
                    ),
                    subtitle_concise="공통: 개인 보드 배치 및 시작 자원·기물 수령.",
                    linked_node_ids=[],
                    overlay_refs=[],
                    rulebook_page=sample.page_number if sample is not None else 1,
                ),
            ]
        else:
            steps = [
                SlideStep(
                    step_id=f"{prefix}_draft_{ch_id.value}_1",
                    title=f"{ch_title} (초안)",
                    subtitle_dense=dense_text,
                    subtitle_concise=concise_text,
                    linked_node_ids=[],
                    overlay_refs=[],
                    rulebook_page=sample.page_number if sample is not None else 1,
                )
            ]
        chapters.append(
            ChapterSlide(
                chapter_id=ch_id,
                title=ch_title,
                summary=ch_summary,
                steps=steps,
            )
        )

    return GameRecipe(
        game_id=game_id,
        slug=slug,
        title_ko=title_ko,
        title_en=title_en,
        bgg_id=bgg_id,
        wikidata_qid=wikidata_meta.wikidata_qid if wikidata_meta else None,
        supported_player_counts=counts,
        weight=2.5,
        canonical_mechanics=["cm:hand_management"],
        tagline_ko=f"{title_ko}{year_note} — 오프라인 인제스션으로 생성된 초안 레시피입니다.",
        official_pdf=OfficialPdfInfo(
            publisher="TBD",
            language="en",
            notes="오프라인 인제스션 초안. HITL 에디터에서 좌표와 한국어 자막을 검수하세요.",
        ),
        chapters=chapters,
        recipe_version="0.1.0-draft",
    )
