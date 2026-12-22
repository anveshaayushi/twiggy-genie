"""One process serves everything: REST (/api), MCP (/mcp), Genie (/api/chat) and the web UI."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import api
from app.agent import router as agent_router
from app.agent.llm import OpenAICompatModel
from app.config import get_settings
from app.errors import DomainError
from app.mcp_server import McpGate, build_server, transport_security
from app.seed import seed

WEB_DIR = Path(__file__).resolve().parent.parent / "web" / "dist"


def create_app() -> FastAPI:
    mcp = build_server()
    # Stateless: no session to lose on restart, and it serves both current and 2025-era MCP clients.
    mcp_app = mcp.streamable_http_app(stateless_http=True, json_response=True,
                                      transport_security=transport_security())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        seed()
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
    settings = get_settings()
    configured = settings.llm_api_key and settings.llm_model
    app.state.model = (OpenAICompatModel(settings.llm_api_key, settings.llm_base_url, settings.llm_model)
                       if configured else None)

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError):
        return JSONResponse(error.as_dict(), status_code=error.status)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    app.include_router(api.router)
    app.include_router(agent_router.router)
    app.router.routes.extend(mcp_app.routes)  # the /mcp route itself
    app.add_middleware(McpGate)
    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


app = create_app()
