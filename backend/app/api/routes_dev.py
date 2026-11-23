from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from fastapi import Path as ApiPath
from fastapi.responses import FileResponse

from app.agent.queue import validate_safe_id
from app.api.dependencies import ContainerDep

router = APIRouter(prefix="/api/v1/dev/rulebooks", tags=["dev-only"])
SafeGameId = Annotated[str, ApiPath(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


def _resolve_local_rulebook(data_dir: Path, game_id: str) -> Path | None:
    try:
        safe_id = validate_safe_id(game_id, field_name="game_id")
    except ValueError:
        return None
    raw_dir = (data_dir / "raw_rulebooks").resolve()
    if not raw_dir.exists():
        return None
    for candidate in (
        raw_dir / f"{safe_id}_ko.pdf",
        raw_dir / f"{safe_id}_en.pdf",
        raw_dir / f"{safe_id}.pdf",
    ):
        resolved = candidate.resolve()
        if resolved.is_relative_to(raw_dir) and resolved.is_file():
            return resolved
    return None


@router.get("/{game_id}")
async def get_local_rulebook_pdf(game_id: SafeGameId, container: ContainerDep) -> FileResponse:
    """Dev-only helper serving local PDF from data/raw_rulebooks/ for BYOD/HITL testing."""
    pdf_path = _resolve_local_rulebook(container.settings.data_dir, game_id)
    if pdf_path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No local rulebook PDF found for game_id='{game_id}'",
        )
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=pdf_path.name,
    )
