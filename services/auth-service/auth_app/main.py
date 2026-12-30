"""FastAPI entry point for auth-service (public auth + internal token verification)."""
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime
import hmac
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import psycopg
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from shared.config import ServiceSettings, reject_nul, resolve_client_ip
from shared.http_hardening import create_service_app

from .service import Accounts, AuthFailure

bearer = HTTPBearer(auto_error=False)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=128), AfterValidator(reject_nul)]


class Registration(Credentials):
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80), AfterValidator(reject_nul)
    ]
    password: Annotated[str, StringConstraints(min_length=12, max_length=128), AfterValidator(reject_nul)]


class Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class Profile(BaseModel):
    id: UUID
    display_name: str
    email: EmailStr
    created_at: datetime
    updated_at: datetime
    active: bool


class Tokens(Refresh):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int


class AuthLimiter:
    def __init__(self):
        self.clients: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()
        self.lock = Lock()

    def check(self, ip: str, operation: str) -> None:
        now = monotonic()
        key = (ip, operation)
        allowance = {"register": 5, "login": 12, "refresh": 30, "logout": 30}[operation]
        with self.lock:
            start, count = self.clients.get(key, (now, 0))
            if now - start >= 60:
                start, count = now, 0
            if count >= allowance:
                raise HTTPException(429, "Too many attempts", headers={"Retry-After": "60"})
            self.clients[key] = (start, count + 1)
            self.clients.move_to_end(key)
            if len(self.clients) > 2048:
                self.clients.popitem(last=False)


def _call(request: Request, operation: str, *args):
    if operation != "profile":
        client_ip = resolve_client_ip(request, getattr(request.app.state, "trusted_proxies", ()))
        request.app.state.auth_limiter.check(client_ip, operation)
    try:
        return getattr(request.app.state.accounts, operation)(*args)
    except AuthFailure as error:
        messages = {
            401: "Invalid credentials or session",
            409: "Account could not be created",
            429: "Too many attempts",
        }
        headers = {401: {"WWW-Authenticate": "Bearer"}, 429: {"Retry-After": "60"}}
        raise HTTPException(error.status, messages[error.status], headers=headers.get(error.status)) from None
    except psycopg.Error:
        raise HTTPException(503, "Account service unavailable") from None


def _verify_bearer(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> dict:
    token = credentials.credentials if credentials else ""
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise HTTPException(401, "Invalid credentials or session", headers={"WWW-Authenticate": "Bearer"})
    return _call(request, "profile", token)


def create_app(settings: ServiceSettings | None = None, account_factory=Accounts):
    cfg = settings or ServiceSettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        accounts = await run_in_threadpool(account_factory)
        app.state.accounts = accounts
        app.state.auth_limiter = AuthLimiter()
        await run_in_threadpool(accounts.pool.open)
        try:
            yield
        finally:
            await run_in_threadpool(accounts.pool.close)

    app = create_service_app(
        service_name="auth-service",
        title="SmartTourism Morocco — Auth Service",
        settings=cfg,
        lifespan=lifespan,
    )

    router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

    @router.post("/register", status_code=201, response_model=Profile)
    def register(request: Request, data: Registration):
        return _call(request, "register", data.display_name, data.email.lower(), data.password)

    @router.post("/login", response_model=Tokens)
    def login(request: Request, data: Credentials):
        return _call(request, "login", data.email.lower(), data.password)

    @router.post("/refresh", response_model=Tokens)
    def refresh(request: Request, data: Refresh):
        return _call(request, "refresh", data.refresh_token)

    @router.post("/logout", status_code=204)
    def logout(request: Request, data: Refresh):
        _call(request, "logout", data.refresh_token)
        return Response(status_code=204)

    @router.get("/me", response_model=Profile)
    def me(user: Annotated[dict, Depends(_verify_bearer)]):
        return user

    @app.post("/internal/verify", response_model=Profile, include_in_schema=False)
    def internal_verify(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ):
        expected = cfg.internal_service_token
        if expected:
            provided = request.headers.get("x-internal-service-token", "")
            if not provided or not hmac.compare_digest(provided, expected):
                raise HTTPException(403, "Internal service token required")
        return _verify_bearer(request, credentials)

    @app.get("/ready", include_in_schema=False)
    def ready(request: Request):
        ok = request.app.state.accounts.healthy()
        return JSONResponse({"service": "auth-service", "postgresql": ok}, status_code=200 if ok else 503)

    app.include_router(router)
    return app


app = create_app()
