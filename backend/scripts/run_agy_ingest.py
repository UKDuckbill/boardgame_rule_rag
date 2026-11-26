from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pymupdf

from app.agent.queue import atomic_write_json, validate_safe_id
from app.core.config import get_settings


def _write_progress(
    progress_path: Path,
    *,
    stage: str,
    message_ko: str,
    message_en: str,
    started_at: float,
    total_pages: int,
    current_turn: int | None,
    last_events: list[str],
    pid: int | None = None,
) -> None:
    payload: dict[str, object] = {
        "stage": stage,
        "message_ko": message_ko,
        "message_en": message_en,
        "started_at": started_at,
        "updated_at": time.time(),
        "total_pages": total_pages,
        "current_turn": current_turn,
        "last_events": last_events[-6:],
        "pid": pid,
    }
    atomic_write_json(progress_path, json.dumps(payload, ensure_ascii=False, indent=2))


def record_ingest_metric(
    metrics_path: Path,
    *,
    game_id: str,
    duration_seconds: float,
    total_pages: int,
    num_turns: int | None = None,
    mode: str = "agy_cli",
) -> None:
    """Append real calibration run duration into `data/queue/uploads/_metrics.json`."""
    existing: list[dict[str, object]] = []
    if metrics_path.is_file():
        try:
            loaded = json.loads(metrics_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = [item for item in loaded if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            existing = []
    existing.append(
        {
            "game_id": game_id,
            "duration_seconds": round(duration_seconds, 2),
            "total_pages": total_pages,
            "num_turns": num_turns,
            "mode": mode,
            "completed_at": time.time(),
        }
    )
    atomic_write_json(metrics_path, json.dumps(existing[-50:], ensure_ascii=False, indent=2))


def prepare_subagent_workdir(game_id: str, upload_dir: Path, pdf_path: Path) -> tuple[Path, int]:
    """Extract PDF page PNGs and full text into `_subagent_work/` for visual inspection."""
    workdir = upload_dir / "_subagent_work"
    pages_dir = workdir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    text_path = workdir / "full_text.txt"

    doc = pymupdf.open(pdf_path)
    try:
        total_pages = len(doc)
        if not text_path.is_file() or len(list(pages_dir.glob("p*.png"))) == 0:
            chunks: list[str] = []
            for idx, page in enumerate(doc):
                chunks.append(f"=== PAGE {idx + 1} ===\n" + page.get_text("text"))
                if idx < 60:
                    png_file = pages_dir / f"p{idx + 1}.png"
                    if not png_file.is_file():
                        page.get_pixmap(dpi=100).save(png_file)
            text_path.write_text("\n".join(chunks), encoding="utf-8")
        return workdir, total_pages
    finally:
        doc.close()


def _pick_key_pages_hint(catalog_path: Path, total_pages: int) -> str:
    pages: set[int] = {1, 2, 3, 4, 5, 6}
    if catalog_path.is_file():
        try:
            cat = json.loads(catalog_path.read_text(encoding="utf-8"))
            for item in cat.get("components", []):
                box = item.get("source_bbox") or {}
                idx = box.get("page_index")
                if isinstance(idx, int):
                    pages.add(idx + 1)
        except (OSError, json.JSONDecodeError):
            pass
    filtered = sorted(p for p in pages if 1 <= p <= total_pages)[:8]
    return ", ".join(f"p{p}.png" for p in filtered)


def build_ingest_prompt(game_id: str, upload_dir: Path, workdir: Path, total_pages: int) -> str:
    """Construct focused subagent calibration prompt grounded in repo YAML contracts."""
    pdf_path = upload_dir / f"{game_id}.pdf"
    catalog_path = upload_dir / f"{game_id}.stage2_catalog.json"
    ontology_path = upload_dir / f"{game_id}.stage3_ontology.json"
    recipe_raw_path = upload_dir / f"{game_id}.stage4_recipe_raw.json"
    pages_dir = workdir / "pages"
    text_path = workdir / "full_text.txt"
    key_pngs = _pick_key_pages_hint(catalog_path, total_pages)

    return (
        f"Calibrate uploaded boardgame `{game_id}` ({total_pages}p) cleanly & quickly.\n"
        f"1. Read full PDF text once: {text_path}\n"
        f"2. Visually inspect key component/setup pages in {pages_dir} ({key_pngs}) "
        "before choosing `source_bbox` (0-based page_index, IoU <= 0.35 on page, `blend_mode`).\n"
        "3. Check `backend/prompts/ingest_glossary.yaml`, `ingest_ontology.yaml`, "
        "`ingest_recipe.yaml`, and `data/recipes/age_of_innovation.json` L1-140 for schema.\n"
        "4. Write complete bilingual JSON files via `write_file` (Overwrite=true):\n"
        f"   - Ontology (`GameOntologyBundle` with RuleChunk + grounded nodes + SIMILAR_TO): "
        f"{ontology_path}\n"
        f'   - 6-chapter TAMSK + `player_aid` recipe (`GameRecipe`, `recipe_version: "2.0.0"`): '
        f"{recipe_raw_path}\n"
        "5. Run verification & DB sync until `verification_passed` is true (0 errors):\n"
        "   `APP_ENV=local GRAPH_BACKEND=postgres PYTHONPATH=backend uv run python "
        f"backend/scripts/subagent_ingest_helper.py submit --game {game_id} "
        f"--recipe {recipe_raw_path} --ontology {ontology_path} --som`\n"
        f"(Source PDF: {pdf_path})\n"
    )


def _format_stream_event(
    raw: dict[str, object],
    current_turn: int | None,
) -> tuple[str | None, int | None]:
    evt_type = raw.get("event")
    if evt_type == "step_update":
        upd = raw.get("step_update") or {}
        if not isinstance(upd, dict):
            return None, current_turn
        idx = upd.get("step_index")
        turn_val = idx if isinstance(idx, int) else current_turn
        stype = str(upd.get("step_type") or "step")
        state = str(upd.get("state") or "")
        delta = str(upd.get("text_delta") or "").strip().replace("\n", " ")
        if state == "DONE" and stype == "agent_response" and delta:
            return f"T{turn_val}: {delta[:80]}", turn_val
        if stype not in {"agent_response", "user_input"} and state in {"ACTIVE", "DONE"}:
            return f"T{turn_val}: {stype} [{state}]", turn_val
        return None, turn_val
    if evt_type == "result":
        res = raw.get("result") or {}
        if isinstance(res, dict):
            status = res.get("status", "DONE")
            turns = res.get("num_turns")
            return f"Result: {status} ({turns} turns)", (
                turns if isinstance(turns, int) else current_turn
            )
    return None, current_turn


def run_agy_calibration(game_id: str, *, timeout_seconds: int = 900) -> int:
    """Invoke local Antigravity CLI (`agy`) with streaming telemetry & heartbeat."""
    settings = get_settings()
    safe_id = validate_safe_id(game_id, field_name="game_id")
    uploads_root = (settings.queue_dir / "uploads").resolve()
    upload_dir = (uploads_root / safe_id).resolve()
    pdf_path = upload_dir / f"{safe_id}.pdf"
    job_path = upload_dir / f"{safe_id}.job.json"
    progress_path = upload_dir / f"{safe_id}.progress.json"
    metrics_path = uploads_root / "_metrics.json"

    started_at = time.time()
    last_events: list[str] = ["[init] Preparing PDF text & page images..."]

    if not pdf_path.is_file():
        print(f"[run_agy_ingest] Missing PDF for game_id={safe_id}: {pdf_path}", file=sys.stderr)
        return 2

    _write_progress(
        progress_path,
        stage="extracting_pages",
        message_ko="PDF 텍스트 및 페이지 이미지 추출 중...",
        message_en="Extracting PDF text & page images...",
        started_at=started_at,
        total_pages=0,
        current_turn=0,
        last_events=last_events,
    )
    workdir, total_pages = prepare_subagent_workdir(safe_id, upload_dir, pdf_path)
    last_events.append(f"[extract] Extracted {total_pages}p text & PNGs")
    prompt = build_ingest_prompt(safe_id, upload_dir, workdir, total_pages)

    agy_bin = (
        shutil.which("agy")
        or os.environ.get("AGY_BIN")
        or str(Path.home() / ".local" / "bin" / "agy")
    )
    if not Path(agy_bin).is_file() and shutil.which(agy_bin) is None:
        _write_progress(
            progress_path,
            stage="failed",
            message_ko="로컬 agy CLI를 찾을 수 없습니다.",
            message_en="Antigravity CLI (agy) not found on PATH.",
            started_at=started_at,
            total_pages=total_pages,
            current_turn=0,
            last_events=[*last_events, "[error] agy CLI not found"],
        )
        return 3

    lock = threading.Lock()
    state_box: dict[str, object] = {
        "stage": "running_subagent",
        "message_ko": "서브에이전트(AGY)가 룰북·컴포넌트 분석 중...",
        "message_en": "Subagent (AGY) reading rulebook & components...",
        "current_turn": 0,
        "done": False,
    }
    log_path = workdir / "agy_stream.log"

    proc = subprocess.Popen(  # noqa: S603
        [
            agy_bin,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--mode",
            "auto",
            "--dangerously-skip-permissions",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    last_events.append(f"[spawn] Launched AGY subagent (pid={proc.pid})")
    _write_progress(
        progress_path,
        stage="running_subagent",
        message_ko=str(state_box["message_ko"]),
        message_en=str(state_box["message_en"]),
        started_at=started_at,
        total_pages=total_pages,
        current_turn=0,
        last_events=last_events,
        pid=proc.pid,
    )

    def _heartbeat_loop() -> None:
        while not state_box["done"]:
            time.sleep(4.0)
            if state_box["done"] or proc.poll() is not None:
                break
            with lock:
                _write_progress(
                    progress_path,
                    stage=str(state_box["stage"]),
                    message_ko=str(state_box["message_ko"]),
                    message_en=str(state_box["message_en"]),
                    started_at=started_at,
                    total_pages=total_pages,
                    current_turn=(
                        int(state_box["current_turn"])
                        if isinstance(state_box["current_turn"], int)
                        else 0
                    ),
                    last_events=last_events,
                    pid=proc.pid,
                )

    hb = threading.Thread(target=_heartbeat_loop, daemon=True)
    hb.start()

    try:
        with log_path.open("w", encoding="utf-8") as log_f:
            if proc.stdout is not None:
                for raw_line in proc.stdout:
                    log_f.write(raw_line)
                    log_f.flush()
                    if time.time() - started_at > timeout_seconds:
                        proc.kill()
                        raise TimeoutError(f"AGY timed out after {timeout_seconds}s")
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        evt = json.loads(stripped)
                        line, next_turn = _format_stream_event(
                            evt,
                            state_box["current_turn"]
                            if isinstance(state_box["current_turn"], int)
                            else None,
                        )
                    except json.JSONDecodeError:
                        line = stripped[:90]
                        next_turn = None
                    with lock:
                        if next_turn is not None:
                            state_box["current_turn"] = next_turn
                        if line:
                            last_events.append(line)
                            state_box["message_ko"] = f"서브에이전트 실시간 처리 중 ({line[:48]})"
                            state_box["message_en"] = f"Subagent active ({line[:48]})"
                        _write_progress(
                            progress_path,
                            stage=str(state_box["stage"]),
                            message_ko=str(state_box["message_ko"]),
                            message_en=str(state_box["message_en"]),
                            started_at=started_at,
                            total_pages=total_pages,
                            current_turn=(
                                int(state_box["current_turn"])
                                if isinstance(state_box["current_turn"], int)
                                else 0
                            ),
                            last_events=last_events,
                            pid=proc.pid,
                        )
        returncode = proc.wait(timeout=15)
    except Exception as exc:
        proc.kill()
        with lock:
            last_events.append(f"[error] {type(exc).__name__}: {exc}")
            _write_progress(
                progress_path,
                stage="failed",
                message_ko=f"서브에이전트 오류: {exc}",
                message_en=f"Subagent error: {exc}",
                started_at=started_at,
                total_pages=total_pages,
                current_turn=0,
                last_events=last_events,
            )
        return 1
    finally:
        state_box["done"] = True

    elapsed = time.time() - started_at
    if returncode == 0 and job_path.is_file():
        job_data = json.loads(job_path.read_text(encoding="utf-8"))
        if job_data.get("status") == "calibrated" and job_data.get("verification_passed"):
            turns_val = (
                int(state_box["current_turn"])
                if isinstance(state_box["current_turn"], int)
                else None
            )
            record_ingest_metric(
                metrics_path,
                game_id=safe_id,
                duration_seconds=elapsed,
                total_pages=total_pages,
                num_turns=turns_val,
                mode="agy_cli",
            )
            _write_progress(
                progress_path,
                stage="calibrated",
                message_ko=f"검수 및 생성 완료 ({elapsed:.1f}초)",
                message_en=f"Calibration complete ({elapsed:.1f}s)",
                started_at=started_at,
                total_pages=total_pages,
                current_turn=turns_val,
                last_events=[*last_events, f"[done] Verified in {elapsed:.1f}s"],
            )
            return 0
    return returncode or 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run local AGY subagent for uploaded PDF calibration."
    )
    parser.add_argument("game_id", help="Safe game_id folder under data/queue/uploads/")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    raise SystemExit(run_agy_calibration(args.game_id, timeout_seconds=args.timeout))


if __name__ == "__main__":
    main()
