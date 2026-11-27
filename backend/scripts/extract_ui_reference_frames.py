"""Extract 2-3s interval UI reference frames, contact sheets, and timelines from videos."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_DEFAULT_ROOT = Path(__file__).resolve().parents[2]
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_CHAPTER_SAFE_RE = re.compile(r"[^\w가-힣-]+")
_VTT_TS_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d{2}):(\d{2}):(\d{2})[.,](\d{3})"
)


@dataclass(frozen=True)
class ChapterInfo:
    """Chapter segment extracted from yt-dlp .info.json metadata."""

    index: int
    title: str
    start_time: float
    end_time: float


@dataclass(frozen=True)
class VttCue:
    """Single WebVTT narration line."""

    start_time: float
    end_time: float
    text: str


@dataclass(frozen=True)
class FrameRecord:
    """Metadata for a single extracted UI reference frame."""

    index: int
    timestamp: float
    path: Path
    chapter: ChapterInfo | None


def _derive_game_slug(video_path: Path) -> tuple[str, str]:
    """Derive ASCII directory slug and human title from video filename."""
    stem = video_path.stem
    paren_matches = re.findall(r"\(([^()]+)\)", stem)
    if paren_matches:
        eng_raw = paren_matches[-1].replace("：", " ").strip()
        words = [w for w in _SLUG_RE.sub("_", eng_raw.lower()).strip("_").split("_") if w]
        slug = "seti" if "seti" in words else "_".join(words[:4]) or "video"
        return slug, stem
    fallback = _SLUG_RE.sub("_", stem.lower()).strip("_")[:32] or "video"
    return fallback, stem


def _format_mmss(seconds: float) -> str:
    """Format seconds as MM:SS for display."""
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _format_file_ts(seconds: float) -> str:
    """Format seconds as 00m00s for sortable frame filenames."""
    total = max(0, int(seconds))
    return f"{total // 60:02d}m{total % 60:02d}s"


def _parse_vtt_seconds(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _load_chapters(info_path: Path, duration: float) -> list[ChapterInfo]:
    """Load chapter boundaries from companion .info.json if present."""
    if not info_path.is_file():
        return [ChapterInfo(index=1, title="전체 영상", start_time=0.0, end_time=duration)]
    try:
        raw = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [ChapterInfo(index=1, title="전체 영상", start_time=0.0, end_time=duration)]
    items = raw.get("chapters")
    if not isinstance(items, list) or not items:
        return [ChapterInfo(index=1, title="전체 영상", start_time=0.0, end_time=duration)]
    chapters: list[ChapterInfo] = []
    for idx, ch in enumerate(items, start=1):
        if not isinstance(ch, dict):
            continue
        title = str(ch.get("title") or f"Chapter {idx}").strip()
        start = float(ch.get("start_time") or 0.0)
        end = float(ch.get("end_time") or duration)
        chapters.append(ChapterInfo(index=idx, title=title, start_time=start, end_time=end))
    return chapters or [ChapterInfo(index=1, title="전체 영상", start_time=0.0, end_time=duration)]


def _load_vtt_cues(video_path: Path) -> list[VttCue]:
    """Load deduplicated narration cues from companion Korean .vtt files."""
    candidates = [
        video_path.with_suffix(".ko.vtt"),
        video_path.with_suffix(".ko-ko.vtt"),
        video_path.with_suffix(".ko-orig.vtt"),
    ]
    vtt_path = next((p for p in candidates if p.is_file()), None)
    if vtt_path is None:
        return []

    lines = vtt_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    cues: list[VttCue] = []
    i = 0
    seen_last = ""
    while i < len(lines):
        match = _VTT_TS_RE.search(lines[i])
        if not match:
            i += 1
            continue
        start = _parse_vtt_seconds(*match.groups()[:4])
        end = _parse_vtt_seconds(*match.groups()[4:])
        i += 1
        text_parts: list[str] = []
        while i < len(lines) and lines[i].strip():
            cleaned = re.sub(r"<[^>]+>", "", lines[i]).strip()
            if cleaned:
                text_parts.append(cleaned)
            i += 1
        merged = " ".join(text_parts).strip()
        if merged and merged != seen_last:
            cues.append(VttCue(start_time=start, end_time=end, text=merged))
            seen_last = merged
    return cues


def _find_chapter(ts: float, chapters: list[ChapterInfo]) -> ChapterInfo | None:
    """Find chapter containing timestamp ts."""
    for ch in chapters:
        if ch.start_time <= ts < ch.end_time:
            return ch
    return chapters[-1] if chapters else None


def _resolve_ffmpeg() -> str:
    """Resolve ffmpeg binary path cleanly."""
    found = shutil.which("ffmpeg") or (
        "/opt/homebrew/bin/ffmpeg" if Path("/opt/homebrew/bin/ffmpeg").is_file() else None
    )
    if not found:
        raise FileNotFoundError("ffmpeg executable not found in PATH or /opt/homebrew/bin/ffmpeg")
    return found


def _build_contact_sheets(
    frames: list[FrameRecord],
    sheets_dir: Path,
    game_label: str,
    *,
    cols: int = 4,
    rows: int = 5,
    thumb_w: int = 384,
    thumb_h: int = 216,
) -> list[Path]:
    """Create 4x5 labeled contact sheets for rapid UI visual browsing."""
    if sheets_dir.exists():
        shutil.rmtree(sheets_dir)
    sheets_dir.mkdir(parents=True, exist_ok=True)

    per_sheet = cols * rows
    pad = 12
    caption_h = 26
    header_h = 38
    sheet_w = pad + cols * (thumb_w + pad)
    sheet_h = header_h + pad + rows * (thumb_h + caption_h + pad)
    font = ImageFont.load_default()
    sheet_paths: list[Path] = []

    for sheet_idx, offset in enumerate(range(0, len(frames), per_sheet), start=1):
        chunk = frames[offset : offset + per_sheet]
        canvas = Image.new("RGB", (sheet_w, sheet_h), (15, 23, 42))
        draw = ImageDraw.Draw(canvas)
        first_ts = _format_mmss(chunk[0].timestamp)
        last_ts = _format_mmss(chunk[-1].timestamp)
        draw.text(
            (pad, 11),
            f"{game_label} | Sheet {sheet_idx:02d} ({first_ts} - {last_ts})",
            fill=(253, 230, 138),
            font=font,
        )

        for idx_in_sheet, rec in enumerate(chunk):
            c = idx_in_sheet % cols
            r = idx_in_sheet // cols
            x = pad + c * (thumb_w + pad)
            y = header_h + pad + r * (thumb_h + caption_h + pad)
            with Image.open(rec.path) as img:
                resized = img.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                canvas.paste(resized, (x, y))
            ch_label = rec.chapter.title[:24] if rec.chapter else ""
            cap = f"#{rec.index:04d} {_format_mmss(rec.timestamp)} | {ch_label}"
            draw.rectangle((x, y + thumb_h, x + thumb_w, y + thumb_h + caption_h), fill=(2, 6, 23))
            draw.text((x + 6, y + thumb_h + 7), cap, fill=(226, 232, 240), font=font)

        out_path = sheets_dir / f"sheet_{sheet_idx:02d}.jpg"
        canvas.save(out_path, format="JPEG", quality=88)
        sheet_paths.append(out_path)
    return sheet_paths


def _organize_by_chapter(frames: list[FrameRecord], by_chapter_dir: Path) -> None:
    """Create Finder-friendly chapter folders linking to exact frame files."""
    if by_chapter_dir.exists():
        shutil.rmtree(by_chapter_dir)
    by_chapter_dir.mkdir(parents=True, exist_ok=True)

    for rec in frames:
        if rec.chapter is None:
            folder_name = "00_all"
        else:
            clean_title = _CHAPTER_SAFE_RE.sub("_", rec.chapter.title).strip("_")[:48]
            folder_name = f"{rec.chapter.index:02d}_{clean_title}"
        target_dir = by_chapter_dir / folder_name
        target_dir.mkdir(parents=True, exist_ok=True)
        link_path = target_dir / rec.path.name
        try:
            os.link(rec.path, link_path)
        except OSError:
            shutil.copy2(rec.path, link_path)


def _write_timeline_md(
    out_dir: Path,
    *,
    slug: str,
    title: str,
    interval: float,
    frames: list[FrameRecord],
    chapters: list[ChapterInfo],
    cues: list[VttCue],
    sheet_paths: list[Path],
) -> Path:
    """Write human- and agent-readable timeline.md linking frames, chapters, and narration."""
    lines: list[str] = [
        f"# UI Reference Frames: `{slug}`",
        "",
        f"- **원본 영상**: `{title}`",
        f"- **추출 간격**: `{interval:.1f}초` (`1280x720` JPG)",
        f"- **총 프레임 수**: `{len(frames)}장` (`frames/`)",
        f"- **컨택트 시트**: `{len(sheet_paths)}장` (`sheets/sheet_01.jpg` ~ )",
        "- **챕터별 폴더**: `by_chapter/` (하드링크, 추가 디스크 점유 없음)",
        "",
        "## 챕터별 구간 및 자막·프레임 매핑",
        "",
    ]

    for ch in chapters:
        ch_frames = [f for f in frames if f.chapter and f.chapter.index == ch.index]
        start_str = _format_mmss(ch.start_time)
        end_str = _format_mmss(ch.end_time)
        lines.append(f"### {ch.index:02d}. {ch.title} (`{start_str}` ~ `{end_str}`)")
        if ch_frames:
            lines.append(
                f"- **프레임 범위**: `{ch_frames[0].path.name}` ~ `{ch_frames[-1].path.name}` "
                f"({len(ch_frames)}장)"
            )
            stride = max(1, len(ch_frames) // 4)
            sample_refs = ", ".join(
                f"[`{f.path.name}`](frames/{f.path.name})" for f in ch_frames[::stride][:4]
            )
            lines.append(f"- **대표 프레임**: {sample_refs}")
        ch_cues = [c.text for c in cues if ch.start_time - 0.5 <= c.start_time < ch.end_time]
        if ch_cues:
            joined = " ".join(ch_cues[:8])
            lines.append(f"- **자막 요약**: {joined}")
        lines.append("")

    timeline_path = out_dir / "timeline.md"
    timeline_path.write_text("\n".join(lines), encoding="utf-8")
    return timeline_path


def extract_video_reference(
    video_path: Path,
    output_root: Path,
    *,
    interval: float = 2.5,
    width: int = 1280,
) -> dict[str, object]:
    """Extract frames, contact sheets, chapter folders, and timeline for one MP4."""
    ffmpeg_bin = _resolve_ffmpeg()
    slug, title = _derive_game_slug(video_path)
    out_dir = output_root / slug
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)

    raw_pattern = str(frames_dir / "raw_%04d.jpg")
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{interval},scale={width}:-2",
            "-q:v",
            "2",
            raw_pattern,
        ],
        check=True,
    )

    info_path = video_path.with_suffix(".info.json")
    raw_files = sorted(frames_dir.glob("raw_*.jpg"))
    est_duration = len(raw_files) * interval
    chapters = _load_chapters(info_path, est_duration)
    cues = _load_vtt_cues(video_path)

    records: list[FrameRecord] = []
    for idx, raw_file in enumerate(raw_files, start=1):
        ts = (idx - 1) * interval
        final_name = f"{idx:04d}_{_format_file_ts(ts)}.jpg"
        final_path = frames_dir / final_name
        raw_file.rename(final_path)
        records.append(
            FrameRecord(
                index=idx,
                timestamp=ts,
                path=final_path,
                chapter=_find_chapter(ts, chapters),
            )
        )

    sheet_paths = _build_contact_sheets(records, out_dir / "sheets", slug)
    _organize_by_chapter(records, out_dir / "by_chapter")
    timeline_path = _write_timeline_md(
        out_dir,
        slug=slug,
        title=title,
        interval=interval,
        frames=records,
        chapters=chapters,
        cues=cues,
        sheet_paths=sheet_paths,
    )
    return {
        "slug": slug,
        "title": title,
        "frames": len(records),
        "sheets": len(sheet_paths),
        "chapters": len(chapters),
        "timeline": str(timeline_path),
    }


def main() -> None:
    """CLI entrypoint for extracting UI reference frames from downloaded videos."""
    parser = argparse.ArgumentParser(description="Split reference videos into 2-3s UI frames.")
    parser.add_argument(
        "--input-dir", type=Path, default=_DEFAULT_ROOT / "data" / "ui_reference" / "_source"
    )
    parser.add_argument("--output-dir", type=Path, default=_DEFAULT_ROOT / "data" / "ui_reference")
    parser.add_argument("--interval", type=float, default=2.5)
    parser.add_argument("--width", type=int, default=1280)
    args = parser.parse_args()

    videos = sorted(args.input_dir.glob("*.mp4"))
    if not videos:
        print(f"No .mp4 files found in {args.input_dir}")
        return

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summaries: list[dict[str, object]] = []
    for video in videos:
        print(f"Extracting {video.name} (every {args.interval}s)...")
        info = extract_video_reference(
            video, args.output_dir, interval=args.interval, width=args.width
        )
        summaries.append(info)
        print(
            f"  -> {info['slug']}: {info['frames']} frames, "
            f"{info['sheets']} sheets, {info['chapters']} chapters"
        )

    readme_lines = [
        "# UI Reference Video Frames Index",
        "",
        f"모든 참고 영상을 **{args.interval:.1f}초 단위** 프레임(`1280x720`)으로 분리하고, "
        "컨택트 시트(`sheets/`) · 챕터별 폴더(`by_chapter/`) · "
        "타임라인(`timeline.md`)으로 정리했습니다.",
        "",
        "| 게임 슬러그 | 프레임 수 | 컨택트 시트 | 챕터 수 | 바로가기 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for s in summaries:
        slug = str(s["slug"])
        readme_lines.append(
            f"| `{slug}` | {s['frames']} | {s['sheets']} | {s['chapters']} | "
            f"[timeline.md]({slug}/timeline.md) |"
        )
    readme_lines.append("")
    (args.output_dir / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")
    (args.output_dir / "_index.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
