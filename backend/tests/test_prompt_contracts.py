from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

from app.ingestion.prompt_loader import load_prompt_template

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_PROMPTS_DIR = _BACKEND_DIR / "prompts"
_ALLOWED_SCHEMA_EXAMPLE_TOKENS = frozenset({"prefix", "type", "key", "component_id", "zone_id"})
_QA_RUNTIME_INPUTS = ("locale", "player_count", "similarity_threshold")


def _extract_single_brace_tokens(text: str) -> set[str]:
    stripped = text.replace("{{", "").replace("}}", "")
    return set(re.findall(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", stripped))


def _collect_caller_render_kwargs() -> dict[str, set[str]]:
    """Extract prompt -> rendered kwargs from `llm_ingest.py` and `llm_client.py` via AST."""
    caller_kwargs: dict[str, set[str]] = {}
    targets = [
        _BACKEND_DIR / "app" / "ingestion" / "llm_ingest.py",
        _BACKEND_DIR / "app" / "agent" / "llm_client.py",
    ]
    for src_path in targets:
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            loaded_vars: dict[str, str] = {}
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Assign)
                    and len(sub.targets) == 1
                    and isinstance(sub.targets[0], ast.Name)
                    and isinstance(sub.value, ast.Call)
                    and isinstance(sub.value.func, ast.Name)
                    and sub.value.func.id == "load_prompt_template"
                    and sub.value.args
                    and isinstance(sub.value.args[0], ast.Constant)
                    and isinstance(sub.value.args[0].value, str)
                ):
                    loaded_vars[sub.targets[0].id] = sub.value.args[0].value
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "render"
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id in loaded_vars
                ):
                    prompt_name = loaded_vars[sub.func.value.id]
                    keys = {kw.arg for kw in sub.keywords if kw.arg is not None}
                    caller_kwargs.setdefault(prompt_name, set()).update(keys)
    return caller_kwargs


def test_all_prompt_yamls_valid_and_render_without_leaked_placeholders() -> None:
    yaml_files = sorted(_PROMPTS_DIR.glob("*.yaml"))
    assert len(yaml_files) >= 11

    for path in yaml_files:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(raw, dict), f"{path.name} must parse to a dict"
        assert str(raw.get("version") or "").strip(), f"{path.name} missing version"
        assert raw.get("name") == path.stem, f"{path.name} name mismatch"
        assert str(raw.get("description") or "").strip(), f"{path.name} missing description"

        if path.stem == "qa_judge":
            checks = raw.get("checks")
            assert isinstance(checks, list) and len(checks) >= 1
            continue

        tpl = load_prompt_template(path.stem, prompts_dir=_PROMPTS_DIR)
        assert tpl.system_prompt.strip(), f"{path.name} empty system_prompt"

        render_vars = {name: f"__TEST_{name.upper()}__" for name in tpl.inputs}
        if path.stem == "qa_anchor_answer":
            render_vars.update({name: f"__TEST_{name.upper()}__" for name in _QA_RUNTIME_INPUTS})

        rendered = tpl.render(**render_vars)
        for key in render_vars:
            assert f"{{{key}}}" not in rendered, f"{path.name} failed to substitute {{{key}}}"

        remaining_tokens = _extract_single_brace_tokens(rendered) - _ALLOWED_SCHEMA_EXAMPLE_TOKENS
        assert not remaining_tokens, f"{path.name} unrendered tokens: {sorted(remaining_tokens)}"


def test_prompt_caller_contracts_supply_all_rendered_placeholders() -> None:
    caller_kwargs = _collect_caller_render_kwargs()
    expected_wired = (
        "ingest_glossary",
        "ingest_catalog",
        "ingest_component_layout",
        "ingest_ontology",
        "ingest_components",
        "ingest_recipe",
        "ingest_expansion_patch",
        "qa_anchor_answer",
    )
    for prompt_name in expected_wired:
        tpl = load_prompt_template(prompt_name, prompts_dir=_PROMPTS_DIR)
        used_tokens = _extract_single_brace_tokens(tpl.system_prompt)
        expected_vars = (
            used_tokens & set(_QA_RUNTIME_INPUTS)
            if prompt_name == "qa_anchor_answer"
            else used_tokens & set(tpl.inputs)
        )
        supplied = caller_kwargs.get(prompt_name, set())
        missing = sorted(expected_vars - supplied)
        assert not missing, f"{prompt_name} caller missing kwargs for placeholders: {missing}"
