"""Deterministic project-wide audit checks adapted from pstack code-review/sweep rules."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_PARTS = {"node_modules", ".next", ".venv", "__pycache__", ".git", "playwright-report"}
FORBIDDEN_TRACKED_PREFIXES = ("data/raw_rulebooks/", "data/queue/")

PY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "STOPGAP-MARKER",
        re.compile(
            r"\b(?:time|asyncio)\.sleep\(|@pytest\.mark\.(?:skip|xfail)\b|\bpytest\.skip\("
            r"|#\s*(?:type:\s*ignore|noqa)\b|\bexcept\b[^:]*:\s*(?:pass|\.\.\.)\s*$"
        ),
    ),
    ("UNSAFE-SUBPROCESS-SHELL", re.compile(r"\bsubprocess\.\w+\([^)]*shell\s*=\s*True")),
    ("UNBOUNDED-FANOUT", re.compile(r"\basyncio\.(?:gather|create_task)\(|\bTaskGroup\(")),
]

TS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ANY-ESCAPE", re.compile(r":\s*any\b|<any>|\bas\s+any\b|\bany\[\]")),
    ("TS-SUPPRESS", re.compile(r"@ts-ignore\b|@ts-nocheck\b")),
    ("DANGER-HTML", re.compile(r"dangerouslySetInnerHTML")),
    ("NON-NULL-ASSERT", re.compile(r"[\w\)\]]![.\)\];,]")),
]


def _iter_files(base: Path, exts: set[str]) -> list[Path]:
    files: list[Path] = []
    if not base.exists():
        return files
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.suffix not in exts:
            continue
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        files.append(path)
    return files


def scan_patterns() -> tuple[list[str], list[str]]:
    findings: list[str] = []
    report_only: list[str] = []

    for py_file in _iter_files(ROOT / "backend" / "app", {".py"}):
        lines = py_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > 1000:
            report_only.append(f"OVERSIZED-FILE\t{py_file.relative_to(ROOT)} ({len(lines)} lines)")
        for idx, line in enumerate(lines, 1):
            for cat, rx in PY_PATTERNS:
                if rx.search(line):
                    bucket = (
                        report_only if cat in {"STOPGAP-MARKER", "UNBOUNDED-FANOUT"} else findings
                    )
                    bucket.append(f"{cat}\t{py_file.relative_to(ROOT)}:{idx}\t{line.strip()[:120]}")

    for ts_dir in (ROOT / "frontend" / "src", ROOT / "frontend" / "tests"):
        for ts_file in _iter_files(ts_dir, {".ts", ".tsx"}):
            lines = ts_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if len(lines) > 1000:
                report_only.append(
                    f"OVERSIZED-FILE\t{ts_file.relative_to(ROOT)} ({len(lines)} lines)"
                )
            for idx, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith(("//", "*", "/*")):
                    continue
                for cat, rx in TS_PATTERNS:
                    if rx.search(line):
                        findings.append(
                            f"{cat}\t{ts_file.relative_to(ROOT)}:{idx}\t{stripped[:120]}"
                        )

    return findings, report_only


def check_git_hygiene() -> list[str]:
    if not (ROOT / ".git").exists():
        return []
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    leaks = []
    for tracked in proc.stdout.splitlines():
        is_secret_env = tracked == ".env" or (
            tracked.startswith(".env.") and tracked != ".env.example"
        )
        if is_secret_env or tracked.startswith(FORBIDDEN_TRACKED_PREFIXES):
            leaks.append(tracked)
    return leaks


def run_ruff_security() -> int:
    proc = subprocess.run(
        [
            "uv",
            "run",
            "ruff",
            "check",
            "--select",
            "ASYNC,S,B,SIM",
            "--ignore",
            "S105",
            "backend/app",
        ],
        cwd=ROOT,
        check=False,
    )
    return proc.returncode


def main() -> int:
    findings, report_only = scan_patterns()
    leaks = check_git_hygiene()
    ruff_rc = run_ruff_security()

    print(f"== AUDIT FINDINGS ({len(findings)}) ==")
    for row in findings:
        print(f"  {row}")
    print(f"== REPORT-ONLY ({len(report_only)}) ==")
    for row in report_only:
        print(f"  {row}")
    if leaks:
        print(f"== FORBIDDEN GIT-TRACKED FILES ({len(leaks)}) ==")
        for item in leaks:
            print(f"  {item}")

    if findings or leaks or ruff_rc != 0:
        return 1
    print("Audit checks passed cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
