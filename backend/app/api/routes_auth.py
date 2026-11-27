from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.dependencies import (
    AuthenticatedUserDep,
    ContainerDep,
    OptionalUserDep,
)
from app.core.accounts import build_tiers_response, create_session_token
from app.schemas.auth import (
    DevLoginRequest,
    GoogleTokenRequest,
    MeResponse,
    PlayedGamesSyncRequest,
    SearchMissAck,
    SearchMissRequest,
    TiersPolicyResponse,
    UserProfile,
)
from app.schemas.qa import PlayedGameEntry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["auth"])


def _set_session_cookie(
    response: Response,
    user: UserProfile,
    request_secure: bool,
    container: ContainerDep,
) -> None:
    token = create_session_token(
        user.user_id,
        secret=container.settings.auth_session_secret,
        ttl_seconds=container.settings.auth_session_ttl_seconds,
    )
    samesite_mode = container.settings.auth_session_cookie_samesite
    cookie_domain = (container.settings.auth_session_cookie_domain or "").strip() or None
    secure_flag = True if samesite_mode == "none" else request_secure
    response.set_cookie(
        key=container.settings.auth_session_cookie_name,
        value=token,
        max_age=container.settings.auth_session_ttl_seconds,
        httponly=True,
        samesite=samesite_mode,
        secure=secure_flag,
        domain=cookie_domain,
        path="/",
    )


def _verify_cross_site_origin(request: Request, container: ContainerDep) -> None:
    """Enforce Origin allowlist on state-changing requests when SameSite=None is enabled."""
    if container.settings.auth_session_cookie_samesite != "none":
        return
    origin = (request.headers.get("origin") or "").rstrip("/")
    allowed = {o.rstrip("/") for o in container.settings.cors_origins if o.strip()}
    if not origin or origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-site request origin is not in CORS_ORIGINS",
        )


async def _verify_google_id_token(
    *,
    id_token: str,
    expected_client_id: str | None,
) -> dict[str, object]:
    """Verify Google ID token via Google's tokeninfo endpoint."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": id_token},
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token",
        )
    data = resp.json()
    if expected_client_id and data.get("aud") != expected_client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google ID token audience mismatch",
        )
    if data.get("email") and data.get("email_verified") in {False, "false", "False"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google ID token email is not verified",
        )
    if not data.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google ID token missing subject claim",
        )
    return dict(data)


async def _exchange_google_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict[str, object]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Failed to exchange Google OAuth code",
        )
    token_data = resp.json()
    raw_id_token = str(token_data.get("id_token") or "")
    if not raw_id_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token response missing id_token",
        )
    return await _verify_google_id_token(id_token=raw_id_token, expected_client_id=client_id)


@router.get("/tiers", response_model=TiersPolicyResponse)
async def get_tier_policies(container: ContainerDep) -> TiersPolicyResponse:
    """Return server-authoritative tier quota policies configured via env/Settings."""
    return build_tiers_response(container.settings)


@router.get("/me", response_model=MeResponse)
async def get_me(
    container: ContainerDep,
    user: OptionalUserDep,
) -> MeResponse:
    """Return server-authoritative user tier, KST daily quotas, and ad flags."""
    return await asyncio.to_thread(
        container.accounts.build_me_response,
        user.user_id if user else None,
        ads_enabled_flag=container.settings.ads_enabled,
        admin_emails=container.settings.admin_emails,
    )


_OAUTH_STATE_COOKIE = "bg_oauth_state"


@router.post("/auth/dev-login", response_model=MeResponse)
async def dev_login(
    request: Request,
    response: Response,
    body: DevLoginRequest,
    container: ContainerDep,
) -> MeResponse:
    """Local/test-only session impersonation for tier & quota testing (404 outside local/test)."""
    if container.settings.app_env not in {"local", "test"}:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not available outside local/test",
        )
    uid_seed = hashlib.sha256(f"{body.email.lower()}:{body.tier}".encode()).hexdigest()[:16]
    user_id = f"usr_{uid_seed}"
    user = await asyncio.to_thread(
        container.accounts.upsert_user,
        user_id=user_id,
        display_name=body.display_name,
        email=body.email,
        tier=body.tier,
        ads_removed_forever=body.ads_removed_forever,
    )
    _set_session_cookie(response, user, request.url.scheme == "https", container)
    return await asyncio.to_thread(
        container.accounts.build_me_response,
        user.user_id,
        ads_enabled_flag=container.settings.ads_enabled,
        admin_emails=container.settings.admin_emails,
    )


@router.get("/auth/google/start")
async def google_oauth_start(
    request: Request,
    container: ContainerDep,
) -> RedirectResponse:
    """Redirect browser to Google OAuth consent screen."""
    if not container.settings.google_oauth_client_id:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Google OAuth is not configured on this server",
        )
    state = secrets.token_urlsafe(24)
    query = urlencode(
        {
            "client_id": container.settings.google_oauth_client_id,
            "redirect_uri": container.settings.google_oauth_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    redirect = RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{query}")
    cookie_domain = (container.settings.auth_session_cookie_domain or "").strip() or None
    redirect.set_cookie(
        key=_OAUTH_STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        domain=cookie_domain,
        path="/",
    )
    return redirect


@router.get("/auth/google/callback")
async def google_oauth_callback(
    request: Request,
    code: str,
    container: ContainerDep,
    state: str | None = None,
) -> RedirectResponse:
    """Complete Google OAuth authorization code flow and set session cookie."""
    expected_state = request.cookies.get(_OAUTH_STATE_COOKIE) or ""
    if not state or not expected_state or not secrets.compare_digest(expected_state, state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or missing OAuth state parameter",
        )
    client_id = container.settings.google_oauth_client_id
    client_secret = container.settings.google_oauth_client_secret
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Google OAuth credentials are not configured",
        )
    claims = await _exchange_google_code(
        code=code,
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=container.settings.google_oauth_redirect_uri,
    )
    sub = str(claims["sub"])
    existing = await asyncio.to_thread(container.accounts.get_user_by_google_sub, sub)
    user_id = existing.user_id if existing else f"g_{hashlib.sha256(sub.encode()).hexdigest()[:20]}"
    email = str(claims.get("email") or "") or None
    name = str(claims.get("name") or email or "Player")
    picture = str(claims.get("picture") or "") or None
    user = await asyncio.to_thread(
        container.accounts.upsert_user,
        user_id=user_id,
        display_name=name,
        email=email,
        avatar_url=picture,
        google_sub=sub,
        tier=existing.tier if existing else "member",
    )
    redirect = RedirectResponse(url=container.settings.frontend_base_url)
    cookie_domain = (container.settings.auth_session_cookie_domain or "").strip() or None
    redirect.delete_cookie(key=_OAUTH_STATE_COOKIE, domain=cookie_domain, path="/")
    _set_session_cookie(redirect, user, request.url.scheme == "https", container)
    return redirect


@router.post("/auth/google/verify", response_model=MeResponse)
async def google_oauth_verify(
    request: Request,
    response: Response,
    body: GoogleTokenRequest,
    container: ContainerDep,
) -> MeResponse:
    """Verify Google ID token or authorization code directly and issue session cookie."""
    if body.id_token:
        claims = await _verify_google_id_token(
            id_token=body.id_token,
            expected_client_id=container.settings.google_oauth_client_id,
        )
    elif body.code:
        client_id = container.settings.google_oauth_client_id
        client_secret = container.settings.google_oauth_client_secret
        if not client_id or not client_secret:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail="Google OAuth credentials are not configured",
            )
        claims = await _exchange_google_code(
            code=body.code,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=body.redirect_uri or container.settings.google_oauth_redirect_uri,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either id_token or code",
        )

    sub = str(claims["sub"])
    existing = await asyncio.to_thread(container.accounts.get_user_by_google_sub, sub)
    user_id = existing.user_id if existing else f"g_{hashlib.sha256(sub.encode()).hexdigest()[:20]}"
    email = str(claims.get("email") or "") or None
    name = str(claims.get("name") or email or "Player")
    picture = str(claims.get("picture") or "") or None
    user = await asyncio.to_thread(
        container.accounts.upsert_user,
        user_id=user_id,
        display_name=name,
        email=email,
        avatar_url=picture,
        google_sub=sub,
        tier=existing.tier if existing else "member",
    )
    _set_session_cookie(response, user, request.url.scheme == "https", container)
    return await asyncio.to_thread(
        container.accounts.build_me_response,
        user.user_id,
        ads_enabled_flag=container.settings.ads_enabled,
        admin_emails=container.settings.admin_emails,
    )


@router.post("/auth/logout")
async def logout(
    request: Request, response: Response, container: ContainerDep
) -> dict[str, bool]:
    _verify_cross_site_origin(request, container)
    cookie_domain = (container.settings.auth_session_cookie_domain or "").strip() or None
    response.delete_cookie(
        key=container.settings.auth_session_cookie_name,
        domain=cookie_domain,
        path="/",
    )
    return {"ok": True}


@router.get("/me/played-games", response_model=list[PlayedGameEntry])
async def get_my_played_games(
    container: ContainerDep,
    user: AuthenticatedUserDep,
) -> list[PlayedGameEntry]:
    return await asyncio.to_thread(container.accounts.get_played_games, user.user_id)


@router.put("/me/played-games", response_model=list[PlayedGameEntry])
async def put_my_played_games(
    body: PlayedGamesSyncRequest,
    container: ContainerDep,
    user: AuthenticatedUserDep,
) -> list[PlayedGameEntry]:
    return await asyncio.to_thread(
        container.accounts.save_played_games,
        user.user_id,
        body.games,
    )


@router.post("/search/miss", response_model=SearchMissAck)
async def log_search_miss(
    request: Request,
    body: SearchMissRequest,
    container: ContainerDep,
) -> SearchMissAck:
    client_host = request.client.host if request.client else "unknown"
    container.limiter.check_or_raise(
        key=f"search_miss:{client_host}",
        limit=container.settings.rate_limit_lookup_per_minute,
    )
    await asyncio.to_thread(
        container.accounts.record_search_miss,
        query_text=body.query_text.strip(),
        locale=body.locale,
        result_count=body.result_count,
    )
    return SearchMissAck(recorded=True)
