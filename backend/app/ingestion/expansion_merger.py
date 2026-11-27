from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from app.agent.queue import atomic_write_json, validate_safe_id
from app.ingestion.pdf_parser import RulebookPdfParser
from app.ingestion.prompt_loader import load_prompt_template
from app.ingestion.run_pipeline import CheckpointPaths, verify_recipe_and_ontology
from app.schemas.graph import EdgeType, GameOntologyBundle, GraphEdge, GraphNode, NodeType
from app.schemas.recipe import (
    ChapterId,
    ChapterSlide,
    ExpansionChangeSummaryItem,
    ExpansionKind,
    ExpansionOntologyDelta,
    ExpansionPatch,
    ExpansionSummary,
    GameRecipe,
    OfficialPdfInfo,
    PatchInsertOp,
    PatchRemoveOp,
    PatchReplaceOp,
    SlideStep,
)

logger = logging.getLogger(__name__)


class ExpansionMergeError(ValueError):
    """Raised when merging one or more ExpansionPatch files fails deterministic validation."""

    def __init__(
        self,
        errors: list[str],
        *,
        needs_rebase_ids: list[str] | None = None,
        code: str = "expansion_merge_failed",
    ) -> None:
        self.errors = list(errors)
        self.needs_rebase_ids = list(needs_rebase_ids or [])
        self.code = code
        super().__init__(f"{code}: {'; '.join(errors)}")


@dataclass
class ExpansionMergeResult:
    """Merged recipe + ontology bundle paired with deterministic verification status."""

    recipe: GameRecipe
    ontology: GameOntologyBundle
    applied_expansion_ids: list[str] = field(default_factory=list)
    change_summary: list[ExpansionChangeSummaryItem] = field(default_factory=list)
    needs_rebase_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and not self.needs_rebase_ids


def discover_expansion_patches(
    expansions_dir: Path,
    base_game_id: str,
) -> dict[str, ExpansionPatch]:
    """Load all ExpansionPatch JSON files under `data/expansions/{base_game_id}/*.json`."""
    safe_base = validate_safe_id(base_game_id, field_name="game_id")
    game_dir = expansions_dir / safe_base
    if not game_dir.is_dir():
        return {}
    patches: dict[str, ExpansionPatch] = {}
    for path in sorted(game_dir.glob("*.json")):
        if path.name.startswith("."):
            continue
        try:
            patch = ExpansionPatch.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Skipping invalid expansion patch %s: %s", path, exc)
            continue
        if patch.base_game_id != safe_base:
            logger.warning(
                "Skipping expansion patch %s: base_game_id=%r != %r",
                path,
                patch.base_game_id,
                safe_base,
            )
            continue
        patches[patch.expansion_id] = patch
    return patches


def save_expansion_patch(expansions_dir: Path, patch: ExpansionPatch) -> Path:
    """Atomically write an ExpansionPatch JSON under `data/expansions/{base}/{expansion}.json`."""
    safe_base = validate_safe_id(patch.base_game_id, field_name="base_game_id")
    safe_exp = validate_safe_id(patch.expansion_id, field_name="expansion_id")
    base_dir = expansions_dir.resolve()
    target = (base_dir / safe_base / f"{safe_exp}.json").resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError("Expansion patch target path escaped expansions directory")
    return atomic_write_json(target, patch.model_dump_json(indent=2) + "\n")


def _find_step_location(
    chapters: dict[ChapterId, ChapterSlide],
    step_id: str,
) -> tuple[ChapterSlide, int] | None:
    for chapter in chapters.values():
        for idx, step in enumerate(chapter.steps):
            if step.step_id == step_id:
                return chapter, idx
    return None


def merge_expansions(
    base_recipe: GameRecipe,
    base_ontology: GameOntologyBundle,
    patches: Sequence[ExpansionPatch],
    *,
    pdf_path: Path | None = None,
    verify: bool = True,
) -> ExpansionMergeResult:
    """Deterministically apply sorted ExpansionPatch payloads on top of a base recipe/ontology."""
    if not patches:
        return ExpansionMergeResult(
            recipe=base_recipe.model_copy(deep=True),
            ontology=base_ontology.model_copy(deep=True),
        )

    sorted_patches = sorted(patches, key=lambda p: (p.merge_priority, p.expansion_id))
    active_ids = {p.expansion_id for p in sorted_patches}
    errors: list[str] = []
    needs_rebase: set[str] = set()

    for patch in sorted_patches:
        if patch.base_game_id != base_recipe.game_id:
            errors.append(
                f"base_game_mismatch:{patch.expansion_id}:{patch.base_game_id}!={base_recipe.game_id}"
            )
        for req in patch.requires:
            if req not in active_ids:
                errors.append(f"missing_requirement:{patch.expansion_id}:{req}")
        for conflict in patch.conflicts_with:
            if conflict in active_ids:
                errors.append(f"expansion_conflict:{patch.expansion_id}:{conflict}")

    chapters_by_id: dict[ChapterId, ChapterSlide] = {
        chapter.chapter_id: chapter.model_copy(update={"steps": list(chapter.steps)})
        for chapter in base_recipe.chapters
    }
    components_by_id = {comp.component_id: comp for comp in base_recipe.components}
    glossary_by_id = {term.term_id: term for term in base_recipe.glossary}
    modes_by_id = {mode.mode_id: mode for mode in base_recipe.modes}
    supported_counts = set(base_recipe.supported_player_counts)

    nodes_by_id = {node.node_id: node for node in base_ontology.nodes}
    edges = list(base_ontology.edges)
    touched_steps: dict[str, tuple[str, str]] = {}
    changes: list[ExpansionChangeSummaryItem] = []

    for patch in sorted_patches:
        supported_counts.update(patch.player_counts_added)
        for mode in patch.modes_added:
            modes_by_id[mode.mode_id] = mode
        for removed_comp_id in patch.components_removed:
            components_by_id.pop(removed_comp_id, None)
        for comp in patch.components_added:
            components_by_id[comp.component_id] = comp
        for term in patch.glossary_added:
            glossary_by_id[term.term_id] = term

        removed_node_ids = set(patch.ontology.nodes_removed)
        if removed_node_ids:
            for nid in removed_node_ids:
                nodes_by_id.pop(nid, None)
            edges = [
                edge
                for edge in edges
                if edge.source_id not in removed_node_ids and edge.target_id not in removed_node_ids
            ]
        for node in patch.ontology.nodes_added:
            nodes_by_id[node.node_id] = node
        seen_edges = {
            (e.source_id, e.target_id, e.edge_type, e.delta_note) for e in edges
        }
        for edge in patch.ontology.edges_added:
            edge_key = (edge.source_id, edge.target_id, edge.edge_type, edge.delta_note)
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                edges.append(edge)

        patch_had_summary = bool(patch.change_summary)
        changes.extend(patch.change_summary)

        for op in patch.ops:
            if isinstance(op, PatchInsertOp):
                chapter = chapters_by_id.get(op.chapter_id)
                if chapter is None:
                    errors.append(f"unknown_chapter:{patch.expansion_id}:{op.chapter_id.value}")
                    continue
                stamped: SlideStep = op.step.model_copy(update={"origin": patch.expansion_id})
                prev = touched_steps.get(stamped.step_id)
                if prev is not None and prev[0] != patch.expansion_id:
                    errors.append(
                        f"patch_op_collision:{stamped.step_id}:{prev[0]}:{patch.expansion_id}"
                    )
                    continue
                touched_steps[stamped.step_id] = (patch.expansion_id, "insert")
                if any(st.step_id == stamped.step_id for st in chapter.steps):
                    errors.append(f"duplicate_step_id:{patch.expansion_id}:{stamped.step_id}")
                    continue
                if op.after_step_id is not None:
                    loc = _find_step_location({op.chapter_id: chapter}, op.after_step_id)
                    if loc is None:
                        needs_rebase.add(patch.expansion_id)
                        errors.append(
                            f"needs_rebase:{patch.expansion_id}:missing_after_step:{op.after_step_id}"
                        )
                        continue
                    chapter.steps.insert(loc[1] + 1, stamped)
                elif op.before_step_id is not None:
                    loc = _find_step_location({op.chapter_id: chapter}, op.before_step_id)
                    if loc is None:
                        needs_rebase.add(patch.expansion_id)
                        errors.append(
                            "needs_rebase:"
                            f"{patch.expansion_id}:missing_before_step:{op.before_step_id}"
                        )
                        continue
                    chapter.steps.insert(loc[1], stamped)
                else:
                    chapter.steps.append(stamped)
                if not patch_had_summary:
                    changes.append(
                        ExpansionChangeSummaryItem(
                            step_id=stamped.step_id,
                            chapter_id=op.chapter_id,
                            kind="added",
                            summary_ko=stamped.title,
                            summary_en=stamped.title_en,
                        )
                    )
            elif isinstance(op, PatchReplaceOp):
                prev = touched_steps.get(op.step_id)
                if prev is not None and prev[0] != patch.expansion_id:
                    errors.append(
                        f"patch_op_collision:{op.step_id}:{prev[0]}:{patch.expansion_id}"
                    )
                    continue
                touched_steps[op.step_id] = (patch.expansion_id, "replace")
                loc = _find_step_location(chapters_by_id, op.step_id)
                if loc is None:
                    needs_rebase.add(patch.expansion_id)
                    errors.append(f"needs_rebase:{patch.expansion_id}:missing_step:{op.step_id}")
                    continue
                target_chapter, idx = loc
                stamped = op.step.model_copy(update={"origin": patch.expansion_id})
                target_chapter.steps[idx] = stamped
                if not patch_had_summary:
                    changes.append(
                        ExpansionChangeSummaryItem(
                            step_id=stamped.step_id,
                            chapter_id=target_chapter.chapter_id,
                            kind="modified",
                            summary_ko=stamped.title,
                            summary_en=stamped.title_en,
                        )
                    )
            elif isinstance(op, PatchRemoveOp):
                prev = touched_steps.get(op.step_id)
                if prev is not None and prev[0] != patch.expansion_id:
                    errors.append(
                        f"patch_op_collision:{op.step_id}:{prev[0]}:{patch.expansion_id}"
                    )
                    continue
                touched_steps[op.step_id] = (patch.expansion_id, "remove")
                loc = _find_step_location(chapters_by_id, op.step_id)
                if loc is None:
                    needs_rebase.add(patch.expansion_id)
                    errors.append(f"needs_rebase:{patch.expansion_id}:missing_step:{op.step_id}")
                    continue
                target_chapter, idx = loc
                target_chapter.steps.pop(idx)
                if not patch_had_summary:
                    changes.append(
                        ExpansionChangeSummaryItem(
                            step_id=op.step_id,
                            chapter_id=target_chapter.chapter_id,
                            kind="removed",
                            summary_ko=op.reason or op.step_id,
                        )
                    )

    merged_chapters = [chapters_by_id[ch.chapter_id] for ch in base_recipe.chapters]
    applied_ids = [patch.expansion_id for patch in sorted_patches]
    merged_recipe = base_recipe.model_copy(
        update={
            "supported_player_counts": sorted(supported_counts),
            "modes": list(modes_by_id.values()),
            "components": list(components_by_id.values()),
            "glossary": list(glossary_by_id.values()),
            "chapters": merged_chapters,
            "active_expansions": applied_ids,
            "expansion_changes": changes,
        }
    )
    merged_ontology = GameOntologyBundle(
        game_id=base_recipe.game_id,
        nodes=list(nodes_by_id.values()),
        edges=edges,
    )

    if verify:
        errors.extend(verify_recipe_and_ontology(merged_recipe, merged_ontology, pdf_path=pdf_path))

    return ExpansionMergeResult(
        recipe=merged_recipe,
        ontology=merged_ontology,
        applied_expansion_ids=applied_ids,
        change_summary=changes,
        needs_rebase_ids=sorted(needs_rebase),
        errors=errors,
    )


def evaluate_patch_status(
    base_recipe: GameRecipe,
    base_ontology: GameOntologyBundle,
    patch: ExpansionPatch,
) -> Literal["ready", "needs_rebase"]:
    """Determine whether an ExpansionPatch applies cleanly onto the current base recipe."""
    result = merge_expansions(base_recipe, base_ontology, [patch], verify=True)
    if result.needs_rebase_ids or result.errors:
        return "needs_rebase"
    return "ready"


def resolve_live_expansions(
    base_recipe: GameRecipe,
    base_ontology: GameOntologyBundle | None,
    patches: dict[str, ExpansionPatch],
) -> list[ExpansionSummary]:
    """Merge catalog base `expansions` metadata with live patch readiness status."""
    by_id: dict[str, ExpansionSummary] = {
        exp.expansion_id: exp for exp in base_recipe.expansions
    }
    for exp_id, patch in patches.items():
        if patch.status == "pending":
            by_id[exp_id] = patch.to_summary(status="pending")
            continue
        status: Literal["ready", "needs_rebase"] = (
            evaluate_patch_status(base_recipe, base_ontology, patch)
            if base_ontology is not None
            else "ready"
        )
        by_id[exp_id] = patch.to_summary(status=status)
    return list(by_id.values())


def run_expansion_patch_pipeline(
    *,
    base_recipe: GameRecipe,
    base_ontology: GameOntologyBundle,
    expansion_id: str,
    kind: ExpansionKind,
    title_ko: str,
    title_en: str | None,
    pdf_path: Path,
    stage_dir: Path,
    pdf_sha256: str | None = None,
    reference_filename: str | None = None,
    max_pages: int = 80,
    llm_runner: object | None = None,
    settings: object | None = None,
) -> dict[str, object]:
    """Generate a draft or LLM-assisted ExpansionPatch for an uploaded expansion/promo PDF."""
    safe_exp = validate_safe_id(expansion_id, field_name="expansion_id")
    stage_dir.mkdir(parents=True, exist_ok=True)
    load_prompt_template("ingest_expansion_patch")
    parsed = RulebookPdfParser().parse(pdf_path, max_pages=max_pages)

    active_runner = llm_runner
    if active_runner is None:
        from app.ingestion.llm_ingest import IngestionLlmRunner

        if settings is not None:
            candidate = IngestionLlmRunner(settings)  # type: ignore[arg-type]
            if candidate.enabled:
                active_runner = candidate
        elif os.environ.get("ANTHROPIC_API_KEY", "").strip():
            from app.core.config import get_settings

            candidate = IngestionLlmRunner(get_settings())
            if candidate.enabled:
                active_runner = candidate

    if active_runner is not None:
        patch: ExpansionPatch = active_runner.run_expansion_patch_stage(  # type: ignore[attr-defined]
            base_recipe=base_recipe,
            base_ontology=base_ontology,
            expansion_id=safe_exp,
            kind=kind,
            parsed=parsed,
            pdf_path=pdf_path,
        )
        patch = patch.model_copy(
            update={
                "official_pdf": OfficialPdfInfo(
                    publisher=base_recipe.official_pdf.publisher,
                    language=base_recipe.official_pdf.language,
                    reference_filename=reference_filename,
                    pdf_sha256=pdf_sha256,
                    total_pages=parsed.total_pages,
                )
            }
        )
    else:
        first_chunk = parsed.text_chunks[0].text.strip() if parsed.text_chunks else title_ko
        summary_ko = first_chunk[:220] or f"{title_ko} 확장 규칙 요약"
        prefix = f"{base_recipe.game_id[:3]}_{safe_exp[:8]}"
        chunk_node = GraphNode(
            node_id=f"{prefix}:chunk:p1",
            game_id=base_recipe.game_id,
            node_type=NodeType.RULE_CHUNK,
            title=f"{title_ko} 룰북 1쪽",
            title_en=f"{title_en or title_ko} p.1",
            description=summary_ko,
            page_number=1,
        )
        mech_node = GraphNode(
            node_id=f"{prefix}:mech:overview",
            game_id=base_recipe.game_id,
            node_type=NodeType.GAME_MECHANIC,
            title=f"{title_ko} 추가 규칙",
            title_en=f"{title_en or title_ko} Rules",
            description=summary_ko,
            page_number=1,
        )
        grounded_edge = GraphEdge(
            source_id=mech_node.node_id,
            target_id=chunk_node.node_id,
            edge_type=EdgeType.GROUNDED_IN,
        )
        patch = ExpansionPatch(
            expansion_id=safe_exp,
            base_game_id=base_recipe.game_id,
            kind=kind,
            title_ko=title_ko,
            title_en=title_en or title_ko,
            based_on_recipe_version=base_recipe.recipe_version,
            patch_version="0.1.0-draft",
            ops=[
                PatchInsertOp(
                    chapter_id=ChapterId.CORE_ACTIONS,
                    step=SlideStep(
                        step_id=f"{prefix}_intro",
                        title=f"{title_ko} 핵심 규칙",
                        title_en=title_en or title_ko,
                        subtitle_dense=summary_ko,
                        subtitle_concise=summary_ko[:120],
                        linked_node_ids=[mech_node.node_id],
                        rulebook_page=1,
                        origin=safe_exp,
                    ),
                )
            ],
            change_summary=[
                ExpansionChangeSummaryItem(
                    step_id=f"{prefix}_intro",
                    chapter_id=ChapterId.CORE_ACTIONS,
                    kind="added",
                    summary_ko=f"{title_ko} 확장 규칙 초안 추가",
                )
            ],
            ontology=ExpansionOntologyDelta(
                nodes_added=[mech_node, chunk_node],
                edges_added=[grounded_edge],
            ),
            official_pdf=OfficialPdfInfo(
                publisher=base_recipe.official_pdf.publisher,
                language=base_recipe.official_pdf.language,
                reference_filename=reference_filename,
                pdf_sha256=pdf_sha256,
                total_pages=parsed.total_pages,
            ),
        )

    patch_path = stage_dir / f"{safe_exp}.expansion_patch.json"
    atomic_write_json(patch_path, patch.model_dump_json(indent=2) + "\n")

    merge_res = merge_expansions(base_recipe, base_ontology, [patch], verify=True)
    paths = CheckpointPaths.for_game(stage_dir, safe_exp)
    report = {
        "mode": "expansion",
        "base_game_id": base_recipe.game_id,
        "expansion_id": safe_exp,
        "kind": kind,
        "verification_passed": merge_res.ok,
        "verification_errors": merge_res.errors,
        "needs_rebase_ids": merge_res.needs_rebase_ids,
    }
    atomic_write_json(paths.report_path, json.dumps(report, ensure_ascii=False, indent=2))
    return {
        "patch": patch,
        "patch_path": str(patch_path),
        "verification_passed": merge_res.ok,
        "verification_errors": merge_res.errors,
    }
