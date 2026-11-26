"""Component layout probe: render component crops with a Set-of-Mark grid for a VLM
subagent, then draw the returned zones back on the crop for verification.

Experimental (prototype for `ingest_component_layout` prompt). The Pydantic models here
are intentionally local until the zone schema is promoted into `app/schemas/recipe.py`.
"""

import argparse
import json
from pathlib import Path
from typing import Literal

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

ZoneRole = Literal["info", "cost", "reward", "effect", "track", "slot", "supply", "decor"]

_ZONE_COLORS: list[tuple[int, int, int]] = [
    (245, 158, 11),
    (59, 130, 246),
    (16, 185, 129),
    (236, 72, 153),
    (139, 92, 246),
    (234, 88, 12),
    (20, 184, 166),
    (220, 38, 38),
]


class ComponentZone(BaseModel):
    """One explainable region inside a component, normalized to the component crop."""

    zone_id: str
    label: str
    role: ZoneRole
    rect: tuple[float, float, float, float] = Field(description="x, y, w, h in 0..1 of crop")
    rotate: Literal[0, 90, 180, 270] = 0
    order: int = 0
    explain: bool = True
    path: list[tuple[float, float]] | None = Field(
        default=None, description="Ordered sample points for curved/spiral tracks"
    )
    note: str | None = None


class ComponentLayout(BaseModel):
    """VLM-produced structure of one component type (card, board, tile, token)."""

    ref_id: str
    shape: str
    dominant_colors: list[str] = Field(default_factory=list)
    component_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    crop_issue: str | None = None
    zones: list[ComponentZone] = Field(default_factory=list)
    confidence: float = 0.0


TrackTopology = Literal["line", "loop", "spiral", "rondel", "parallel", "branch"]
CellSpecial = Literal["start", "end", "bonus", "threshold", "none"]


class TrackCell(BaseModel):
    """One space on a track. Position on screen is computed by the renderer, not stored."""

    i: int = Field(description="0-based order along the track direction")
    value: int | None = Field(default=None, description="Number printed on the cell, if any")
    icons: list[str] = Field(default_factory=list)
    special: CellSpecial = "none"
    readable: bool = Field(default=True, description="False when occluded or too blurry")
    center: tuple[float, float] | None = Field(
        default=None, description="Rough crop-normalized center, only for minimap/highlight"
    )


class TrackSpec(BaseModel):
    """Ordered cells of one track; unrolled into a strip for explanation."""

    track_id: str
    topology: TrackTopology
    wraps: bool = False
    cell_count_stated: int | None = Field(
        default=None, description="Cell count stated in rulebook text, used for cross-checks"
    )
    cells: list[TrackCell] = Field(default_factory=list)


def check_track(spec: TrackSpec) -> list[str]:
    """Return human-readable consistency problems (empty list means the track looks sane)."""
    problems: list[str] = []
    indices = [c.i for c in spec.cells]
    if len(indices) != len(set(indices)):
        dupes = sorted({i for i in indices if indices.count(i) > 1})
        problems.append(f"duplicate cell index: {dupes}")
    if indices != sorted(indices):
        problems.append("cells are not ordered by index")
    if indices:
        missing = sorted(set(range(min(indices), max(indices) + 1)) - set(indices))
        if missing:
            problems.append(f"missing cells: {missing}")
        if spec.cell_count_stated is not None and max(indices) + 1 != spec.cell_count_stated:
            problems.append(f"cell count {max(indices) + 1} != stated {spec.cell_count_stated}")
    numbered = [
        (c.i, c.value) for c in sorted(spec.cells, key=lambda c: c.i) if c.value is not None
    ]
    for (i_a, v_a), (i_b, v_b) in zip(numbered, numbered[1:], strict=False):
        if v_b < v_a:
            problems.append(f"value decreases between cell {i_a} ({v_a}) and {i_b} ({v_b})")
    unreadable = [c.i for c in spec.cells if not c.readable]
    if unreadable:
        problems.append(f"unreadable cells need review: {unreadable}")
    return problems


def fill_sequential_values(spec: TrackSpec) -> TrackSpec:
    """Infer printed numbers for occluded cells when the readable ones equal their index offset."""
    known = [(c.i, c.value) for c in spec.cells if c.value is not None and c.readable]
    if len(known) < 3:
        return spec
    offsets = {v - i for i, v in known}
    if len(offsets) != 1:
        return spec
    offset = offsets.pop()
    cells = [
        c if c.value is not None else c.model_copy(update={"value": c.i + offset})
        for c in spec.cells
    ]
    return spec.model_copy(update={"cells": cells})


def interpolate_path(points: list[tuple[float, float]], count: int) -> list[tuple[float, float]]:
    """Place `count` evenly spaced (by arc length) points along a polyline."""
    if count <= 0 or not points:
        return []
    if len(points) == 1 or count == 1:
        return [points[0]] * count
    seg_len = [
        ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        for (ax, ay), (bx, by) in zip(points, points[1:], strict=False)
    ]
    total = sum(seg_len) or 1.0
    out: list[tuple[float, float]] = []
    for k in range(count):
        target = total * k / (count - 1)
        acc = 0.0
        for idx, length in enumerate(seg_len):
            if acc + length >= target or idx == len(seg_len) - 1:
                t = 0.0 if length == 0 else min(1.0, (target - acc) / length)
                (ax, ay), (bx, by) = points[idx], points[idx + 1]
                out.append((round(ax + (bx - ax) * t, 4), round(ay + (by - ay) * t, 4)))
                break
            acc += length
    return out


def list_image_regions(pdf_path: Path, min_side: float = 0.08) -> list[dict[str, float | int]]:
    """List embedded raster images with their page region and effective DPI.

    The same board or track is often printed several times in a rulebook (contents list,
    setup diagram, close-up example). Picking the highest effective DPI depiction is what
    makes small cell numbers legible for the VLM.
    """
    regions: list[dict[str, float | int]] = []
    doc = pymupdf.open(pdf_path)
    try:
        for page_index, page in enumerate(doc):
            pr = page.rect
            for info in page.get_image_info():
                box = pymupdf.Rect(info["bbox"]) & pr
                if box.is_empty:
                    continue
                w = box.width / pr.width
                h = box.height / pr.height
                if w < min_side or h < min_side or (w > 0.95 and h > 0.95):
                    continue
                full_w = pymupdf.Rect(info["bbox"]).width or 1.0
                regions.append(
                    {
                        "page_index": page_index,
                        "x": round((box.x0 - pr.x0) / pr.width, 4),
                        "y": round((box.y0 - pr.y0) / pr.height, 4),
                        "w": round(w, 4),
                        "h": round(h, 4),
                        "pixels_w": int(info["width"]),
                        "effective_dpi": round(info["width"] / (full_w / 72.0)),
                    }
                )
    finally:
        doc.close()
    return sorted(regions, key=lambda r: r["effective_dpi"], reverse=True)


def render_region(
    pdf_path: Path, page_index: int, bbox: tuple[float, float, float, float], dpi: int = 220
) -> Image.Image:
    """Render a normalized page region (x, y, w, h) to an RGB image."""
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_index]
        pr = page.rect
        x, y, w, h = bbox
        clip = pymupdf.Rect(
            x * pr.width,
            y * pr.height,
            min(pr.width, (x + w) * pr.width),
            min(pr.height, (y + h) * pr.height),
        )
        pix = page.get_pixmap(clip=clip, dpi=dpi)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def draw_grid(img: Image.Image, divisions: int = 10) -> Image.Image:
    """Overlay a labelled 0..1 grid so a VLM can report coordinates by reading tick marks."""
    out = img.copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size
    font = _font(max(12, min(w, h) // 30))
    for i in range(1, divisions):
        gx = round(w * i / divisions)
        gy = round(h * i / divisions)
        draw.line([(gx, 0), (gx, h)], fill=(220, 40, 40), width=1)
        draw.line([(0, gy), (w, gy)], fill=(220, 40, 40), width=1)
        label = f".{i}" if divisions == 10 else f"{i / divisions:.2f}"
        draw.text((gx + 2, 2), label, fill=(220, 40, 40), font=font)
        draw.text((2, gy + 2), label, fill=(220, 40, 40), font=font)
    return out


def draw_zones(img: Image.Image, zones: list[ComponentZone]) -> Image.Image:
    """Draw numbered zone rectangles (decor zones dashed-grey) for verification."""
    out = img.copy().convert("RGBA")
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    w, h = out.size
    font = _font(max(14, min(w, h) // 22))
    for idx, zone in enumerate(sorted(zones, key=lambda z: z.order), start=1):
        x, y, zw, zh = zone.rect
        box = [(x * w, y * h), ((x + zw) * w, (y + zh) * h)]
        color = (150, 150, 150) if not zone.explain else _ZONE_COLORS[(idx - 1) % len(_ZONE_COLORS)]
        draw.rectangle(box, fill=(*color, 40), outline=(*color, 255), width=3)
        if zone.path and len(zone.path) >= 2:
            pts = [(px * w, py * h) for px, py in zone.path]
            draw.line(pts, fill=(*color, 255), width=4, joint="curve")
            for px, py in pts:
                draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(*color, 255))
        tag = f"{idx} {zone.zone_id}"
        tx, ty = box[0][0] + 3, box[0][1] + 3
        bbox = draw.textbbox((tx, ty), tag, font=font)
        draw.rectangle([bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2], fill=(*color, 230))
        draw.text((tx, ty), tag, fill=(10, 10, 10, 255), font=font)
    return Image.alpha_composite(out, layer).convert("RGB")


def contact_sheet(images: list[Path], out_path: Path, height: int = 420) -> Path:
    """Place overlay images side by side at a common height for quick review."""
    loaded = [Image.open(p).convert("RGB") for p in images]
    scaled = [im.resize((max(1, round(im.width * height / im.height)), height)) for im in loaded]
    gap = 16
    sheet = Image.new(
        "RGB",
        (sum(im.width for im in scaled) + gap * (len(scaled) + 1), height + gap * 2),
        (24, 24, 28),
    )
    x = gap
    for im in scaled:
        sheet.paste(im, (x, gap))
        x += im.width + gap
    sheet.save(out_path)
    return out_path


def _parse_bbox(raw: str) -> tuple[float, float, float, float]:
    parts = [float(p) for p in raw.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be x,y,w,h")
    return parts[0], parts[1], parts[2], parts[3]


def main() -> None:
    parser = argparse.ArgumentParser(description="Component layout probe (grid / overlay)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("grid", "overlay", "page"):
        p = sub.add_parser(name)
        p.add_argument("--pdf", type=Path, required=True)
        p.add_argument("--page", type=int, required=True)
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--dpi", type=int, default=220)
        if name != "page":
            p.add_argument("--bbox", type=_parse_bbox, required=True)
        if name == "overlay":
            p.add_argument("--layout", type=Path, required=True, help="ComponentLayout JSON")

    sheet = sub.add_parser("sheet")
    sheet.add_argument("images", type=Path, nargs="+")
    sheet.add_argument("--out", type=Path, required=True)

    images = sub.add_parser("images", help="List embedded images by effective DPI")
    images.add_argument("--pdf", type=Path, required=True)
    images.add_argument("--top", type=int, default=15)

    check = sub.add_parser("check-track", help="Validate a TrackSpec JSON")
    check.add_argument("spec", type=Path)

    args = parser.parse_args()
    if args.cmd == "images":
        for region in list_image_regions(args.pdf)[: args.top]:
            print(json.dumps(region))
        return
    if args.cmd == "check-track":
        spec = fill_sequential_values(
            TrackSpec.model_validate(json.loads(args.spec.read_text("utf-8")))
        )
        problems = check_track(spec)
        print(json.dumps({"ok": not problems, "problems": problems}, ensure_ascii=False))
        return
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.cmd == "sheet":
        print(contact_sheet(args.images, args.out))
        return
    bbox = getattr(args, "bbox", (0.0, 0.0, 1.0, 1.0))
    img = render_region(args.pdf, args.page, bbox, dpi=args.dpi)
    if args.cmd in ("grid", "page"):
        draw_grid(img).save(args.out)
    else:
        layout = ComponentLayout.model_validate(json.loads(args.layout.read_text("utf-8")))
        draw_zones(img, layout.zones).save(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
