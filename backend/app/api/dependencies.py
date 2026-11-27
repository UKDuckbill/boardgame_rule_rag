import hmac
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.agent.broker import QaStreamBroker
from app.agent.cache import TwoStageSemanticCache
from app.agent.queue import QueueInterface
from app.api.rate_limit import SlidingWindowRateLimiter
from app.core.accounts import AccountStore, InMemoryAccountStore, verify_session_token
from app.core.config import Settings
from app.core.recipes import RecipeCatalog
from app.graph.base import GraphRepository
from app.schemas.auth import UserProfile


@dataclass
class AppContainer:
    """Application dependency container bound to FastAPI app.state."""

    settings: Settings
    recipes: RecipeCatalog
    graph_repo: GraphRepository
    queue: QueueInterface
    broker: QaStreamBroker
    limiter: SlidingWindowRateLimiter = field(default_factory=SlidingWindowRateLimiter)
    accounts: AccountStore = field(default_factory=InMemoryAccountStore)
    semantic_cache: TwoStageSemanticCache | None = None


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_optional_user(request: Request) -> UserProfile | None:
    """Resolve authenticated user from signed cookie if present and valid."""
    container = get_container(request)
    token = request.cookies.get(container.settings.auth_session_cookie_name)
    user_id = verify_session_token(
        token,
        secret=container.settings.auth_session_secret,
    )
    if not user_id:
        return None
    return container.accounts.get_user(user_id)


def require_authenticated_user(request: Request) -> UserProfile:
    """Reject guest/unauthenticated callers with explicit login_required detail."""
    user = get_optional_user(request)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "login_required",
                "message": "구글 로그인 후 이용할 수 있습니다.",
                "message_en": "Google sign-in is required for this action.",
            },
        )
    return user


OptionalUserDep = Annotated[UserProfile | None, Depends(get_optional_user)]
AuthenticatedUserDep = Annotated[UserProfile, Depends(require_authenticated_user)]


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
