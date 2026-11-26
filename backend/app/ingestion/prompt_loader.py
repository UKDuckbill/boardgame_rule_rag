from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


@dataclass(frozen=True)
class PromptTemplate:
    """Loaded versioned YAML prompt specification."""

    name: str
    version: str
    description: str
    system_prompt: str
    inputs: tuple[str, ...]
    raw: dict[str, Any]

    def render(self, **variables: object) -> str:
        """Substitute `{key}` placeholders safely without failing on JSON braces."""
        rendered = self.system_prompt
        for key, value in variables.items():
            placeholder = f"{{{key}}}"
            if placeholder in rendered:
                rendered = rendered.replace(placeholder, str(value))
        return rendered


def load_prompt_template(name: str, prompts_dir: Path | None = None) -> PromptTemplate:
    """Load a YAML prompt template from `backend/prompts/{name}.yaml`."""
    base_dir = prompts_dir or _DEFAULT_PROMPTS_DIR
    path = (base_dir / f"{name}.yaml").resolve()
    if not path.is_relative_to(base_dir.resolve()) or not path.is_file():
        raise FileNotFoundError(f"Prompt template not found: {name}")

    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"Invalid YAML prompt structure in {path.name}")

    raw_inputs = parsed.get("inputs") or []
    inputs = tuple(str(item) for item in raw_inputs) if isinstance(raw_inputs, list) else ()
    return PromptTemplate(
        name=str(parsed.get("name") or name),
        version=str(parsed.get("version") or "1.0"),
        description=str(parsed.get("description") or ""),
        system_prompt=str(parsed.get("system_prompt") or ""),
        inputs=inputs,
        raw=parsed,
    )
