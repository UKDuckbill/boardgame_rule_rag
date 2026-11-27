import re

from app.ingestion.pdf_parser import ParsedRulebook, ParsedTextChunk
from app.ingestion.wikidata_etl import WikidataGameMeta
from app.schemas.graph import GameOntologyBundle, NodeType
from app.schemas.recipe import (
    CanvasPlacement,
    ChapterId,
    ChapterSlide,
    FallbackIconSpec,
    GameRecipe,
    NormalizedBBox,
    OfficialPdfInfo,
    OverlayRef,
    PlayerAidCard,
    ResourceFlowItem,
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


_VERSION_NOISE_RE = re.compile(r"(?:\brulebook\b|\brules\b|\bv\d+(?:[._]\d+)*\b)", re.IGNORECASE)


def clean_rulebook_title(raw_title: str) -> str:
    """Normalize uploaded PDF filenames/titles by stripping version noise and extra spaces."""
    replaced = raw_title.replace("_", " ").replace("-", " ")
    stripped = _VERSION_NOISE_RE.sub(" ", replaced)
    collapsed = " ".join(stripped.split())
    return collapsed or " ".join(replaced.split()) or raw_title


def _pick_chunk(parsed: ParsedRulebook, chapter_id: ChapterId) -> ParsedTextChunk | None:
    non_toc = [c for c in parsed.text_chunks if not c.is_toc]
    pool = non_toc or parsed.text_chunks
    for chunk in pool:
        if chunk.chapter_hint == chapter_id and len(chunk.text) >= 40:
            return chunk
    for chunk in pool:
        if chunk.chapter_hint == chapter_id:
            return chunk
    for chunk in pool:
        if len(chunk.text) >= 40:
            return chunk
    return pool[0] if pool else None


def pick_boxes_for_page(
    refined_boxes_by_page: dict[int, list[NormalizedBBox]],
    target_page_number: int,
    max_refs: int = 4,
) -> list[NormalizedBBox]:
    """Select only crop boxes belonging to `target_page_number` (±1 page tolerance, zero bleed)."""
    exact_idx = max(0, target_page_number - 1)
    exact = list(refined_boxes_by_page.get(exact_idx, []))
    if exact:
        return exact[:max_refs]
    nearby: list[NormalizedBBox] = []
    for delta in (-1, 1):
        neighbor_idx = exact_idx + delta
        if neighbor_idx >= 0:
            nearby.extend(refined_boxes_by_page.get(neighbor_idx, []))
    return nearby[:max_refs]


def _make_page_overlay_ref(
    prefix: str,
    tag: str,
    idx: int,
    bbox: NormalizedBBox,
    px: float,
    py: float,
    pw: float,
    ph: float,
    parsed: ParsedRulebook,
) -> OverlayRef | None:
    page_num = bbox.page_index + 1
    page_glossary = [g for g in parsed.glossary_entries if g.page_number == page_num]
    matched_label = page_glossary[idx].label[:18].strip() if idx < len(page_glossary) else ""
    if not matched_label:
        return None
    label = matched_label
    is_board = (bbox.w * bbox.h) >= 0.14
    return OverlayRef(
        ref_id=f"{prefix}_ref_p{page_num}_{idx + 1}",
        component_id=f"{prefix}:comp:p{page_num}_{idx + 1}",
        label=label,
        label_en=label,
        source_bbox=bbox,
        placement=CanvasPlacement(
            x=px,
            y=py,
            w=pw,
            h=ph,
            scale=1.0,
            highlight=True,
            zone=TableZone.CENTER,
            layer=TableLayer.BOARD if is_board else TableLayer.PIECE,
            persist=tag == "setup",
        ),
        fallback_icon=FallbackIconSpec(
            shape="board" if is_board else "tile",
            color_hex="#0F766E" if idx % 2 == 0 else "#D97706",
            short_label=label[:12],
            short_label_en=label[:12],
        ),
    )


def _pick_linked_nodes(
    bundle: GameOntologyBundle | None,
    page_number: int | None,
    chapter_id: ChapterId,
) -> list[str]:
    if bundle is None or not bundle.nodes:
        return []
    preferred = [
        n.node_id
        for n in bundle.nodes
        if not n.metadata.get("is_toc")
        and n.node_type in {NodeType.RULE_CHUNK, NodeType.EXCEPTION_RULE, NodeType.SETUP_STEP}
        and (
            n.metadata.get("chapter_hint") == chapter_id.value
            or (page_number is not None and n.page_number == page_number)
        )
    ]
    if preferred:
        return preferred[:2]
    fallback = [
        n.node_id
        for n in bundle.nodes
        if not n.metadata.get("is_toc") and n.node_type == NodeType.RULE_CHUNK
    ]
    return fallback[:1]


def build_draft_recipe(
    game_id: str,
    title_en: str,
    parsed: ParsedRulebook,
    refined_boxes_by_page: dict[int, list[NormalizedBBox]],
    wikidata_meta: WikidataGameMeta | None = None,
    bgg_id: int = 0,
    supported_player_counts: list[int] | None = None,
    bundle: GameOntologyBundle | None = None,
) -> GameRecipe:
    """Build a schema-valid 6-chapter draft GameRecipe ready for HITL calibration."""
    prefix = game_id[:3]
    slug = game_id.replace("_", "-")
    counts = supported_player_counts or sorted(
        {
            c
            for m in parsed.modes
            for c in range(m.min_players, m.max_players + 1)
        }
        or [2, 3, 4]
    )
    cleaned_en = clean_rulebook_title(title_en)
    title_ko = (
        wikidata_meta.label if wikidata_meta and wikidata_meta.label else cleaned_en
    ) or game_id
    year_note = (
        f" ({wikidata_meta.publication_year})"
        if wikidata_meta and wikidata_meta.publication_year
        else ""
    )

    setup_chunk = _pick_chunk(parsed, ChapterId.SETUP)
    setup_page = setup_chunk.page_number if setup_chunk is not None else 1
    setup_boxes = pick_boxes_for_page(refined_boxes_by_page, setup_page, max_refs=len(_SAFE_SLOTS))
    overlay_refs_for_setup: list[OverlayRef] = [
        ref
        for idx, bbox in enumerate(setup_boxes)
        if (
            ref := _make_page_overlay_ref(
                prefix, "setup", idx, bbox, *_SAFE_SLOTS[idx], parsed=parsed
            )
        )
        is not None
    ]

    chapters: list[ChapterSlide] = []
    for _ch_idx, (ch_id, ch_title, ch_summary) in enumerate(_CHAPTER_DEFAULTS):
        sample = _pick_chunk(parsed, ch_id)
        sample_page = sample.page_number if sample is not None else 1
        dense_text = (
            f"[{ch_title}] {sample.text[:180]}"
            if sample is not None
            else f"[{ch_title}] 룰북 원문 요약."
        )
        concise_text = dense_text[:80]
        linked_ids = _pick_linked_nodes(bundle, sample_page, ch_id)
        page_boxes = pick_boxes_for_page(
            refined_boxes_by_page,
            sample_page,
            max_refs=len(_SAFE_SLOTS),
        )
        step_refs: list[OverlayRef] = [
            ref
            for idx, bbox in enumerate(page_boxes)
            if (
                ref := _make_page_overlay_ref(
                    prefix, ch_id.value, idx, bbox, *_SAFE_SLOTS[idx], parsed=parsed
                )
            )
            is not None
        ]
        if ch_id == ChapterId.SETUP:
            steps = [
                SlideStep(
                    step_id=f"{prefix}_draft_setup_shared",
                    title="1) 공용 보드 & 타일 세팅 (인원별 차이 분기)",
                    subtitle_dense=dense_text,
                    subtitle_concise=concise_text,
                    linked_node_ids=linked_ids,
                    overlay_refs=overlay_refs_for_setup,
                    rulebook_page=sample_page,
                ),
                SlideStep(
                    step_id=f"{prefix}_draft_setup_personal",
                    title="2) 개인 보드 & 시작 자원 세팅 (전 인원 공통)",
                    subtitle_dense=(
                        "인원별 차이가 크지 않은 개인 보드, 시작 자원, 초기 기물 세팅을 "
                        "이 공통 스텝에 정리하세요."
                    ),
                    subtitle_concise="공통: 개인 보드 배치 및 시작 자원·기물 수령.",
                    linked_node_ids=linked_ids,
                    overlay_refs=[],
                    rulebook_page=sample_page,
                ),
            ]
        else:
            steps = [
                SlideStep(
                    step_id=f"{prefix}_draft_{ch_id.value}_1",
                    title=f"{ch_title} (초안)",
                    subtitle_dense=dense_text,
                    subtitle_concise=concise_text,
                    linked_node_ids=linked_ids,
                    overlay_refs=step_refs,
                    rulebook_page=sample_page,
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
        title_en=cleaned_en,
        bgg_id=bgg_id,
        wikidata_qid=wikidata_meta.wikidata_qid if wikidata_meta else None,
        supported_player_counts=counts,
        modes=parsed.modes,
        playing_time_minutes=parsed.playing_time_minutes,
        weight=None,
        canonical_mechanics=["cm:hand_management"],
        tagline_ko=f"{title_ko}{year_note} — 오프라인 인제스션으로 생성된 초안 레시피입니다.",
        official_pdf=OfficialPdfInfo(
            publisher="TBD",
            language="en",
            total_pages=parsed.total_pages,
            notes="오프라인 인제스션 초안. HITL 에디터에서 좌표와 한국어 자막을 검수하세요.",
        ),
        chapters=chapters,
        player_aid=PlayerAidCard(
            turn_checklist=[
                "1단계: 이번 라운드/턴 수입 및 상태 확인",
                "2단계: 핵심 행동 중 1개 선택 실행 (또는 패스)",
                "3단계: 보유 한도 확인 및 라운드 정리",
            ],
            turn_checklist_en=[
                "Step 1: Collect round income and check turn order",
                "Step 2: Perform one core action (or pass)",
                "Step 3: Check hand/storage limits and clean up",
            ],
            goal_and_scoring=(
                "룰북 종료 조건 달성 후 주요 트랙·세트·잔여 자원 점수를 합산해 "
                "최다 승점을 획득하세요."
            ),
            goal_and_scoring_en=(
                "Trigger the end-game condition and score the most VP across tracks, "
                "sets, and leftover resources."
            ),
            resource_economy=[
                ResourceFlowItem(
                    resource="핵심 자원 (초안)",
                    resource_en="Key Resource (Draft)",
                    sources=["시작 세팅", "라운드 수입"],
                    sources_en=["Starting setup", "Round income"],
                    sinks=["카드/타일 구매", "건물 건설"],
                    sinks_en=["Card/tile purchase", "Building construction"],
                )
            ],
        ),
        recipe_version="0.1.0-draft",
    )
