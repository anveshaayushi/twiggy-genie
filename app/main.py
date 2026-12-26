"""One process serves everything: REST (/api), MCP (/mcp), Genie (/api/chat) and the web UI."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DataError, DBAPIError, StatementError

from app import api, group_api
from app.agent import router as agent_router
from app.agent.llm import OpenAICompatModel
from app.config import get_settings
from app.errors import BAD_INPUT, DomainError
from app.keep_awake import keep_awake
from app.mcp_server import McpGate, build_server, transport_security
from app.seed import seed

WEB_DIR = Path(__file__).resolve().parent.parent / "web" / "dist"


def _printable(value) -> str:
    return str(value).encode("utf-8", "replace").decode()


def create_app() -> FastAPI:
    mcp = build_server()
    # Stateless: no session to lose on restart, and it serves both current and 2025-era MCP clients.
    mcp_app = mcp.streamable_http_app(stateless_http=True, json_response=True,
                                      transport_security=transport_security())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        seed()
        settings = get_settings()
        url = settings.render_external_url
        ping = asyncio.create_task(keep_awake(url)) if url and settings.keep_awake else None
        async with mcp.session_manager.run():
            yield
        if ping:
            ping.cancel()

    app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
    settings = get_settings()
    configured = settings.llm_api_key and settings.llm_model
    fallback = settings.llm_fallback_model  # the default is a Gemini model: no use with another provider
    if "googleapis.com" not in settings.llm_base_url and "llm_fallback_model" not in settings.model_fields_set:
        fallback = ""
    app.state.model = (OpenAICompatModel(settings.llm_api_key, settings.llm_base_url, settings.llm_model, fallback)
                       if configured else None)

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError):
        return JSONResponse(error.as_dict(), status_code=error.status)

    # The default 422 echoes the input back, which itself crashes on NaN or broken unicode.
    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError):
        detail = [{"loc": [_printable(part) for part in e["loc"]], "msg": _printable(e["msg"])}
                  for e in error.errors()]
        return JSONResponse({"error": "invalid_input", "detail": detail}, status_code=422)

    @app.exception_handler(StatementError)  # covers DataError: a NUL byte, an integer out of range
    async def unstorable(_: Request, error: StatementError):
        if isinstance(error, DBAPIError) and not isinstance(error, DataError):
            raise error  # a real database fault, not bad input
        return JSONResponse(BAD_INPUT, status_code=422)

    @app.exception_handler(UnicodeError)
    async def bad_unicode(_: Request, __: UnicodeError):
        return JSONResponse(BAD_INPUT, status_code=422)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    app.include_router(api.router)
    app.include_router(group_api.router)
    app.include_router(agent_router.router)
    app.router.routes.extend(mcp_app.routes)  # the /mcp route itself
    app.add_middleware(McpGate)
    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


app = create_app()
