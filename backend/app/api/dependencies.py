import hmac
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.agent.broker import QaStreamBroker
from app.agent.queue import QueueInterface
from app.api.rate_limit import SlidingWindowRateLimiter
from app.core.config import Settings
from app.core.recipes import RecipeCatalog
from app.graph.base import GraphRepository


@dataclass
class AppContainer:
    """Application dependency container bound to FastAPI app.state."""

    settings: Settings
    recipes: RecipeCatalog
    graph_repo: GraphRepository
    queue: QueueInterface
    broker: QaStreamBroker
    limiter: SlidingWindowRateLimiter = field(default_factory=SlidingWindowRateLimiter)


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def verify_internal_token(
    request: Request,
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    container = get_container(request)
    if x_internal_token is None or not hmac.compare_digest(
        x_internal_token, container.settings.internal_api_token
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
