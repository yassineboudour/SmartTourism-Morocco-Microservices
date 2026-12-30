"""FastAPI entry point for ai-rag-service."""
import asyncio
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from shared.config import ServiceSettings, reject_nul
from shared.http_hardening import create_service_app

from .conversation import ConversationInput, ConversationResponse, PlannerClient, route_planner_http
from .rag_service import RagEngine

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), AfterValidator(reject_nul)]
Language = Literal["fr", "en", "ar"]


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200), AfterValidator(reject_nul)]
    language: Language | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    radius_km: float = Field(50, gt=0, le=200)
    preferences: list[Label] = Field(default_factory=list, max_length=20)
    limit: int | None = Field(None, ge=1, le=10)

    @model_validator(mode="after")
    def paired_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both coordinates or neither")
        return self


def create_app(
    settings: ServiceSettings | None = None,
    engine_factory=RagEngine,
    planner_client_factory=None,
):
    cfg = settings or ServiceSettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        engine = await run_in_threadpool(engine_factory, cfg)
        app.state.engine = engine
        app.state.chat_slot = asyncio.Semaphore(1)
        app.state.planner_client = (
            planner_client_factory(cfg)
            if planner_client_factory is not None
            else PlannerClient(cfg.planner_ml_url)
        )
        await run_in_threadpool(engine.open)
        try:
            yield
        finally:
            await run_in_threadpool(engine.close)

    app = create_service_app(
        service_name="ai-rag-service",
        title="SmartTourism Morocco — AI RAG Service",
        settings=cfg,
        lifespan=lifespan,
        rate_limits=(("/api/v1/assistant/", 20),),
    )

    @app.get("/ready", include_in_schema=False)
    def ready(request: Request):
        engine = request.app.state.engine
        db_ok = engine.db_ready()
        ollama_ok = engine.ollama_ready()
        return JSONResponse(
            {"service": "ai-rag-service", "postgresql": db_ok, "ollama": ollama_ok},
            status_code=200 if db_ok else 503,
        )

    router = APIRouter(prefix="/api/v1/assistant", tags=["Assistant"])

    @router.post("/chat")
    async def chat(request: Request, payload: ChatInput):
        slot = request.app.state.chat_slot
        try:
            await asyncio.wait_for(slot.acquire(), timeout=0.2)
        except TimeoutError:
            raise HTTPException(503, "Assistant busy", headers={"Retry-After": "3"}) from None
        try:
            return await run_in_threadpool(request.app.state.engine.chat, payload)
        finally:
            slot.release()

    @router.post("/conversation", response_model=ConversationResponse)
    async def conversation(request: Request, payload: ConversationInput):
        request_id = getattr(request.state, "request_id", "")
        planned = await run_in_threadpool(
            route_planner_http, request.app.state.planner_client, payload, request_id
        )
        if planned is not None:
            return planned
        slot = request.app.state.chat_slot
        try:
            await asyncio.wait_for(slot.acquire(), timeout=0.2)
        except TimeoutError:
            raise HTTPException(503, "Assistant busy", headers={"Retry-After": "3"}) from None
        try:
            rag_result = await run_in_threadpool(
                request.app.state.engine.chat,
                ChatInput(message=payload.message, language=payload.language),
            )
            return ConversationResponse(kind="rag", rag=rag_result, state={})
        finally:
            slot.release()

    app.include_router(router)
    return app


app = create_app()
