from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import pymupdf
from PIL import Image, ImageDraw

from app.schemas.recipe import BlendMode, NormalizedBBox


def _contiguous_true_spans(flags: list[bool], min_span: int) -> list[tuple[int, int]]:
    """Return [start, end) pixel intervals where boolean density flags stay True."""
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for idx, active in enumerate(flags):
        if active and start is None:
            start = idx
        elif not active and start is not None:
            if idx - start >= min_span:
                spans.append((start, idx))
            start = None
    if start is not None and len(flags) - start >= min_span:
        spans.append((start, len(flags)))
    return spans


@dataclass
class SpatialReflectionResult:
    """Output of Set-of-Mark validation & up to 2 reflection refinement iterations."""

    page_index: int
    accepted: list[NormalizedBBox] = field(default_factory=list)
    rejected: list[tuple[NormalizedBBox, str]] = field(default_factory=list)
    iterations: int = 0
    set_of_mark_image_path: Path | None = None


def compute_iou(a: NormalizedBBox, b: NormalizedBBox) -> float:
    """Compute Intersection-over-Union between two normalized boxes."""
    ax2, ay2 = a.x + a.w, a.y + a.h
    bx2, by2 = b.x + b.w, b.y + b.h
    ix1, iy1 = max(a.x, b.x), max(a.y, b.y)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    union = (a.w * a.h) + (b.w * b.h) - inter
    return inter / max(1e-9, union)


def compute_containment(a: NormalizedBBox, b: NormalizedBBox) -> float:
    """Fraction of the smaller box overlapped by the larger box (detects nested crops)."""
    ix1, iy1 = max(a.x, b.x), max(a.y, b.y)
    ix2, iy2 = min(a.x + a.w, b.x + b.w), min(a.y + a.h, b.y + b.h)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    return inter / max(1e-9, min(a.w * a.h, b.w * b.h))


def merge_boxes(a: NormalizedBBox, b: NormalizedBBox) -> NormalizedBBox:
    """Merge two overlapping boxes on the same page."""
    x0 = min(a.x, b.x)
    y0 = min(a.y, b.y)
    x1 = min(1.0, max(a.x + a.w, b.x + b.w))
    y1 = min(1.0, max(a.y + a.h, b.y + b.h))
    return NormalizedBBox(
        page_index=a.page_index,
        x=round(x0, 4),
        y=round(y0, 4),
        w=round(x1 - x0, 4),
        h=round(y1 - y0, 4),
        blend_mode=a.blend_mode,
    )


class SpatialReflectionEngine:
    """Set-of-Mark annotator + Critic reflection loop (max 2 retries)."""

    def __init__(self, max_retries: int = 2, overlap_iou_threshold: float = 0.35) -> None:
        self.max_retries = max_retries
        self.overlap_iou_threshold = overlap_iou_threshold

    def refine_page_boxes(
        self,
        page_index: int,
        candidates: list[NormalizedBBox],
        pdf_path: Path | None = None,
        som_output_dir: Path | None = None,
    ) -> SpatialReflectionResult:
        current = [box for box in candidates if box.page_index == page_index]
        rejected: list[tuple[NormalizedBBox, str]] = []
        iterations = 0

        for _ in range(self.max_retries + 1):
            iterations += 1
            next_boxes: list[NormalizedBBox] = []
            changed = False

            for box in current:
                area = box.w * box.h
                if area < 0.0025 or box.w < 0.05 or box.h < 0.05:
                    rejected.append((box, "too_small"))
                    changed = True
                    continue
                if box.w > 0.90 and box.h > 0.90:
                    rejected.append((box, "full_page_background"))
                    changed = True
                    continue

                merged_into_existing = False
                for idx, existing in enumerate(next_boxes):
                    iou = compute_iou(existing, box)
                    contain = compute_containment(existing, box)
                    if iou > self.overlap_iou_threshold or contain >= 0.70:
                        next_boxes[idx] = merge_boxes(existing, box)
                        merged_into_existing = True
                        changed = True
                        break
                if not merged_into_existing:
                    next_boxes.append(box)

            current = sorted(next_boxes, key=lambda b: (b.y, b.x))
            if not changed:
                break

        som_path: Path | None = None
        if pdf_path is not None and som_output_dir is not None and current:
            som_path = self.render_set_of_mark(
                pdf_path=pdf_path,
                page_index=page_index,
                boxes=current,
                output_dir=som_output_dir,
            )

        return SpatialReflectionResult(
            page_index=page_index,
            accepted=current,
            rejected=rejected,
            iterations=iterations,
            set_of_mark_image_path=som_path,
        )

    def render_set_of_mark(
        self,
        pdf_path: Path,
        page_index: int,
        boxes: list[NormalizedBBox],
        output_dir: Path,
        dpi: int = 120,
    ) -> Path:
        """Render a grid + numbered Set-of-Mark verification image for HITL/VLM critic."""
        output_dir.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(pdf_path)
        try:
            page = doc[page_index]
            pix = page.get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        finally:
            doc.close()

        draw = ImageDraw.Draw(img)
        w, h = img.size
        for i in range(1, 10):
            gx = int(w * (i / 10.0))
            gy = int(h * (i / 10.0))
            draw.line([(gx, 0), (gx, h)], fill=(220, 60, 60), width=1)
            draw.line([(0, gy), (w, gy)], fill=(220, 60, 60), width=1)

        for idx, box in enumerate(boxes, start=1):
            x0, y0 = int(box.x * w), int(box.y * h)
            x1, y1 = int((box.x + box.w) * w), int((box.y + box.h) * h)
            draw.rectangle([(x0, y0), (x1, y1)], outline=(245, 158, 11), width=3)
            draw.rectangle([(x0, max(0, y0 - 18)), (x0 + 28, y0)], fill=(245, 158, 11))
            draw.text((x0 + 4, max(2, y0 - 15)), f"#{idx}", fill=(15, 23, 42))

        out_path = output_dir / f"{pdf_path.stem}_p{page_index}_som.png"
        img.save(out_path)
        return out_path

    @staticmethod
    def detect_grid_sub_crops(
        pdf_path: Path,
        region: NormalizedBBox,
        *,
        dpi: int = 180,
        bg_tolerance: int = 24,
        min_cell_w: float = 0.025,
        min_cell_h: float = 0.018,
        min_cell_fill: float = 0.22,
        limit: int | None = None,
    ) -> list[NormalizedBBox]:
        """Slice a multi-item catalog/strip region in any rulebook PDF into individual boxes.

        Estimates paper/background RGB from the perimeter of the region rather than assuming
        white or cream paper, so it works across different publisher layouts.
        """
        doc = pymupdf.open(pdf_path)
        try:
            page = doc[region.page_index]
            page_rect = page.rect
            clip = pymupdf.Rect(
                region.x * page_rect.width,
                region.y * page_rect.height,
                min(page_rect.width, (region.x + region.w) * page_rect.width),
                min(page_rect.height, (region.y + region.h) * page_rect.height),
            )
            pix = page.get_pixmap(clip=clip, dpi=dpi)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            scale_x = page_rect.width * (dpi / 72.0)
            scale_y = page_rect.height * (dpi / 72.0)
        finally:
            doc.close()

        w, h = img.size
        if w < 8 or h < 8:
            return []

        rgb_pixels = list(img.get_flattened_data())
        border: list[tuple[int, int, int]] = []
        border.extend(rgb_pixels[:w])
        border.extend(rgb_pixels[(h - 1) * w :])
        for row_idx in range(h):
            border.append(rgb_pixels[row_idx * w])
            border.append(rgb_pixels[row_idx * w + (w - 1)])

        bg_r = int(median(px[0] for px in border))
        bg_g = int(median(px[1] for px in border))
        bg_b = int(median(px[2] for px in border))

        fg = [
            max(abs(px[0] - bg_r), abs(px[1] - bg_g), abs(px[2] - bg_b)) > bg_tolerance
            for px in rgb_pixels
        ]
        row_flags = [sum(1 for x in range(w) if fg[y * w + x]) / w > 0.08 for y in range(h)]
        col_flags = [sum(1 for y in range(h) if fg[y * w + x]) / h > 0.08 for x in range(w)]

        row_spans = _contiguous_true_spans(row_flags, max(4, int(min_cell_h * scale_y)))
        col_spans = _contiguous_true_spans(col_flags, max(4, int(min_cell_w * scale_x)))

        detected: list[NormalizedBBox] = []
        for y0, y1 in row_spans:
            for x0, x1 in col_spans:
                cell_area = max(1, (y1 - y0) * (x1 - x0))
                fg_count = sum(1 for y in range(y0, y1) for x in range(x0, x1) if fg[y * w + x])
                if fg_count / cell_area < min_cell_fill:
                    continue
                detected.append(
                    NormalizedBBox(
                        page_index=region.page_index,
                        x=round(region.x + (x0 / scale_x), 4),
                        y=round(region.y + (y0 / scale_y), 4),
                        w=round((x1 - x0) / scale_x, 4),
                        h=round((y1 - y0) / scale_y, 4),
                        blend_mode=BlendMode(region.blend_mode),
                    )
                )
                if limit is not None and len(detected) >= limit:
                    return detected
        return detected
