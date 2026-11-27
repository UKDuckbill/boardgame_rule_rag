import asyncio

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.broker import QaStreamBroker
from app.agent.cache import TwoStageSemanticCache
from app.agent.judge import JudgeValidator
from app.agent.queue import FileQueueAdapter
from app.api.dependencies import AppContainer, RecipeCatalog
from app.api.rate_limit import SlidingWindowRateLimiter
from app.api.routes_auth import router as auth_router
from app.api.routes_dev import qa_reset_router as dev_qa_reset_router
from app.api.routes_dev import recipes_router as dev_recipes_router
from app.api.routes_dev import router as dev_router
from app.api.routes_games import router as games_router
from app.api.routes_internal import router as internal_router
from app.api.routes_internal import rulebooks_internal_router
from app.api.routes_qa import router as qa_router
from app.api.routes_rulebooks import restore_calibrated_uploads_sync
from app.api.routes_rulebooks import router as rulebooks_router
from app.core.accounts import build_account_store
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.graph.factory import build_graph_repository
from app.graph.migrations import ensure_postgres_schema, inspect_postgres_schema


def _collect_queue_counts(container: AppContainer) -> dict[str, int]:
    root = container.settings.queue_dir
    buckets = ("inbox", "processing", "outbox", "review_queue", "cache_candidates")
    counts: dict[str, int] = {}
    for bucket in buckets:
        folder = root / bucket
        counts[bucket] = len(list(folder.glob("*.json"))) if folder.exists() else 0
    return counts


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create configured FastAPI application instance."""
    configure_logging()
    resolved_settings = settings or get_settings()
    if resolved_settings.graph_backend == "postgres":
        ensure_postgres_schema(resolved_settings.database_url)

    recipes = RecipeCatalog(
        resolved_settings.recipes_dir,
        expansions_dir=resolved_settings.expansions_dir,
    )
    graph_repo = build_graph_repository(resolved_settings)
    title_maps = recipes.title_maps_by_locale()
    exp_title_maps = recipes.expansion_title_maps_by_locale()
    judge = JudgeValidator(similarity_threshold=resolved_settings.similarity_analogy_threshold)
    semantic_cache = TwoStageSemanticCache(
        graph_repo=graph_repo,
        game_titles=title_maps["ko"],
        game_titles_en=title_maps["en"],
        expansion_titles=exp_title_maps["ko"],
        expansion_titles_en=exp_title_maps["en"],
        similarity_analogy_threshold=resolved_settings.similarity_analogy_threshold,
        judge=judge,
    )
    promoted_path = resolved_settings.queue_dir / "promoted_cache.json"
    if promoted_path.is_file():
        semantic_cache.load_promoted_file(promoted_path)

    container = AppContainer(
        settings=resolved_settings,
        recipes=recipes,
        graph_repo=graph_repo,
        queue=FileQueueAdapter(resolved_settings.queue_dir),
        broker=QaStreamBroker(),
        limiter=SlidingWindowRateLimiter(),
        accounts=build_account_store(resolved_settings),
        semantic_cache=semantic_cache,
    )
    restore_calibrated_uploads_sync(container)
    title_maps = recipes.title_maps_by_locale()
    exp_title_maps = recipes.expansion_title_maps_by_locale()
    semantic_cache.game_titles.update(title_maps["ko"])
    semantic_cache.game_titles_en.update(title_maps["en"])
    semantic_cache.expansion_titles.update(exp_title_maps["ko"])
    semantic_cache.expansion_titles_en.update(exp_title_maps["en"])

    application = FastAPI(
        title="Boardgame Ontology Assistant API",
        version="0.1.0",
        description="Hybrid GraphRAG + BYOD 2D Setup Guide & Subagent Queue Bridge",
    )
    application.state.container = container

    @application.middleware("http")
    async def enforce_cross_site_csrf_origin(
        request: Request,
        call_next: object,
    ) -> Response:
        if (
            resolved_settings.auth_session_cookie_samesite == "none"
            and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and not request.url.path.startswith("/api/v1/internal/")
            and resolved_settings.auth_session_cookie_name in request.cookies
        ):
            origin = (request.headers.get("origin") or "").rstrip("/")
            allowed = {o.rstrip("/") for o in resolved_settings.cors_origins if o.strip()}
            if not origin or origin not in allowed:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-site request origin is not in CORS_ORIGINS"},
                )
        return await call_next(request)  # type: ignore[operator, no-any-return]

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth_router)
    application.include_router(games_router)
    application.include_router(rulebooks_router)
    application.include_router(qa_router)
    application.include_router(internal_router)
    application.include_router(rulebooks_internal_router)
    if resolved_settings.app_env == "local":
        application.include_router(dev_router)
        application.include_router(dev_recipes_router)
        application.include_router(dev_qa_reset_router)

    @application.get("/health")
    async def health() -> dict[str, object]:
        db_ok = await asyncio.to_thread(container.graph_repo.ping)
        schema_ok = True
        missing_schema: list[str] = []
        if resolved_settings.graph_backend == "postgres":
            try:
                schema_ok, missing_schema = await asyncio.to_thread(
                    inspect_postgres_schema,
                    resolved_settings.database_url,
                )
            except Exception as exc:
                schema_ok = False
                missing_schema = [f"inspect_error:{type(exc).__name__}"]
        cache_errors = (
            container.semantic_cache.lookup_errors
            if container.semantic_cache is not None
            else 0
        )
        queue_counts = await asyncio.to_thread(_collect_queue_counts, container)
        healthy = db_ok and schema_ok and cache_errors == 0
        return {
            "status": "ok" if healthy else "degraded",
            "recipes_loaded": len(container.recipes.list_recipes()),
            "app_env": resolved_settings.app_env,
            "graph_backend": resolved_settings.graph_backend,
            "db_ok": db_ok,
            "schema_ok": schema_ok,
            "missing_schema": missing_schema,
            "cache_lookup_errors": cache_errors,
            "queue_counts": queue_counts,
        }

    return application


def __getattr__(name: str) -> FastAPI:
    """Lazily instantiate default ASGI `app` on attribute access (preserving fail-closed checks)."""
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
