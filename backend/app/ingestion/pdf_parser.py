import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pymupdf

from app.schemas.recipe import BlendMode, ChapterId, GameModeSpec, NormalizedBBox

_GLOSSARY_KEYWORDS = (
    "contents",
    "components",
    "setup",
    "game setup",
    "icons",
    "overview",
    "구성물",
    "준비",
    "세팅",
)

_CHAPTER_KEYWORDS: tuple[tuple[ChapterId, tuple[str, ...]], ...] = (
    (ChapterId.SETUP, ("setup", "preparation", "game setup", "준비", "세팅", "배치")),
    (
        ChapterId.CORE_CONCEPTS,
        ("concept", "concepts", "general concept", "key rule", "기본 개념", "핵심 개념", "용어"),
    ),
    (
        ChapterId.ROUND_FLOW,
        ("round", "turn", "phase", "flow", "cleanup", "upkeep", "라운드", "차례", "진행", "정리"),
    ),
    (ChapterId.CORE_ACTIONS, ("action", "actions", "move", "build", "take", "행동", "액션")),
    (ChapterId.END_GAME, ("end of game", "game end", "scoring", "final", "종료", "점수 계산")),
    (ChapterId.OVERVIEW, ("overview", "contents", "components", "goal", "개요", "목표", "구성물")),
)

_PLAYER_RANGE_RE = re.compile(
    r"\b([1-6])\s*(?:-|–|~|to|and)\s*([1-6])\s*players?\b|\b([1-6])인\b"
)
_SINGLE_PLAYER_RE = re.compile(
    r"\bfor\s+([1-6])\s+players?\b|\bwith\s+([1-6])\s+players?\b|\b([1-6])-player\b|\bsolo\s+(?:mode|variant|rules?)\b"
)
_TOC_ENTRY_NUM_RE = re.compile(r"\b\d{1,2}\b")
_WARNING_BANNER_RE = re.compile(
    r"^\s*(?:important|warning|caution|attention|note:|reminder:|주의|경고|참고)\b",
    re.IGNORECASE,
)
_SECTION_TITLE_BANNER_RE = re.compile(
    r"^(?:game\s+components?|components?|component\s+list|game\s+setup|setup|overview|contents|"
    r"table\s+of\s+contents|round\s+flow|core\s+concepts?|core\s+actions?|end\s+of\s+game|"
    r"rules\s+of\s+play|credits|구성물|준비|세팅|개요|종료)\s*$",
    re.IGNORECASE,
)


def _rect_intersection_ratio(inner: NormalizedBBox, outer: NormalizedBBox) -> float:
    """Fraction of `outer` area covered by intersection with `inner`."""
    ix0 = max(outer.x, inner.x)
    iy0 = max(outer.y, inner.y)
    ix1 = min(outer.x + outer.w, inner.x + inner.w)
    iy1 = min(outer.y + outer.h, inner.y + inner.h)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    if inter <= 0.0:
        return 0.0
    return inter / max(1e-9, outer.w * outer.h)


def _is_text_or_warning_box(
    box: NormalizedBBox,
    page_text_blocks: list[tuple[NormalizedBBox, str]],
) -> bool:
    """Reject warning/IMPORTANT banners and dense rule-text blocks misclassified as visuals."""
    if (box.y < 0.065 or box.y + box.h > 0.935) and box.h < 0.085:
        return True
    aspect = max(box.w / max(1e-4, box.h), box.h / max(1e-4, box.w))
    if aspect > 8.0:
        return True

    covered_chars = 0
    covered_area_ratio = 0.0
    covered_texts: list[str] = []
    for txt_box, txt in page_text_blocks:
        ratio = _rect_intersection_ratio(txt_box, box)
        if ratio <= 0.08:
            continue
        if _WARNING_BANNER_RE.search(txt) and ratio >= 0.12:
            return True
        cleaned_txt = txt.strip()
        if cleaned_txt:
            covered_texts.append(cleaned_txt)
        covered_chars += len(txt)
        covered_area_ratio += ratio

    combined_covered = " ".join(covered_texts).strip()
    if (
        combined_covered
        and _SECTION_TITLE_BANNER_RE.match(combined_covered)
        and covered_area_ratio >= 0.20
    ):
        return True

    area = box.w * box.h
    return bool(covered_chars >= 120 and covered_area_ratio >= 0.42 and area < 0.36)


def is_toc_or_header_text(text: str) -> bool:
    """Detect table-of-contents blocks and running page headers so drafts ignore index text."""
    lower = text.lower().strip()
    if "table of contents" in lower or lower.startswith("contents "):
        return True
    # Running headers like "8 WORLD ORDER • GAME SETUP" or "9 GAME SETUP • WORLD ORDER"
    if "•" in text and len(text) <= 72:
        return True
    # TOC multi-entry lines packed with many short page-number tokens (e.g. "... 12 ... 13 ... 14")
    return bool(len(_TOC_ENTRY_NUM_RE.findall(text)) >= 3 and len(text) <= 220 and "." not in text)


def _cluster_component_boxes(
    boxes: list[NormalizedBBox],
    gap: float = 0.03,
) -> list[NormalizedBBox]:
    """Merge tightly packed raster pieces (e.g. token grids) into cohesive panel BBoxes."""
    clusters: list[NormalizedBBox] = []
    for box in sorted(boxes, key=lambda b: (b.y, b.x)):
        merged = False
        for idx, cur in enumerate(clusters):
            if (
                box.x <= cur.x + cur.w + gap
                and box.x + box.w + gap >= cur.x
                and box.y <= cur.y + cur.h + gap
                and box.y + box.h + gap >= cur.y
            ):
                nx0 = min(cur.x, box.x)
                ny0 = min(cur.y, box.y)
                nx1 = min(1.0, max(cur.x + cur.w, box.x + box.w))
                ny1 = min(1.0, max(cur.y + cur.h, box.y + box.h))
                clusters[idx] = NormalizedBBox(
                    page_index=cur.page_index,
                    x=round(nx0, 4),
                    y=round(ny0, 4),
                    w=round(nx1 - nx0, 4),
                    h=round(ny1 - ny0, 4),
                    blend_mode=cur.blend_mode,
                )
                merged = True
                break
        if not merged:
            clusters.append(box)
    return [
        b
        for b in clusters
        if 0.05 <= b.w <= 0.85 and 0.05 <= b.h <= 0.72 and not (b.w > 0.82 and b.h > 0.65)
    ]


@dataclass
class ParsedTextChunk:
    """Extracted text block from a PDF page with normalized bbox and layout hints."""

    page_number: int
    text: str
    bbox: NormalizedBBox
    is_heading: bool = False
    is_toc: bool = False
    chapter_hint: ChapterId | None = None
    player_counts_hint: list[int] | None = None


@dataclass
class ParsedVisualRegion:
    """Candidate visual/diagram bounding box detected via PyMuPDF."""

    page_index: int
    bbox: NormalizedBBox
    kind: Literal["image", "drawing_cluster"]
    area_ratio: float


@dataclass
class VisualGlossaryEntry:
    """Detected glossary/component summary text entry."""

    page_number: int
    label: str
    description: str
    bbox: NormalizedBBox


@dataclass
class ParsedRulebook:
    """Structured offline parse result from a local rulebook PDF."""

    source_pdf: Path
    total_pages: int
    text_chunks: list[ParsedTextChunk] = field(default_factory=list)
    visual_regions: list[ParsedVisualRegion] = field(default_factory=list)
    glossary_entries: list[VisualGlossaryEntry] = field(default_factory=list)
    modes: list[GameModeSpec] = field(default_factory=list)
    playing_time_minutes: int | None = None


_PLAYTIME_RE = re.compile(
    r"\b(\d{1,3})\s*(?:[-~–]\s*(\d{1,3}))?\s*(?:min(?:ute)?s?|분)\b",
    re.IGNORECASE,
)


def extract_playing_time_minutes(chunks: list[ParsedTextChunk]) -> int | None:
    """Extract representative game duration in minutes from early rulebook metadata text."""
    sample = "\n".join(c.text for c in chunks[:10] if not c.is_toc)
    for match in _PLAYTIME_RE.finditer(sample):
        hi_raw = match.group(2)
        lo = int(match.group(1))
        val = int(hi_raw) if hi_raw else lo
        if 10 <= val <= 480:
            return val
    return None


def detect_chapter_hint(text: str) -> ChapterId | None:
    """Infer likely 6-chapter bucket from rulebook heading or paragraph text."""
    lower = text.lower()
    for chapter_id, keywords in _CHAPTER_KEYWORDS:
        if any(kw in lower for kw in keywords):
            return chapter_id
    return None


def detect_player_counts(text: str) -> list[int] | None:
    """Extract explicit player count hints (1..6) including solo and head-to-head modes."""
    lower = text.lower()
    found: set[int] = set()
    for m in _PLAYER_RANGE_RE.finditer(lower):
        lo, hi, single_ko = m.group(1), m.group(2), m.group(3)
        if lo and hi:
            a, b = int(lo), int(hi)
            if a <= b:
                found.update(range(a, b + 1))
        elif single_ko:
            found.add(int(single_ko))
    for m in _SINGLE_PLAYER_RE.finditer(lower):
        val = m.group(1) or m.group(2) or m.group(3)
        if val:
            found.add(int(val))
        elif "solo" in m.group(0):
            found.add(1)
    if "head-to-head" in lower or "head to head" in lower:
        found.add(2)
    return sorted(found) if found else None


def extract_game_modes(chunks: list[ParsedTextChunk]) -> list[GameModeSpec]:
    """Detect distinct player modes (Solo, Head-to-Head, Classic) from parsed text chunks."""
    combined = "\n".join(c.text for c in chunks if not c.is_toc).lower()
    modes: list[GameModeSpec] = []
    if any(kw in combined for kw in ("solo", "sleuth", "1 player", "1-player")):
        modes.append(
            GameModeSpec(
                mode_id="solo",
                title="솔로 모드 (1인)",
                title_en="Solo / Sleuth Mode",
                min_players=1,
                max_players=1,
            )
        )
    if any(kw in combined for kw in ("head-to-head", "head to head", "2-player", "2 players")):
        modes.append(
            GameModeSpec(
                mode_id="head_to_head",
                title="2인 대결 모드",
                title_en="Head-to-Head (2P)",
                min_players=2,
                max_players=2,
            )
        )
    counts = sorted({c for chunk in chunks for c in (chunk.player_counts_hint or [])})
    high = [c for c in counts if c >= 3]
    if high or not modes:
        lo = min(high) if high else (min(counts) if counts else 2)
        hi = max(high) if high else (max(counts) if counts else 4)
        modes.append(
            GameModeSpec(
                mode_id="classic",
                title=f"기본 모드 ({lo}~{hi}인)" if lo != hi else f"기본 모드 ({lo}인)",
                title_en=f"Classic ({lo}-{hi}P)" if lo != hi else f"Classic ({lo}P)",
                min_players=lo,
                max_players=hi,
            )
        )
    return modes


def _sort_blocks_reading_order(
    raw_blocks: list[tuple[Any, ...]],
    page_width: float,
) -> list[tuple[Any, ...]]:
    """Order page text blocks column-aware so multi-column rulebooks read cleanly."""
    if page_width <= 0:
        return raw_blocks

    # Separate wide header/banner blocks (> 62% width) vs column-bound blocks
    half = page_width * 0.5

    def _sort_key(block: tuple[Any, ...]) -> tuple[int, int, float, float]:
        x0, y0, x1, _y1 = float(block[0]), float(block[1]), float(block[2]), float(block[3])
        width_ratio = (x1 - x0) / page_width
        if width_ratio >= 0.62:
            # Top-most banners first, otherwise ordered inline by Y band
            band = int(y0 // 120)
            return (band, 0, y0, x0)
        cx = (x0 + x1) * 0.5
        col = 1 if cx < half else 2
        return (0, col, y0, x0)

    text_blocks = [b for b in raw_blocks if len(b) >= 7 and b[6] == 0]
    has_left = any(
        ((float(b[2]) - float(b[0])) / page_width) < 0.52
        and (float(b[0]) + float(b[2])) * 0.5 < half
        for b in text_blocks
    )
    has_right = any(
        ((float(b[2]) - float(b[0])) / page_width) < 0.52
        and (float(b[0]) + float(b[2])) * 0.5 >= half
        for b in text_blocks
    )
    if has_left and has_right:
        return sorted(text_blocks, key=_sort_key)
    return sorted(text_blocks, key=lambda b: (round(float(b[1]), 1), float(b[0])))


def _normalize_rect(
    rect: pymupdf.Rect,
    page_width: float,
    page_height: float,
    page_index: int,
    blend_mode: BlendMode = BlendMode.MULTIPLY,
) -> NormalizedBBox | None:
    if page_width <= 0 or page_height <= 0:
        return None
    x0 = max(0.0, min(1.0, rect.x0 / page_width))
    y0 = max(0.0, min(1.0, rect.y0 / page_height))
    x1 = max(0.0, min(1.0, rect.x1 / page_width))
    y1 = max(0.0, min(1.0, rect.y1 / page_height))
    w = x1 - x0
    h = y1 - y0
    if w <= 0.005 or h <= 0.005:
        return None
    return NormalizedBBox(
        page_index=page_index,
        x=round(x0, 4),
        y=round(y0, 4),
        w=round(w, 4),
        h=round(h, 4),
        blend_mode=blend_mode,
    )


class RulebookPdfParser:
    """Extracts column-ordered chunks, glossary clues, and diagram BBox candidates via PyMuPDF."""

    def parse(self, pdf_path: Path, max_pages: int | None = None) -> ParsedRulebook:
        doc = pymupdf.open(pdf_path)
        total_pages = len(doc)
        limit = min(total_pages, max_pages) if max_pages is not None else total_pages

        text_chunks: list[ParsedTextChunk] = []
        visual_regions: list[ParsedVisualRegion] = []
        glossary_entries: list[VisualGlossaryEntry] = []

        try:
            for page_index in range(limit):
                page = doc[page_index]
                pw = float(page.rect.width)
                ph = float(page.rect.height)

                ordered_blocks = _sort_blocks_reading_order(list(page.get_text("blocks")), pw)
                page_text_blocks: list[tuple[NormalizedBBox, str]] = []
                # 1. Text blocks -> RuleChunk & Visual Glossary candidates
                for block in ordered_blocks:
                    x0, y0, x1, y1, raw_text, _, _ = block
                    cleaned = " ".join(str(raw_text).split())
                    if len(cleaned) < 4:
                        continue
                    bbox = _normalize_rect(
                        pymupdf.Rect(x0, y0, x1, y1), pw, ph, page_index, BlendMode.NORMAL
                    )
                    if bbox is None:
                        continue
                    page_text_blocks.append((bbox, cleaned))
                    is_heading = len(cleaned) <= 60 and not cleaned.endswith(".")
                    toc_flag = is_toc_or_header_text(cleaned)
                    chapter_hint = detect_chapter_hint(cleaned)
                    pc_hint = detect_player_counts(cleaned)
                    text_chunks.append(
                        ParsedTextChunk(
                            page_number=page_index + 1,
                            text=cleaned,
                            bbox=bbox,
                            is_heading=is_heading,
                            is_toc=toc_flag,
                            chapter_hint=chapter_hint,
                            player_counts_hint=pc_hint,
                        )
                    )
                    lower = cleaned.lower()
                    if not toc_flag and any(kw in lower for kw in _GLOSSARY_KEYWORDS):
                        glossary_entries.append(
                            VisualGlossaryEntry(
                                page_number=page_index + 1,
                                label=cleaned[:48],
                                description=cleaned[:200],
                                bbox=bbox,
                            )
                        )

                # 2. Embedded raster images -> cluster packed pieces & skip full-page/banner noise
                small_pieces: list[NormalizedBBox] = []
                for img_info in page.get_image_info(xrefs=True):
                    img_bbox = img_info.get("bbox")
                    if not img_bbox:
                        continue
                    norm = _normalize_rect(
                        pymupdf.Rect(img_bbox), pw, ph, page_index, BlendMode.MULTIPLY
                    )
                    if norm is None:
                        continue
                    # Skip full-page decorative backgrounds or nearly full-width/height spreads
                    if (norm.w > 0.85 and norm.h > 0.65) or norm.w > 0.90 or norm.h > 0.88:
                        continue
                    if 0.015 <= norm.w <= 0.30 and 0.015 <= norm.h <= 0.30:
                        small_pieces.append(norm)
                    if norm.w < 0.05 or norm.h < 0.05:
                        continue
                    if _is_text_or_warning_box(norm, page_text_blocks):
                        continue
                    area = round(norm.w * norm.h, 4)
                    visual_regions.append(
                        ParsedVisualRegion(
                            page_index=page_index,
                            bbox=norm,
                            kind="image",
                            area_ratio=area,
                        )
                    )
                if len(small_pieces) >= 6:
                    for clustered in _cluster_component_boxes(small_pieces):
                        if _is_text_or_warning_box(clustered, page_text_blocks):
                            continue
                        visual_regions.append(
                            ParsedVisualRegion(
                                page_index=page_index,
                                bbox=clustered,
                                kind="image",
                                area_ratio=round(clustered.w * clustered.h, 4),
                            )
                        )

                # 3. Vector drawing clusters -> setup/board diagram candidates (skip banners)
                for cluster in page.cluster_drawings():
                    norm = _normalize_rect(
                        pymupdf.Rect(cluster), pw, ph, page_index, BlendMode.MULTIPLY
                    )
                    if norm is None:
                        continue
                    area = round(norm.w * norm.h, 4)
                    if (
                        (norm.w > 0.85 and norm.h > 0.65)
                        or norm.w > 0.90
                        or norm.w < 0.06
                        or norm.h < 0.06
                    ):
                        continue
                    if _is_text_or_warning_box(norm, page_text_blocks):
                        continue
                    visual_regions.append(
                        ParsedVisualRegion(
                            page_index=page_index,
                            bbox=norm,
                            kind="drawing_cluster",
                            area_ratio=area,
                        )
                    )
        finally:
            doc.close()

        # Filter recurring decorative art (same normalized box on >= 3 distinct pages)
        sig_pages: dict[tuple[float, float, float, float], set[int]] = {}
        for vr in visual_regions:
            sig = (
                round(vr.bbox.x, 2),
                round(vr.bbox.y, 2),
                round(vr.bbox.w, 2),
                round(vr.bbox.h, 2),
            )
            sig_pages.setdefault(sig, set()).add(vr.page_index)
        filtered_visuals = [
            vr
            for vr in visual_regions
            if len(
                sig_pages[
                    (
                        round(vr.bbox.x, 2),
                        round(vr.bbox.y, 2),
                        round(vr.bbox.w, 2),
                        round(vr.bbox.h, 2),
                    )
                ]
            )
            < 3
            or vr.area_ratio >= 0.14
        ]

        return ParsedRulebook(
            source_pdf=pdf_path,
            total_pages=total_pages,
            text_chunks=text_chunks,
            visual_regions=filtered_visuals,
            glossary_entries=glossary_entries,
            modes=extract_game_modes(text_chunks),
            playing_time_minutes=extract_playing_time_minutes(text_chunks),
        )
