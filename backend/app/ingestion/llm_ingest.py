import base64
import copy
import io
import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.agent.llm_client import LlmUsageLogger, LlmUsageRecord, _extract_json_block
from app.core.config import Settings
from app.ingestion.component_layout import draw_grid, render_region
from app.ingestion.pdf_parser import ParsedRulebook
from app.ingestion.prompt_loader import load_prompt_template
from app.ingestion.spatial_ref import SpatialReflectionEngine
from app.schemas.graph import GameOntologyBundle
from app.schemas.recipe import (
    ICON_SHAPE_VOCAB,
    ComponentLayout,
    ExpansionKind,
    ExpansionPatch,
    GameRecipe,
    NormalizedBBox,
)

logger = logging.getLogger(__name__)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

_KIND_DEFAULT_SHAPE: dict[str, str] = {
    "board": "board",
    "player_board": "player_board",
    "tile": "tile_square",
    "card": "card_std",
    "deck": "card_std",
    "token": "chip",
    "cube": "cube",
    "meeple": "meeple",
    "marker": "disc",
    "die": "die",
}

_CHAPTER_CHUNK_GROUPS: tuple[list[str], ...] = (
    ["overview", "setup"],
    ["core_concepts", "round_flow"],
    ["core_actions", "end_game"],
)


def sanitize_recipe_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize LLM-authored A2UI recipe dicts before strict Pydantic validation (§7-3).

    Unknown icon shapes coerce to kind defaults, oversized labels clamp cleanly, and
    dangling variant/zone/icon IDs are stripped with recorded ReviewNotes so pipeline runs
    never fail on visual metadata typos.
    """
    payload = copy.deepcopy(raw)
    review_notes: list[dict[str, Any]] = list(payload.get("review_notes") or [])
    valid_shapes = set(ICON_SHAPE_VOCAB)

    def _add_note(
        reason: str,
        *,
        step_id: str | None = None,
        component_id: str | None = None,
        zone_id: str | None = None,
    ) -> None:
        review_notes.append(
            {
                "step_id": step_id,
                "component_id": component_id,
                "zone_id": zone_id,
                "reason": reason[:200],
            }
        )

    components = list(payload.get("components") or [])
    comp_ids: set[str] = set()
    variant_ids_by_comp: dict[str, set[str]] = {}
    for comp in components:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("component_id") or "").strip()
        if cid:
            comp_ids.add(cid)
        kind = str(comp.get("kind") or "token")
        default_shape = _KIND_DEFAULT_SHAPE.get(kind, "token_chip")
        icon = comp.get("icon")
        if isinstance(icon, dict):
            raw_shape = str(icon.get("shape") or "").strip()
            if raw_shape not in valid_shapes:
                icon["shape"] = default_shape
                _add_note(
                    f"coerced unknown shape '{raw_shape}' to '{default_shape}'",
                    component_id=cid or None,
                )
            raw_color = icon.get("color_hex")
            if raw_color and not _HEX_COLOR_RE.match(str(raw_color)):
                icon["color_hex"] = None
                _add_note("cleared invalid color_hex", component_id=cid or None)
            lbl = str(icon.get("label") or comp.get("label") or "").strip()
            if len(lbl) > 8:
                icon["label"] = lbl[:4]
                _add_note(f"clamped icon.label '{lbl}'", component_id=cid or None)
            elif not lbl:
                icon["label"] = str(comp.get("label") or "기물").strip()[:4]
            if icon.get("label_en") and len(str(icon["label_en"])) > 16:
                icon["label_en"] = str(icon["label_en"]).strip()[:10]
            clean_variants: list[dict[str, Any]] = []
            v_ids: set[str] = set()
            for v in icon.get("variants") or []:
                if not isinstance(v, dict) or not v.get("variant_id"):
                    continue
                if v.get("color_hex") and not _HEX_COLOR_RE.match(str(v["color_hex"])):
                    v["color_hex"] = None
                v_ids.add(str(v["variant_id"]))
                clean_variants.append(v)
            icon["variants"] = clean_variants
            if cid:
                variant_ids_by_comp[cid] = v_ids

    icon_legend = [e for e in (payload.get("icon_legend") or []) if isinstance(e, dict)]
    valid_icon_ids = {str(e.get("icon_id") or "") for e in icon_legend if e.get("icon_id")}

    layouts = payload.get("component_layouts") or {}
    clean_layouts: dict[str, Any] = {}
    zones_by_comp: dict[str, set[str]] = {}
    if isinstance(layouts, dict):
        for cid, lay in layouts.items():
            if not isinstance(lay, dict):
                continue
            if comp_ids and cid not in comp_ids:
                _add_note(f"dropped orphan component_layout '{cid}'", component_id=cid)
                continue
            l_shape = str(lay.get("shape") or "").strip()
            if l_shape not in valid_shapes:
                lay["shape"] = "card_std" if lay.get("anatomy_class") == "card" else "board"
            z_ids: set[str] = set()
            for z in lay.get("zones") or []:
                if not isinstance(z, dict) or not z.get("zone_id"):
                    continue
                zid = str(z["zone_id"])
                z_ids.add(zid)
                kept_iids = [
                    iid for iid in (z.get("icon_ids") or []) if iid in valid_icon_ids
                ]
                if len(kept_iids) != len(z.get("icon_ids") or []):
                    _add_note(
                        f"stripped unknown icon_id in zone '{zid}'",
                        component_id=cid,
                        zone_id=zid,
                    )
                z["icon_ids"] = kept_iids
                if comp_ids and z.get("accepts"):
                    z["accepts"] = [a for a in z["accepts"] if a in comp_ids]
            zones_by_comp[cid] = z_ids
            clean_layouts[cid] = lay
    payload["component_layouts"] = clean_layouts

    track_ids = {
        str(t.get("track_id"))
        for t in (payload.get("tracks") or [])
        if isinstance(t, dict) and t.get("track_id")
    }

    for ch in payload.get("chapters") or []:
        if not isinstance(ch, dict):
            continue
        for st in ch.get("steps") or []:
            if not isinstance(st, dict):
                continue
            sid = str(st.get("step_id") or "")
            muts = st.get("mutations") or []
            for mut in muts:
                if not isinstance(mut, dict):
                    continue
                tcid = mut.get("target_component_id")
                if tcid and comp_ids and tcid not in comp_ids:
                    _add_note(f"cleared unknown target_component_id '{tcid}'", step_id=sid)
                    mut["target_component_id"] = None
                if (
                    mut.get("variant_id")
                    and tcid
                    and mut["variant_id"] not in variant_ids_by_comp.get(tcid, set())
                ):
                    _add_note(
                        f"cleared unknown variant_id '{mut['variant_id']}'",
                        step_id=sid,
                        component_id=tcid,
                    )
                    mut["variant_id"] = None
                to_cid = mut.get("to_component_id")
                if to_cid and comp_ids and to_cid not in comp_ids:
                    mut["to_component_id"] = None
                    mut["to_zone_id"] = None
                elif (
                    mut.get("to_zone_id")
                    and to_cid in zones_by_comp
                    and mut["to_zone_id"] not in zones_by_comp[to_cid]
                ):
                    _add_note(
                        f"cleared unknown to_zone_id '{mut['to_zone_id']}'",
                        step_id=sid,
                        component_id=to_cid,
                    )
                    mut["to_zone_id"] = None
                from_cid = mut.get("from_component_id")
                if from_cid and comp_ids and from_cid not in comp_ids:
                    mut["from_component_id"] = None
                    mut["from_zone_id"] = None
                elif (
                    mut.get("from_zone_id")
                    and from_cid in zones_by_comp
                    and mut["from_zone_id"] not in zones_by_comp[from_cid]
                ):
                    mut["from_zone_id"] = None

            sc = st.get("scene")
            if isinstance(sc, dict):
                if comp_ids and sc.get("focus_component_ids"):
                    sc["focus_component_ids"] = [
                        c for c in sc["focus_component_ids"] if c in comp_ids
                    ]
                focus_z_pool = {
                    z
                    for c in (sc.get("focus_component_ids") or [])
                    for z in zones_by_comp.get(c, set())
                }
                focus_qualified = {
                    f"{c}#{z}"
                    for c in (sc.get("focus_component_ids") or [])
                    for z in zones_by_comp.get(c, set())
                } | {
                    f"{c}#{z}"
                    for c, zs in zones_by_comp.items()
                    for z in zs
                }
                if sc.get("focus_zone_ids"):
                    sc["focus_zone_ids"] = [
                        z
                        for z in sc["focus_zone_ids"]
                        if z in focus_z_pool or z in focus_qualified
                    ]
                if sc.get("before") and comp_ids:
                    cleaned_before: list[dict[str, Any]] = []
                    for p in sc["before"]:
                        if not isinstance(p, dict) or p.get("component_id") not in comp_ids:
                            continue
                        at_val = str(p.get("at") or "")
                        if "#" in at_val:
                            target_cid, target_zid = at_val.split("#", 1)
                            if (
                                target_cid in zones_by_comp
                                and target_zid not in zones_by_comp[target_cid]
                            ):
                                p = {**p, "at": target_cid}
                        cleaned_before.append(p)
                    sc["before"] = cleaned_before
                if sc.get("track_id") and sc["track_id"] not in track_ids:
                    sc["track_id"] = None

            for av in st.get("action_variants") or []:
                if isinstance(av, dict) and isinstance(av.get("mutation_indexes"), list):
                    av["mutation_indexes"] = [
                        i
                        for i in av["mutation_indexes"]
                        if isinstance(i, int) and 0 <= i < len(muts)
                    ]

    payload["review_notes"] = review_notes
    return payload


class IngestionLlmRunner:
    """Runs Stages 1~4 ingestion prompts against Anthropic Messages API when key is set."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        base_url: str | None = None,
        usage_sink: Callable[[LlmUsageRecord], None] | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport
        resolved_base = (
            base_url
            if base_url is not None
            else (settings.anthropic_base_url or "https://api.anthropic.com")
        )
        self.base_url = resolved_base.rstrip("/")
        self.usage_logger = LlmUsageLogger(
            settings.queue_dir / "llm_usage.jsonl",
            usd_to_krw=settings.llm_usd_to_krw,
            sink=usage_sink,
        )

    @property
    def enabled(self) -> bool:
        return bool((self.settings.anthropic_api_key or "").strip())

    def _post_messages(
        self,
        *,
        purpose: str,
        game_id: str,
        model: str,
        system_prompt: str,
        user_content: list[dict[str, Any]],
        max_tokens: int = 4096,
    ) -> str:
        api_key = (self.settings.anthropic_api_key or "").strip()
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required for API-backed ingestion")

        capped_tokens = min(max(1, max_tokens), self.settings.llm_ingest_max_output_tokens)
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": capped_tokens,
            "temperature": 0.0,
            "system": [
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user_content}],
        }
        retryable_codes = {429, 500, 502, 503, 504, 529}
        data: dict[str, Any] = {}
        for attempt in range(3):
            try:
                with httpx.Client(
                    timeout=60.0,
                    transport=self.transport,
                    trust_env=False,
                ) as client:
                    resp = client.post(
                        f"{self.base_url}/v1/messages", headers=headers, json=payload
                    )
                    if resp.status_code in retryable_codes and attempt < 2:
                        time.sleep(0.5 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    break
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt >= 2:
                    raise
                time.sleep(0.5 * (2**attempt))

        blocks = data.get("content") or []
        text = "\n".join(
            str(b.get("text") or "")
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ).strip()
        usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        self.usage_logger.record(
            purpose=purpose,
            query_id=f"ingest:{game_id}:{purpose}",
            game_id=game_id,
            model=model,
            usage=usage_raw,
        )
        return text

    def run_glossary_stage(
        self,
        *,
        game_id: str,
        title_en: str,
        parsed: ParsedRulebook,
    ) -> dict[str, object]:
        tpl = load_prompt_template("ingest_glossary")
        sample_chunks = "\n".join(
            f"[p.{c.page_number}] {c.text[:400]}" for c in parsed.text_chunks[:18]
        )
        system_prompt = tpl.render(
            game_id=game_id,
            title_en=title_en,
            source_pdf_language="en",
            target_locales="ko,en",
            official_ko_pdf_text="",
            reference_pdf_text=sample_chunks,
            total_pages=parsed.total_pages,
            web_glossary_snippets="",
        )
        raw = self._post_messages(
            purpose="ingest_glossary",
            game_id=game_id,
            model=self.settings.llm_ingest_model,
            system_prompt=system_prompt,
            user_content=[
                {
                    "type": "text",
                    "text": (
                        f"Extract glossary JSON for game_id='{game_id}', title_en='{title_en}'. "
                        f"Text sample:\n{sample_chunks[:6000]}"
                    ),
                }
            ],
            max_tokens=3000,
        )
        parsed_json = _extract_json_block(raw)
        if parsed_json is None:
            raise ValueError("Stage 1 ingest_glossary did not return valid JSON")
        return parsed_json

    def run_catalog_stage(
        self,
        *,
        game_id: str,
        pdf_path: Path | None,
        som_dir: Path,
        glossary_data: dict[str, object],
        refined_boxes_by_page: dict[int, list[NormalizedBBox]],
    ) -> dict[str, object]:
        tpl = load_prompt_template("ingest_catalog")
        engine = SpatialReflectionEngine(max_retries=2)
        image_blocks: list[dict[str, Any]] = []
        region_summary: list[dict[str, object]] = []
        som_dir.mkdir(parents=True, exist_ok=True)

        for page_idx in sorted(refined_boxes_by_page.keys())[:6]:
            boxes = refined_boxes_by_page[page_idx][:6]
            region_summary.append(
                {
                    "page_index": page_idx,
                    "page_number": page_idx + 1,
                    "boxes": [b.model_dump(mode="json") for b in boxes],
                }
            )
            if pdf_path is not None and pdf_path.is_file() and boxes:
                som_path = engine.render_set_of_mark(
                    pdf_path=pdf_path,
                    page_index=page_idx,
                    boxes=boxes,
                    output_dir=som_dir,
                )
                if som_path.is_file():
                    b64 = base64.b64encode(som_path.read_bytes()).decode("ascii")
                    image_blocks.append(
                        {
                            "type": "text",
                            "text": f"Page {page_idx + 1} Set-of-Mark image:",
                        }
                    )
                    image_blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64,
                            },
                        }
                    )

        system_prompt = tpl.render(
            game_id=game_id,
            glossary_json=json.dumps(glossary_data, ensure_ascii=False)[:4000],
            page_summaries_or_som_images=f"{len(region_summary)} Set-of-Mark pages attached",
            detected_visual_regions=json.dumps(region_summary, ensure_ascii=False),
            icon_shape_vocab=", ".join(ICON_SHAPE_VOCAB),
        )
        user_content: list[dict[str, Any]] = [
            *image_blocks,
            {
                "type": "text",
                "text": (
                    f"Produce Stage 2 catalog JSON {{'catalog': [...]}} for '{game_id}'. "
                    f"Regions:\n{json.dumps(region_summary, ensure_ascii=False)}"
                ),
            },
        ]
        raw = self._post_messages(
            purpose="ingest_catalog",
            game_id=game_id,
            model=self.settings.llm_ingest_model,
            system_prompt=system_prompt,
            user_content=user_content,
            max_tokens=3000,
        )
        parsed_json = _extract_json_block(raw)
        if parsed_json is None or not isinstance(parsed_json.get("catalog"), list):
            raise ValueError("Stage 2 ingest_catalog did not return JSON with 'catalog' list")
        return parsed_json

    def run_ontology_stage(
        self,
        *,
        game_id: str,
        parsed: ParsedRulebook,
        glossary_data: dict[str, object],
        catalog_data: dict[str, object],
    ) -> GameOntologyBundle:
        tpl = load_prompt_template("ingest_ontology")
        chunks_text = "\n".join(
            f"[p.{c.page_number}] {c.text[:500]}" for c in parsed.text_chunks[:40]
        )
        canonical_path = self.settings.ontology_dir / "00_canonical_mechanics.json"
        canonical_ids = (
            "cm:engine_building, cm:set_collection, cm:hand_management, cm:worker_placement"
        )
        if canonical_path.is_file():
            try:
                raw_canon = json.loads(canonical_path.read_text(encoding="utf-8"))
                ids = [
                    str(n["node_id"])
                    for n in raw_canon.get("nodes", [])
                    if isinstance(n, dict) and n.get("node_id")
                ]
                if ids:
                    canonical_ids = ", ".join(ids)
            except (OSError, json.JSONDecodeError):
                pass

        system_prompt = tpl.render(
            game_id=game_id,
            total_pages=parsed.total_pages,
            glossary_json=json.dumps(glossary_data, ensure_ascii=False)[:3500],
            component_catalog_json=json.dumps(catalog_data, ensure_ascii=False)[:3500],
            rulebook_chunks_p1_to_appendix=chunks_text[:8000],
            canonical_mechanics_list=canonical_ids,
            existing_games_ontology_summaries="[]",
            similarity_threshold=self.settings.similarity_analogy_threshold,
        )
        models = [self.settings.llm_ingest_model]
        if self.settings.llm_ingest_escalation_model != self.settings.llm_ingest_model:
            models.append(self.settings.llm_ingest_escalation_model)
        last_exc: Exception | None = None
        for idx, model_name in enumerate(models):
            raw = self._post_messages(
                purpose="ingest_ontology" if idx == 0 else "ingest_ontology_escalation",
                game_id=game_id,
                model=model_name,
                system_prompt=system_prompt,
                user_content=[
                    {
                        "type": "text",
                        "text": f"Extract Stage 3 GameOntologyBundle JSON for '{game_id}'.",
                    }
                ],
                max_tokens=4096,
            )
            try:
                parsed_json = _extract_json_block(raw)
                if parsed_json is None:
                    raise ValueError("Missing JSON block")
                return GameOntologyBundle.model_validate(parsed_json)
            except Exception as exc:
                last_exc = exc
        raise ValueError(f"Stage 3 ingest_ontology failed validation: {last_exc}")

    def run_components_stage(
        self,
        *,
        game_id: str,
        parsed: ParsedRulebook,
        glossary_data: dict[str, object],
        catalog_data: dict[str, object] | None = None,
        anatomy_zones: dict[str, list[dict[str, object]]] | None = None,
        pdf_path: Path | None = None,
    ) -> list[dict[str, Any]]:
        """Execute Stage 4a (`ingest_components` v1.0) returning normalized `components[]` dicts."""
        tpl = load_prompt_template("ingest_components")
        supported_pcs = glossary_data.get("supported_player_counts") or [2, 3, 4]
        catalog_json = json.dumps(catalog_data or {"catalog": []}, ensure_ascii=False)
        anatomy_json = json.dumps(anatomy_zones or {}, ensure_ascii=False)
        system_prompt = tpl.render(
            game_id=game_id,
            glossary_json=json.dumps(glossary_data, ensure_ascii=False),
            component_catalog_json=catalog_json,
            anatomy_zones_json=anatomy_json,
            icon_shape_vocab=", ".join(ICON_SHAPE_VOCAB),
            supported_player_counts=json.dumps(supported_pcs),
        )
        image_blocks: list[dict[str, Any]] = []
        if pdf_path is not None and pdf_path.is_file():
            import pymupdf

            with pymupdf.open(pdf_path) as doc:
                for page_idx in range(min(3, len(doc))):
                    pix = doc[page_idx].get_pixmap(dpi=110)
                    b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
                    image_blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64,
                            },
                        }
                    )
        raw = self._post_messages(
            purpose="ingest_components",
            game_id=game_id,
            model=self.settings.llm_ingest_model,
            system_prompt=system_prompt,
            user_content=[
                *image_blocks,
                {
                    "type": "text",
                    "text": (
                        f"Extract Stage 4a components JSON {{'components': [...]}} for '{game_id}'."
                    ),
                },
            ],
            max_tokens=6000,
        )
        parsed_json = _extract_json_block(raw)
        if parsed_json is None or not isinstance(parsed_json.get("components"), list):
            raise ValueError("Stage 4a ingest_components did not return 'components' list")
        sanitized = sanitize_recipe_payload({"components": parsed_json["components"]})
        return list(sanitized["components"])

    def run_component_layout_stage(
        self,
        *,
        game_id: str,
        parsed: ParsedRulebook,
        glossary_data: dict[str, object],
        components: list[dict[str, Any]] | None = None,
        catalog_data: dict[str, object] | None = None,
        ontology: GameOntologyBundle | None = None,
        pdf_path: Path | None = None,
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        """Run Stage 2.5 (`ingest_component_layout` v2.2) across `has_anatomy`/`needs_anatomy`."""
        tpl = load_prompt_template("ingest_component_layout")
        source_pool: list[dict[str, Any]] = list(components or [])
        if not source_pool and isinstance(catalog_data, dict):
            source_pool = [
                c
                for c in (catalog_data.get("catalog") or [])
                if isinstance(c, dict)
            ]
        raw_targets = [
            c
            for c in source_pool
            if isinstance(c, dict) and (c.get("has_anatomy") or c.get("needs_anatomy"))
        ]
        # Process cards before boards/player_boards so shared icon_legend accumulates cleanly;
        # cap to <=3 boards and <=5 cards/tiles per a2ui_spec §5.
        class_priority = {"card": 0, "deck": 0, "tile": 1, "player_board": 2, "board": 3}
        raw_targets.sort(
            key=lambda c: class_priority.get(
                str(c.get("kind") or c.get("anatomy_class") or "board"), 2
            )
        )
        targets: list[dict[str, Any]] = []
        board_cnt = 0
        card_cnt = 0
        for comp in raw_targets:
            aclass = str(comp.get("anatomy_class") or comp.get("kind") or "board")
            if aclass in {"board", "player_board", "track_board"}:
                if board_cnt >= 3:
                    continue
                board_cnt += 1
            else:
                if card_cnt >= 5:
                    continue
                card_cnt += 1
            targets.append(comp)

        catalog_items = {
            str(item.get("ref_id")): item
            for item in (catalog_data or {}).get("catalog", [])
            if isinstance(item, dict) and item.get("ref_id")
        }
        onto_nodes_json = (
            json.dumps([n.model_dump(mode="json") for n in ontology.nodes[:30]], ensure_ascii=False)
            if ontology is not None
            else "[]"
        )

        layouts: dict[str, dict[str, Any]] = {}
        icon_legend: list[dict[str, Any]] = []
        seen_icon_ids: set[str] = set()
        rule_chunks_text = "\n".join(
            f"[p.{c.page_number}] {c.text[:700]}" for c in parsed.text_chunks[:30]
        )

        for comp in targets:
            cid = str(comp.get("component_id") or "")
            if not cid:
                continue
            kind = str(comp.get("kind") or comp.get("anatomy_class") or "board")
            anatomy_class = str(
                comp.get("anatomy_class")
                or (
                    "card"
                    if kind in {"card", "deck"}
                    else "player_board"
                    if kind == "player_board"
                    else "board"
                )
            )
            user_blocks: list[dict[str, Any]] = []
            ref_id = str(comp.get("ref_id") or cid)
            cat_item = catalog_items.get(ref_id, comp if comp.get("source_bbox") else None)
            has_crop = False
            if pdf_path is not None and pdf_path.is_file() and isinstance(cat_item, dict):
                bbox = cat_item.get("source_bbox")
                if isinstance(bbox, dict):
                    try:
                        img = render_region(
                            pdf_path,
                            int(bbox.get("page_index", 0)),
                            (
                                float(bbox.get("x", 0.0)),
                                float(bbox.get("y", 0.0)),
                                float(bbox.get("w", 0.5)),
                                float(bbox.get("h", 0.5)),
                            ),
                        )
                        grid_img = draw_grid(img, divisions=10)
                        buf = io.BytesIO()
                        grid_img.save(buf, format="PNG")
                        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                        has_crop = True
                        user_blocks.append(
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": b64,
                                },
                            }
                        )
                    except Exception as exc:
                        logger.warning("Component crop render failed for %s: %s", cid, exc)

            explaining_pages = comp.get("explaining_pages") or []
            if isinstance(explaining_pages, list) and explaining_pages:
                exp_chunks = [
                    f"[p.{c.page_number}] {c.text[:900]}"
                    for c in parsed.text_chunks
                    if c.page_number in explaining_pages
                ]
                explaining_text = "\n".join(exp_chunks) or rule_chunks_text
            else:
                explaining_text = rule_chunks_text

            source_page = comp.get("source_page")
            if source_page is None and isinstance(cat_item, dict):
                bbox = cat_item.get("source_bbox")
                if isinstance(bbox, dict) and bbox.get("page_index") is not None:
                    source_page = int(bbox["page_index"]) + 1

            system_prompt = tpl.render(
                game_id=game_id,
                ref_id=ref_id,
                component_label=str(comp.get("label") or cid),
                glossary_json=json.dumps(glossary_data, ensure_ascii=False),
                grid_crop_image="attached" if has_crop else "none",
                component_kind=kind,
                explaining_pages_text=explaining_text,
                icon_legend_so_far_json=json.dumps(icon_legend, ensure_ascii=False),
                ontology_nodes_json=onto_nodes_json,
                source_page=source_page or 1,
                anatomy_class=anatomy_class,
                faces_and_variants_json=json.dumps(
                    {
                        "faces": comp.get("faces"),
                        "variants": (comp.get("icon") or {}).get("variants")
                        if isinstance(comp.get("icon"), dict)
                        else None,
                    },
                    ensure_ascii=False,
                ),
                known_tracks_json="[]",
                icon_shape_vocab=", ".join(ICON_SHAPE_VOCAB),
                max_depth=1,
            )
            user_blocks.append(
                {
                    "type": "text",
                    "text": (
                        f"Extract ComponentLayout JSON for '{cid}' "
                        f"(anatomy_class={anatomy_class})."
                    ),
                }
            )
            raw = self._post_messages(
                purpose="ingest_component_layout",
                game_id=game_id,
                model=self.settings.llm_ingest_model,
                system_prompt=system_prompt,
                user_content=user_blocks,
                max_tokens=4096,
            )
            parsed_json = _extract_json_block(raw)
            if not isinstance(parsed_json, dict):
                continue
            for entry in (
                parsed_json.get("icon_legend_added")
                or parsed_json.get("icon_legend")
                or []
            ):
                if isinstance(entry, dict) and entry.get("icon_id"):
                    iid = str(entry["icon_id"])
                    if iid not in seen_icon_ids:
                        seen_icon_ids.add(iid)
                        icon_legend.append(entry)
            lay_dict = (
                parsed_json["layout"]
                if isinstance(parsed_json.get("layout"), dict)
                else parsed_json
            )
            lay_dict = {
                **lay_dict,
                "component_id": cid,
                "anatomy_class": lay_dict.get("anatomy_class") or anatomy_class,
                "shape": lay_dict.get("shape")
                or ("card_std" if anatomy_class == "card" else "board"),
            }
            validated = ComponentLayout.model_validate(
                sanitize_recipe_payload(
                    {
                        "components": [comp],
                        "icon_legend": icon_legend,
                        "component_layouts": {cid: lay_dict},
                    }
                )["component_layouts"][cid]
            )
            layouts[cid] = validated.model_dump(mode="json")

        return layouts, icon_legend

    def run_recipe_stage(
        self,
        *,
        game_id: str,
        parsed: ParsedRulebook,
        glossary_data: dict[str, object],
        catalog_data: dict[str, object],
        ontology: GameOntologyBundle,
        components: list[dict[str, Any]] | None = None,
        component_layouts: dict[str, dict[str, Any]] | None = None,
        icon_legend: list[dict[str, Any]] | None = None,
    ) -> GameRecipe:
        """Run Stage 4b (`ingest_recipe` v1.8) split by chapter pairs to avoid truncation."""
        tpl = load_prompt_template("ingest_recipe")
        supported_pcs = glossary_data.get("supported_player_counts") or [2, 3, 4]
        modes = glossary_data.get("modes") or []
        factions = glossary_data.get("factions") or []
        asym = glossary_data.get("asymmetry_level") or "symmetric"
        base_components = list(
            components
            if components is not None
            else (glossary_data.get("components") or [])
        )
        layouts_map = dict(component_layouts or {})
        legend_list = list(icon_legend or [])

        enriched_components: list[dict[str, Any]] = []
        for comp in base_components:
            if not isinstance(comp, dict):
                continue
            cid = str(comp.get("component_id") or "")
            lay = layouts_map.get(cid)
            anatomy_zones = [
                {
                    "zone_id": z.get("zone_id"),
                    "short": z.get("short") or z.get("label"),
                    "role": z.get("role"),
                }
                for z in (lay.get("zones") or [])
                if isinstance(z, dict)
            ] if isinstance(lay, dict) else []
            enriched_components.append({**comp, "anatomy_zones": anatomy_zones})

        merged_recipe: dict[str, Any] = {}
        merged_chapters: list[dict[str, Any]] = []
        models = [self.settings.llm_ingest_model]
        if self.settings.llm_ingest_escalation_model != self.settings.llm_ingest_model:
            models.append(self.settings.llm_ingest_escalation_model)

        glossary_str = json.dumps(glossary_data, ensure_ascii=False)
        catalog_str = json.dumps(catalog_data, ensure_ascii=False)
        ontology_str = ontology.model_dump_json()
        components_str = json.dumps(enriched_components, ensure_ascii=False)
        legend_str = json.dumps(legend_list, ensure_ascii=False)

        for group in _CHAPTER_CHUNK_GROUPS:
            system_prompt = tpl.render(
                game_id=game_id,
                chapter_ids=json.dumps(group),
                icon_shape_vocab=", ".join(ICON_SHAPE_VOCAB),
                asymmetry_level=asym,
                factions=json.dumps(factions, ensure_ascii=False),
                supported_player_counts=json.dumps(supported_pcs),
                modes_json=json.dumps(modes, ensure_ascii=False),
                components_json=components_str,
                component_registry_json=components_str,
                icon_legend_json=legend_str,
                tracks_json="[]",
                total_pages=parsed.total_pages,
                glossary_json=glossary_str,
                component_catalog_json=catalog_str,
                ontology_bundle_json=ontology_str,
            )
            parsed_chunk: dict[str, Any] | None = None
            last_exc: Exception | None = None
            for idx, model_name in enumerate(models):
                raw = self._post_messages(
                    purpose="ingest_recipe" if idx == 0 else "ingest_recipe_escalation",
                    game_id=game_id,
                    model=model_name,
                    system_prompt=system_prompt,
                    user_content=[
                        {
                            "type": "text",
                            "text": (
                                f"Synthesize Stage 4b chapters {group} JSON for '{game_id}'."
                            ),
                        }
                    ],
                    max_tokens=8192,
                )
                try:
                    candidate = _extract_json_block(raw)
                    if candidate is None or not isinstance(candidate.get("chapters"), list):
                        raise ValueError("Missing chapters list in JSON block")
                    parsed_chunk = candidate
                    break
                except Exception as exc:
                    last_exc = exc
            if parsed_chunk is None:
                raise ValueError(
                    f"Stage 4b ingest_recipe chunk {group} failed validation: {last_exc}"
                )
            if not merged_recipe:
                merged_recipe = {
                    k: v
                    for k, v in parsed_chunk.items()
                    if k != "chapters"
                }
            else:
                for key in ("review_notes", "glossary", "tracks", "coverage"):
                    if isinstance(parsed_chunk.get(key), list):
                        merged_recipe[key] = [
                            *(merged_recipe.get(key) or []),
                            *parsed_chunk[key],
                        ]
                if not merged_recipe.get("player_aid") and parsed_chunk.get("player_aid"):
                    merged_recipe["player_aid"] = parsed_chunk["player_aid"]
            raw_group_chapters = [
                ch
                for ch in parsed_chunk["chapters"]
                if isinstance(ch, dict) and ch.get("chapter_id") in group
            ]
            merged_chapters.extend(
                raw_group_chapters
                or [ch for ch in parsed_chunk["chapters"] if isinstance(ch, dict)]
            )

        merged_recipe["chapters"] = merged_chapters
        merged_recipe.setdefault("bgg_id", 0)
        merged_recipe.setdefault("supported_player_counts", list(supported_pcs))
        merged_recipe.setdefault("canonical_mechanics", [])
        if base_components:
            merged_recipe["components"] = base_components
        if layouts_map:
            merged_recipe["component_layouts"] = layouts_map
        if legend_list:
            merged_recipe["icon_legend"] = legend_list
        sanitized = sanitize_recipe_payload(merged_recipe)
        return GameRecipe.model_validate(sanitized)

    def run_expansion_patch_stage(
        self,
        *,
        base_recipe: GameRecipe,
        base_ontology: GameOntologyBundle,
        expansion_id: str,
        kind: ExpansionKind,
        parsed: ParsedRulebook,
        pdf_path: Path | None = None,
    ) -> ExpansionPatch:
        """Execute `ingest_expansion_patch.yaml` with all 11 required inputs."""
        tpl = load_prompt_template("ingest_expansion_patch")
        base_outline = [
            {
                "chapter_id": ch.chapter_id.value,
                "steps": [
                    {
                        "step_id": st.step_id,
                        "title": st.title,
                        "rulebook_page": st.rulebook_page,
                        "player_counts": st.player_counts,
                    }
                    for st in ch.steps
                ],
            }
            for ch in base_recipe.chapters
        ]
        outline_payload = {
            "game_id": base_recipe.game_id,
            "recipe_version": base_recipe.recipe_version,
            "supported_player_counts": base_recipe.supported_player_counts,
            "modes": [m.model_dump(mode="json") for m in base_recipe.modes],
            "chapters": base_outline,
        }
        pages_text = "\n\n".join(
            f"[p.{chunk.page_number}] {chunk.text[:800]}"
            for chunk in parsed.text_chunks[:30]
        )

        image_blocks: list[dict[str, Any]] = []
        image_indices: list[int] = []
        if pdf_path is not None and pdf_path.is_file():
            import pymupdf

            with pymupdf.open(pdf_path) as doc:
                for page_idx in range(min(4, len(doc))):
                    pix = doc[page_idx].get_pixmap(dpi=110)
                    b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
                    image_blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64,
                            },
                        }
                    )
                    image_indices.append(page_idx)

        system_prompt = tpl.render(
            base_game_id=base_recipe.game_id,
            expansion_id=expansion_id,
            kind=kind,
            base_recipe_version=base_recipe.recipe_version,
            base_recipe_outline_json=json.dumps(outline_payload, ensure_ascii=False)[:4500],
            base_components_json=json.dumps(
                [c.model_dump(mode="json") for c in base_recipe.components],
                ensure_ascii=False,
            )[:3000],
            base_ontology_summary_json=json.dumps(
                [
                    {
                        "node_id": n.node_id,
                        "node_type": n.node_type.value,
                        "title": n.title,
                    }
                    for n in base_ontology.nodes
                ],
                ensure_ascii=False,
            )[:3500],
            base_glossary_json=json.dumps(
                [g.model_dump(mode="json") for g in base_recipe.glossary],
                ensure_ascii=False,
            )[:3000],
            expansion_pdf_text_by_page=pages_text[:7500],
            expansion_page_images=json.dumps(
                {"attached_page_indices": image_indices, "total_pages": parsed.total_pages}
            ),
            total_pages=parsed.total_pages,
        )
        user_content: list[dict[str, Any]] = [
            *image_blocks,
            {
                "type": "text",
                "text": (
                    f"Generate ExpansionPatch JSON for expansion_id='{expansion_id}' "
                    f"(base_game_id='{base_recipe.game_id}', kind='{kind}')."
                ),
            },
        ]
        models = [self.settings.llm_ingest_model]
        if self.settings.llm_ingest_escalation_model != self.settings.llm_ingest_model:
            models.append(self.settings.llm_ingest_escalation_model)
        last_exc: Exception | None = None
        for idx, model_name in enumerate(models):
            raw = self._post_messages(
                purpose=(
                    "ingest_expansion_patch"
                    if idx == 0
                    else "ingest_expansion_patch_escalation"
                ),
                game_id=expansion_id,
                model=model_name,
                system_prompt=system_prompt,
                user_content=user_content,
                max_tokens=4096,
            )
            try:
                parsed_json = _extract_json_block(raw)
                if parsed_json is None:
                    raise ValueError("Missing JSON block")
                return ExpansionPatch.model_validate(parsed_json)
            except Exception as exc:
                last_exc = exc
        raise ValueError(f"ingest_expansion_patch failed validation: {last_exc}")
