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
