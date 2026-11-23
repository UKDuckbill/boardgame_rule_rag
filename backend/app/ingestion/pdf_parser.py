from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pymupdf

from app.schemas.recipe import BlendMode, NormalizedBBox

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


@dataclass
class ParsedTextChunk:
    """Extracted text block from a PDF page with normalized bbox."""

    page_number: int
    text: str
    bbox: NormalizedBBox
    is_heading: bool = False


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
    """Extracts text chunks, visual glossary clues, and diagram BBox candidates via PyMuPDF."""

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

                # 1. Text blocks -> RuleChunk & Visual Glossary candidates
                for block in page.get_text("blocks"):
                    x0, y0, x1, y1, raw_text, _, block_type = block
                    if block_type != 0:
                        continue
                    cleaned = " ".join(str(raw_text).split())
                    if len(cleaned) < 4:
                        continue
                    bbox = _normalize_rect(
                        pymupdf.Rect(x0, y0, x1, y1), pw, ph, page_index, BlendMode.NORMAL
                    )
                    if bbox is None:
                        continue
                    is_heading = len(cleaned) <= 60 and not cleaned.endswith(".")
                    text_chunks.append(
                        ParsedTextChunk(
                            page_number=page_index + 1,
                            text=cleaned,
                            bbox=bbox,
                            is_heading=is_heading,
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
