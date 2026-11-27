"""canvas.json → docs/design/canvas/README.md (보드 목록 · 메모 원문). 사용: python3 docs/design/tools/build_index.py <version_id>"""
import json, sys
from pathlib import Path

d = Path(__file__).resolve().parents[1] / "canvas"
c = json.loads((d / "canvas.json").read_text(encoding="utf-8"))
ver = sys.argv[1] if len(sys.argv) > 1 else "?"
pages = {p["id"]: p["name"] for p in c.get("pages", [])}
L = [
    "# 디자인 캔버스 내보내기",
    "",
    f"- 원본: https://claude.ai/artifact/ChQ4xpU5hZUYNtKkqjbS1j (버전 `{ver}`)",
    "- 이 폴더는 **자동 생성**입니다. 직접 고치지 말고 캔버스를 고친 뒤 다시 내보냅니다(아래 절차).",
    "- 보드 원본: `*.dc.html`(브라우저로 바로 열림, `_runtime/` 사용) · 이미지: `shots/{페이지}/{보드}.png`",
    "- 기준 문서: A2UI는 `docs/specs/a2ui_spec.md`, 정책은 `docs/specs/entry_flow_search_first.md`. 캔버스와 다르면 스펙이 우선입니다.",
    "",
]
for pid, pname in pages.items():
    boards = sorted(((k, b) for k, b in c["boards"].items() if b.get("page", "user") == pid), key=lambda kb: (kb[1]["y"], kb[1]["x"]))
    L += [f"## {pname} (`{pid}`)", "", "| 보드 | 파일 | 크기 | 이미지 |", "|---|---|---|---|"]
    for k, b in boards:
        stem = k.replace(".dc.html", "")
        L.append(f"| {b.get('title', stem)} | `{k}` | {b['w']}×{b['h']} | [보기](shots/{pid}/{stem}.png) |")
    notes = [(nid, n) for nid, n in c.get("notes", {}).items() if n.get("page", "user") == pid and n.get("kind") != "title1"]
    if notes:
        L += ["", "**메모 원문**", ""]
        for nid, n in sorted(notes, key=lambda x: (x[1]["y"], x[1]["x"])):
            lines = n["text"].split("\n")
            L.append(f"- **{lines[0]}** (`{nid}`)")
            L += [f"  {ln}" for ln in lines[1:]]
    L.append("")
L += [
    "## 다시 내보내는 법",
    "",
    "1. Claude에게 \"캔버스 내보내기\"를 요청합니다. Claude가 캔버스의 `project/` 파일을 모두 읽어 이 폴더에 덮어씁니다(`<script src=\"./support.js\">` 한 줄은 zip 내보내기와 같게 `_runtime/` 세 줄로 바꿉니다).",
    "2. `node docs/design/tools/render_canvas.mjs` — 모든 보드를 `shots/`로 다시 찍습니다(접두어를 주면 그 보드만).",
    "3. `python3 docs/design/tools/build_index.py <버전 id>` — 이 README를 다시 만듭니다.",
    "4. `docs/specs/canvas_notes.md`의 변경 이력에 한 줄 남깁니다.",
    "",
    "- 루트의 `보드게임 룰 가이드 UI 개편안-project.zip`(최초 내보내기)은 옮기지 않습니다. `_runtime/`은 그 zip에서 가져왔습니다.",
    "",
]
(d / "README.md").write_text("\n".join(L), encoding="utf-8")
print("ok", sum(1 for _ in c["boards"]), "boards")
