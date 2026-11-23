from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.broker import QaStreamBroker
from app.agent.queue import FileQueueAdapter
from app.api.dependencies import AppContainer, RecipeCatalog
from app.api.routes_dev import router as dev_router
from app.api.routes_games import router as games_router
from app.api.routes_internal import router as internal_router
from app.api.routes_qa import router as qa_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.graph.factory import build_graph_repository


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create configured FastAPI application instance."""
    configure_logging()
    resolved_settings = settings or get_settings()

    container = AppContainer(
        settings=resolved_settings,
        recipes=RecipeCatalog(resolved_settings.recipes_dir),
        graph_repo=build_graph_repository(resolved_settings),
        queue=FileQueueAdapter(resolved_settings.queue_dir),
        broker=QaStreamBroker(),
    )

    application = FastAPI(
        title="Boardgame Ontology Assistant API",
        version="0.1.0",
        description="Hybrid GraphRAG + BYOD 2D Setup Guide & Subagent Queue Bridge",
    )
    application.state.container = container

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(games_router)
    application.include_router(qa_router)
    application.include_router(internal_router)
    if resolved_settings.app_env == "local":
        application.include_router(dev_router)

    @application.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "recipes_loaded": len(container.recipes.list_recipes()),
            "app_env": resolved_settings.app_env,
        }

    return application


app = create_app()
