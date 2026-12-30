"""HTTP client used by downstream microservices to verify bearer tokens with auth-service."""
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx

bearer = HTTPBearer(auto_error=False)


class AuthClient:
    def __init__(
        self,
        base_url: str,
        internal_token: str = "",
        timeout: float = 3.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.internal_token = internal_token
        self.timeout = timeout
        self.transport = transport

    def verify(self, token: str, request_id: str = "") -> dict:
        if not self.base_url:
            raise HTTPException(503, "Account service unavailable")
        headers = {"Authorization": f"Bearer {token}"}
        if self.internal_token:
            headers["X-Internal-Service-Token"] = self.internal_token
        if request_id:
            headers["X-Request-ID"] = request_id
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(f"{self.base_url}/internal/verify", headers=headers)
        except httpx.HTTPError:
            raise HTTPException(503, "Account service unavailable") from None
        if response.status_code == 401:
            raise HTTPException(401, "Invalid credentials or session", headers={"WWW-Authenticate": "Bearer"})
        if response.status_code != 200:
            raise HTTPException(503, "Account service unavailable")
        return response.json()


def require_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> dict:
    token = credentials.credentials if credentials else ""
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise HTTPException(401, "Invalid credentials or session", headers={"WWW-Authenticate": "Bearer"})
    client: AuthClient = request.app.state.auth_client
    request_id = getattr(request.state, "request_id", "")
    return client.verify(token, request_id=request_id)
