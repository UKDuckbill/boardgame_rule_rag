import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pymupdf

from app.schemas.recipe import BlendMode, ChapterId, NormalizedBBox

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

_PLAYER_RANGE_RE = re.compile(r"\b([2-5])\s*(?:-|~|to|and)\s*([2-5])\s*players?\b|\b([2-5])인\b")
_SINGLE_PLAYER_RE = re.compile(r"\bfor\s+([2-5])\s+players?\b|\bwith\s+([2-5])\s+players?\b")


@dataclass
class ParsedTextChunk:
    """Extracted text block from a PDF page with normalized bbox and layout hints."""

    page_number: int
    text: str
    bbox: NormalizedBBox
    is_heading: bool = False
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


def detect_chapter_hint(text: str) -> ChapterId | None:
    """Infer likely 6-chapter bucket from rulebook heading or paragraph text."""
    lower = text.lower()
    for chapter_id, keywords in _CHAPTER_KEYWORDS:
        if any(kw in lower for kw in keywords):
            return chapter_id
    return None


def detect_player_counts(text: str) -> list[int] | None:
    """Extract explicit player count hints (2..5) when mentioned in text."""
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
        val = m.group(1) or m.group(2)
        if val:
            found.add(int(val))
    return sorted(found) if found else None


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
                    is_heading = len(cleaned) <= 60 and not cleaned.endswith(".")
                    chapter_hint = detect_chapter_hint(cleaned)
                    pc_hint = detect_player_counts(cleaned)
                    text_chunks.append(
                        ParsedTextChunk(
                            page_number=page_index + 1,
                            text=cleaned,
                            bbox=bbox,
                            is_heading=is_heading,
                            chapter_hint=chapter_hint,
                            player_counts_hint=pc_hint,
                        )
                    )
                    lower = cleaned.lower()
                    if any(kw in lower for kw in _GLOSSARY_KEYWORDS):
                        glossary_entries.append(
                            VisualGlossaryEntry(
                                page_number=page_index + 1,
                                label=cleaned[:48],
                                description=cleaned[:200],
                                bbox=bbox,
                            )
                        )

                # 2. Embedded raster images -> visual diagram candidates
                for img_info in page.get_image_info(xrefs=True):
                    img_bbox = img_info.get("bbox")
                    if not img_bbox:
                        continue
                    norm = _normalize_rect(
                        pymupdf.Rect(img_bbox), pw, ph, page_index, BlendMode.MULTIPLY
                    )
                    if norm is None:
                        continue
                    area = round(norm.w * norm.h, 4)
                    # Skip full-page decorative backgrounds and tiny bullet icons
                    if (norm.w > 0.92 and norm.h > 0.92) or norm.w < 0.04 or norm.h < 0.04:
                        continue
                    visual_regions.append(
                        ParsedVisualRegion(
                            page_index=page_index,
                            bbox=norm,
                            kind="image",
                            area_ratio=area,
                        )
                    )

                # 3. Vector drawing clusters -> setup/board diagram candidates
                for cluster in page.cluster_drawings():
                    norm = _normalize_rect(
                        pymupdf.Rect(cluster), pw, ph, page_index, BlendMode.MULTIPLY
                    )
                    if norm is None:
                        continue
                    area = round(norm.w * norm.h, 4)
                    if (norm.w > 0.92 and norm.h > 0.92) or norm.w < 0.06 or norm.h < 0.06:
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

        return ParsedRulebook(
            source_pdf=pdf_path,
            total_pages=total_pages,
            text_chunks=text_chunks,
            visual_regions=visual_regions,
            glossary_entries=glossary_entries,
        )
