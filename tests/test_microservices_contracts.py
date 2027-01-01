"""In-process ASGI contract tests covering all 4 SmartTourism Morocco microservices."""
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sys
import uuid

from fastapi.testclient import TestClient
import httpx
import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[1]
for rel in (
    "",
    "services/auth-service",
    "services/catalogue-service",
    "services/planner-ml-service",
    "services/ai-rag-service",
):
    target = str(ROOT / rel) if rel else str(ROOT)
    if target not in sys.path:
        sys.path.insert(0, target)

from auth_app.main import create_app as create_auth_app  # noqa: E402
from auth_app.service import Accounts, AuthFailure, digest as auth_digest  # noqa: E402
from catalogue_app.main import create_app as create_catalogue_app  # noqa: E402
from catalogue_app.repository import CatalogueRepository  # noqa: E402
from planner_app.main import create_app as create_planner_app  # noqa: E402
from planner_app.recommender_adapter import PlannerEngine  # noqa: E402
from rag_app.conversation import PlannerClient  # noqa: E402
from rag_app.main import create_app as create_rag_app  # noqa: E402
from rag_app.rag_service import RagEngine  # noqa: E402
from shared.auth_client import AuthClient  # noqa: E402
from shared.config import ServiceSettings  # noqa: E402

INTERNAL_TOKEN = "internal-test-secret-0123456789"


def _asgi_transport(client: TestClient, captured_headers: list[dict] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        headers = {k: v for k, v in request.headers.items() if k.lower() not in {"host", "content-length"}}
        if captured_headers is not None:
            captured_headers.append({"path": request.url.path, "headers": dict(headers)})
        resp = client.request(
            request.method,
            request.url.raw_path.decode("ascii"),
            headers=headers,
            content=request.content,
        )
        return httpx.Response(
            status_code=resp.status_code,
            headers=dict(resp.headers),
            content=resp.content,
        )

    return httpx.MockTransport(handler)


class FakePool:
    def __init__(self, handler=None):
        self.handler = handler
        self.opened = False

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    @contextmanager
    def connection(self, timeout=None):
        if self.handler is None:
            raise psycopg.OperationalError("Database unavailable")
        yield FakeConn(self.handler)


class FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    def __init__(self, handler):
        self._handler = handler

    def execute(self, sql, params=()):
        return FakeResult(self._handler(sql, params))


class FakeAccounts:
    """In-memory replacement for auth_app.service.Accounts."""

    def __init__(self, *, db_ok: bool = True):
        self.db_ok = db_ok
        self.pool = FakePool(handler=lambda sql, params: [(1,)] if db_ok else None)
        self.users_by_email: dict[str, dict] = {}
        self.sessions_by_access: dict[str, dict] = {}
        self.refresh_map: dict[str, dict] = {}

    def healthy(self) -> bool:
        return self.db_ok

    def register(self, display_name: str, email: str, password: str) -> dict:
        if not self.db_ok:
            raise psycopg.OperationalError("DB down")
        if email in self.users_by_email:
            raise AuthFailure(409)
        now = datetime.now(timezone.utc)
        user = {
            "id": str(uuid.uuid4()),
            "display_name": display_name,
            "email": email,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "active": True,
            "_password": password,
        }
        self.users_by_email[email] = user
        return {k: v for k, v in user.items() if not k.startswith("_")}

    def login(self, email: str, password: str) -> dict:
        user = self.users_by_email.get(email)
        if not user or user["_password"] != password:
            raise AuthFailure(401)
        access = secrets.token_hex(32)
        refresh = secrets.token_hex(32)
        profile = {k: v for k, v in user.items() if not k.startswith("_")}
        self.sessions_by_access[access] = profile
        self.refresh_map[refresh] = profile
        return {"access_token": access, "refresh_token": refresh, "token_type": "bearer", "expires_in": 900}

    def profile(self, token: str) -> dict:
        user = self.sessions_by_access.get(token)
        if not user:
            raise AuthFailure(401)
        return user

    def refresh(self, token: str) -> dict:
        user = self.refresh_map.pop(token, None)
        if not user:
            raise AuthFailure(401)
        return self.login(user["email"], user["_password"])

    def logout(self, token: str) -> None:
        self.refresh_map.pop(token, None)


class InMemoryPlannerStore:
    """In-memory PostgreSQL replacement for app_travel.saved_plans + app_feedback.*."""

    def __init__(self):
        self.saved_plans: dict[str, dict] = {}
        self.history: dict[str, dict] = {}
        self.feedback: dict[str, dict] = {}

    def handle(self, sql: str, params=()):
        q = " ".join(sql.split()).upper()
        if q == "SELECT 1":
            return [(1,)]
        if q.startswith("INSERT INTO APP_TRAVEL.SAVED_PLANS"):
            plan_id, user_id, title, req_json, plan_json = params
            self.saved_plans[str(plan_id)] = {
                "id": str(plan_id),
                "user_id": str(user_id),
                "title": title,
                "request": json.loads(req_json),
                "plan": json.loads(plan_json),
            }
            return [{"id": str(plan_id)}]
        if q.startswith("SELECT PLAN FROM APP_TRAVEL.SAVED_PLANS WHERE ID=%S AND USER_ID=%S"):
            plan_id, user_id = params
            rec = self.saved_plans.get(str(plan_id))
            if rec and rec["user_id"] == str(user_id):
                return [{"plan": rec["plan"]}]
            return []
        if q.startswith("SELECT PLAN FROM APP_TRAVEL.SAVED_PLANS WHERE USER_ID=%S"):
            user_id, limit = params
            rows = [{"plan": r["plan"]} for r in self.saved_plans.values() if r["user_id"] == str(user_id)]
            return rows[:limit]
        if q.startswith("DELETE FROM APP_TRAVEL.SAVED_PLANS"):
            plan_id, user_id = params
            rec = self.saved_plans.get(str(plan_id))
            if rec and rec["user_id"] == str(user_id):
                del self.saved_plans[str(plan_id)]
                return [{"id": str(plan_id)}]
            return []
        if q.startswith("INSERT INTO APP_FEEDBACK.INTERACTION_HISTORY"):
            entry_id, user_id, kind, summary, meta_json = params
            now = datetime.now(timezone.utc)
            rec = {
                "id": entry_id,
                "user_id": str(user_id),
                "kind": kind,
                "summary": summary,
                "metadata": json.loads(meta_json),
                "created_at": now,
            }
            self.history[str(entry_id)] = rec
            return [{k: v for k, v in rec.items() if k != "user_id"}]
        if q.startswith("SELECT ID, KIND, SUMMARY, METADATA, CREATED_AT FROM APP_FEEDBACK.INTERACTION_HISTORY"):
            if "AND KIND=%S" in q:
                user_id, kind, limit = params
                rows = [
                    {k: v for k, v in r.items() if k != "user_id"}
                    for r in self.history.values()
                    if r["user_id"] == str(user_id) and r["kind"] == kind
                ]
            else:
                user_id, limit = params
                rows = [
                    {k: v for k, v in r.items() if k != "user_id"}
                    for r in self.history.values()
                    if r["user_id"] == str(user_id)
                ]
            return sorted(rows, key=lambda x: x["created_at"], reverse=True)[:limit]
        if q.startswith("DELETE FROM APP_FEEDBACK.INTERACTION_HISTORY"):
            entry_id, user_id = params
            rec = self.history.get(str(entry_id))
            if rec and rec["user_id"] == str(user_id):
                del self.history[str(entry_id)]
                return [{"id": entry_id}]
            return []
        if q.startswith("INSERT INTO APP_FEEDBACK.VALIDATION_FEEDBACK"):
            fid, user_id, target_type, target_ref, verdict, rating, comment = params
            now = datetime.now(timezone.utc)
            rec = {
                "id": fid,
                "user_id": str(user_id),
                "target_type": target_type,
                "target_ref": target_ref,
                "verdict": verdict,
                "rating": rating,
                "comment": comment,
                "created_at": now,
            }
            self.feedback[str(fid)] = rec
            return [{k: v for k, v in rec.items() if k != "user_id"}]
        if q.startswith("SELECT ID, TARGET_TYPE, TARGET_REF, VERDICT, RATING, COMMENT, CREATED_AT FROM APP_FEEDBACK.VALIDATION_FEEDBACK"):
            user_id, limit = params
            rows = [
                {k: v for k, v in r.items() if k != "user_id"}
                for r in self.feedback.values()
                if r["user_id"] == str(user_id)
            ]
            return sorted(rows, key=lambda x: x["created_at"], reverse=True)[:limit]
        if "GROUP BY TARGET_TYPE, VERDICT" in q:
            buckets: dict[tuple[str, str], dict] = {}
            for r in self.feedback.values():
                key = (r["target_type"], r["verdict"])
                b = buckets.setdefault(key, {"cnt": 0, "ratings": []})
                b["cnt"] += 1
                if r["rating"] is not None:
                    b["ratings"].append(r["rating"])
            return [
                {
                    "target_type": target,
                    "verdict": verdict,
                    "cnt": data["cnt"],
                    "avg_rating": (sum(data["ratings"]) / len(data["ratings"])) if data["ratings"] else None,
                }
                for (target, verdict), data in buckets.items()
            ]
        raise AssertionError(f"Unhandled SQL in FakeStore: {q}")


def _make_catalogue_repo(settings: ServiceSettings, *, publish_guides: bool = False):
    repo = CatalogueRepository(settings)

    def handle(sql: str, params=()):
        q = " ".join(sql.split()).upper()
        if q == "SELECT 1":
            return [(1,)]
        if "SELECT COUNT(*) FROM GOVERNMENT_TOURIST_GUIDES" in q:
            return [(1,)]
        if "FROM GOVERNMENT_TOURIST_GUIDES" in q:
            if publish_guides:
                return [(1, "Alami", "Karim", "Marrakech", "Guide national", "fr")]
            return [(1, "Marrakech", "Guide national", "fr")]
        raise AssertionError(f"Unexpected catalogue SQL: {q}")

    repo.pool = FakePool(handler=handle)
    return repo


@pytest.fixture(scope="module")
def shared_planner_engine():
    engine = PlannerEngine()
    return engine


@pytest.fixture(scope="module")
def shared_rag_engine():
    settings = ServiceSettings(origins=("http://localhost:8081",))
    engine = RagEngine(settings)
    engine.search_service.model_unavailable = True
    engine.pool = FakePool(handler=None)
    engine.assistant.targeted.fetch = lambda ids: [
        {**engine.places[pid], "passage": engine.places[pid]["description"]}
        for pid in ids
        if pid in engine.places
    ]
    return engine


def test_auth_service_contracts_and_security_headers():
    settings = ServiceSettings(
        origins=("http://localhost:8081",),
        internal_service_token=INTERNAL_TOKEN,
    )
    app_ok = create_auth_app(settings, account_factory=lambda: FakeAccounts(db_ok=True))
    with TestClient(app_ok) as client:
        live = client.get("/live", headers={"X-Request-ID": "req-auth-01"})
        assert live.status_code == 200
        assert live.headers["x-request-id"] == "req-auth-01"
        assert live.headers["x-content-type-options"] == "nosniff"
        assert live.headers["x-frame-options"] == "DENY"
        assert live.headers["referrer-policy"] == "no-referrer"

        assert client.get("/ready").status_code == 200

        bad_nul = client.post(
            "/api/v1/auth/register",
            json={"display_name": "Alice\x00", "email": "alice@example.com", "password": "StrongPassword123!"},
        )
        assert bad_nul.status_code == 422

        reg = client.post(
            "/api/v1/auth/register",
            json={"display_name": "Alice", "email": "alice@example.com", "password": "StrongPassword123!"},
        )
        assert reg.status_code == 201
        assert reg.headers["cache-control"] == "no-store"

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "StrongPassword123!"},
        )
        assert login.status_code == 200
        access = login.json()["access_token"]

        assert client.get("/api/v1/auth/me").status_code == 401
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
        assert me.status_code == 200
        assert me.json()["email"] == "alice@example.com"

        # /internal/verify enforces internal service token + bearer token
        assert client.post("/internal/verify", headers={"Authorization": f"Bearer {access}"}).status_code == 403
        assert (
            client.post(
                "/internal/verify",
                headers={"Authorization": f"Bearer {access}", "X-Internal-Service-Token": "wrong-token"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/internal/verify",
                headers={"Authorization": f"Bearer {'0' * 64}", "X-Internal-Service-Token": INTERNAL_TOKEN},
            ).status_code
            == 401
        )
        ok_verify = client.post(
            "/internal/verify",
            headers={"Authorization": f"Bearer {access}", "X-Internal-Service-Token": INTERNAL_TOKEN},
        )
        assert ok_verify.status_code == 200
        assert ok_verify.json()["email"] == "alice@example.com"

    app_down = create_auth_app(settings, account_factory=lambda: FakeAccounts(db_ok=False))
    with TestClient(app_down) as client:
        assert client.get("/ready").status_code == 503


def test_catalogue_service_contracts_and_privacy():
    settings = ServiceSettings(origins=("http://localhost:8081",), publish_guide_names=False)
    app = create_catalogue_app(settings, repo_factory=lambda cfg: _make_catalogue_repo(cfg, publish_guides=False))
    with TestClient(app) as client:
        all_places = client.get("/api/v1/places", params={"limit": 5})
        assert all_places.status_code == 200
        assert all_places.json()["total"] == 2952

        tetouan = client.get("/api/v1/places", params={"city": "Tetouan"})
        assert tetouan.status_code == 200
        assert tetouan.json()["total"] == 41

        meknes = client.get("/api/v1/places", params={"city": "Meknès"})
        assert meknes.status_code == 200
        assert meknes.json()["total"] > 0

        emoji = client.get("/api/v1/places", params={"q": "🌴🇲🇦"})
        assert emoji.status_code == 200
        assert emoji.json()["total"] == 0

        filters = client.get("/api/v1/places/filters")
        assert filters.status_code == 200
        assert "Ceuta" not in filters.json()["cities"]
        assert "Melilla" not in filters.json()["cities"]

        sample_id = all_places.json()["items"][0]["place_id"]
        assert client.get(f"/api/v1/places/{sample_id}").status_code == 200
        assert client.get("/api/v1/places/999999").status_code == 404

        guides = client.get("/api/v1/travel/guides")
        assert guides.status_code == 200
        assert guides.json()["items"][0]["first_name"] is None
        assert guides.json()["items"][0]["last_name"] == "Guide"

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        body = health.json()
        assert body["api"] == "ok"
        assert body["postgresql"] is True
        assert "services" in body


def test_planner_ml_auth_history_and_feedback_contracts(shared_planner_engine):
    store = InMemoryPlannerStore()
    shared_planner_engine.pool = FakePool(handler=store.handle)

    auth_settings = ServiceSettings(internal_service_token=INTERNAL_TOKEN)
    auth_app = create_auth_app(auth_settings, account_factory=lambda: FakeAccounts(db_ok=True))

    with TestClient(auth_app) as auth_client:
        alice_reg = auth_client.post(
            "/api/v1/auth/register",
            json={"display_name": "Alice", "email": "alice@example.com", "password": "StrongPassword123!"},
        )
        bob_reg = auth_client.post(
            "/api/v1/auth/register",
            json={"display_name": "Bob", "email": "bob@example.com", "password": "StrongPassword123!"},
        )
        assert alice_reg.status_code == 201 and bob_reg.status_code == 201
        alice_tok = auth_client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "StrongPassword123!"},
        ).json()["access_token"]
        bob_tok = auth_client.post(
            "/api/v1/auth/login",
            json={"email": "bob@example.com", "password": "StrongPassword123!"},
        ).json()["access_token"]

        planner_settings = ServiceSettings(
            auth_service_url="http://auth-service:8001",
            internal_service_token=INTERNAL_TOKEN,
        )
        planner_app = create_planner_app(
            planner_settings,
            engine_factory=lambda: shared_planner_engine,
            auth_client_factory=lambda cfg: AuthClient(
                cfg.auth_service_url,
                cfg.internal_service_token,
                transport=_asgi_transport(auth_client),
            ),
        )

        with TestClient(planner_app) as client:
            assert client.get("/ready").status_code == 200

            # Recommendations: zero Ceuta/Melilla on Nador/Tétouan
            for city in ("Nador", "Tétouan"):
                rec = client.post("/api/v1/recommendations", json={"city": city, "limit": 5})
                assert rec.status_code == 200
                names = " ".join(i["name"] for i in rec.json()["items"]).lower()
                assert "ceuta" not in names and "melilla" not in names

            # Generate plan: caps visits when available_hours_per_day=2
            gen = client.post(
                "/api/v1/planner/generate",
                json={
                    "destination": "Marrakech",
                    "days": 2,
                    "travelers": 2,
                    "available_hours_per_day": 2,
                    "pace": "active",
                    "budget": {"budget": 4000, "travelers": 2, "days": 2, "costs": []},
                },
            )
            assert gen.status_code == 200
            assert gen.json()["days"][0]["visit_minutes"] <= 120

            # Mismatched budget.days -> 422
            bad_days = client.post(
                "/api/v1/planner/generate",
                json={
                    "destination": "Marrakech",
                    "days": 2,
                    "travelers": 2,
                    "budget": {"budget": 3000, "travelers": 2, "days": 4, "costs": []},
                },
            )
            assert bad_days.status_code == 422

            # NUL byte rejected -> 422
            bad_nul = client.post(
                "/api/v1/planner/generate",
                json={
                    "destination": "Marrakech\x00",
                    "days": 2,
                    "travelers": 2,
                    "budget": {"budget": 3000, "travelers": 2, "days": 2, "costs": []},
                },
            )
            assert bad_nul.status_code == 422

            # Saved trips require auth via auth-service /internal/verify
            trip_payload = {
                "destination": "Marrakech",
                "days": 2,
                "travelers": 2,
                "budget": {"budget": 3500, "travelers": 2, "days": 2, "costs": []},
            }
            assert client.post("/api/v1/planner/trips", json=trip_payload).status_code == 401
            saved = client.post(
                "/api/v1/planner/trips",
                json=trip_payload,
                headers={"Authorization": f"Bearer {alice_tok}"},
            )
            assert saved.status_code == 201
            plan_id = saved.json()["plan_id"]
            assert (
                client.get(f"/api/v1/planner/trips/{plan_id}", headers={"Authorization": f"Bearer {bob_tok}"}).status_code
                == 404
            )

            # History CRUD + anti-IDOR
            h_post = client.post(
                "/api/v1/history",
                json={"kind": "rag", "summary": "Question sur Marrakech", "metadata": {"lang": "fr"}},
                headers={"Authorization": f"Bearer {alice_tok}"},
            )
            assert h_post.status_code == 201
            entry_id = h_post.json()["id"]
            h_list = client.get("/api/v1/history", headers={"Authorization": f"Bearer {alice_tok}"})
            assert h_list.status_code == 200 and len(h_list.json()) == 1
            assert (
                client.delete(f"/api/v1/history/{entry_id}", headers={"Authorization": f"Bearer {bob_tok}"}).status_code
                == 404
            )
            assert (
                client.delete(f"/api/v1/history/{entry_id}", headers={"Authorization": f"Bearer {alice_tok}"}).status_code
                == 204
            )

            # Validation feedback + summary
            assert (
                client.post(
                    "/api/v1/feedback",
                    json={"target_type": "rag", "target_ref": "bad\x00", "verdict": "helpful"},
                    headers={"Authorization": f"Bearer {alice_tok}"},
                ).status_code
                == 422
            )
            f1 = client.post(
                "/api/v1/feedback",
                json={"target_type": "rag", "target_ref": "marrakech-1", "verdict": "helpful", "rating": 5},
                headers={"Authorization": f"Bearer {alice_tok}"},
            )
            f2 = client.post(
                "/api/v1/feedback",
                json={"target_type": "planner", "target_ref": plan_id, "verdict": "incomplete", "rating": 3},
                headers={"Authorization": f"Bearer {bob_tok}"},
            )
            assert f1.status_code == 201 and f2.status_code == 201

            mine = client.get("/api/v1/feedback/mine", headers={"Authorization": f"Bearer {alice_tok}"})
            assert mine.status_code == 200 and len(mine.json()) == 1

            summary = client.get("/api/v1/feedback/summary")
            assert summary.status_code == 200
            data = summary.json()
            assert data["total"] == 2
            assert data["helpful_rate"] == 0.5
            assert data["average_rating"] == 4.0
            assert data["by_verdict"] == {"helpful": 1, "incomplete": 1}
            assert data["by_target"] == {"rag": {"helpful": 1}, "planner": {"incomplete": 1}}

    # When auth-service is unreachable, protected route returns 503
    down_transport = httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")))
    planner_down_auth = create_planner_app(
        ServiceSettings(auth_service_url="http://auth-service:8001", internal_service_token=INTERNAL_TOKEN),
        engine_factory=lambda: shared_planner_engine,
        auth_client_factory=lambda cfg: AuthClient(cfg.auth_service_url, cfg.internal_service_token, transport=down_transport),
    )
    with TestClient(planner_down_auth) as client:
        resp = client.post(
            "/api/v1/planner/trips",
            json={
                "destination": "Marrakech",
                "days": 2,
                "travelers": 2,
                "budget": {"budget": 3500, "travelers": 2, "days": 2, "costs": []},
            },
            headers={"Authorization": f"Bearer {'a' * 64}"},
        )
        assert resp.status_code == 503


def test_ai_rag_delegates_to_planner_and_propagates_request_id(shared_planner_engine, shared_rag_engine):
    captured: list[dict] = []
    planner_app = create_planner_app(
        ServiceSettings(auth_service_url="http://auth-service:8001"),
        engine_factory=lambda: shared_planner_engine,
    )
    with TestClient(planner_app) as planner_client:
        rag_app = create_rag_app(
            ServiceSettings(planner_ml_url="http://planner-ml-service:8003"),
            engine_factory=lambda cfg: shared_rag_engine,
            planner_client_factory=lambda cfg: PlannerClient(
                cfg.planner_ml_url,
                transport=_asgi_transport(planner_client, captured_headers=captured),
            ),
        )
        with TestClient(rag_app) as client:
            # Planning prompt delegates over HTTP to planner-ml-service and propagates X-Request-ID
            resp = client.post(
                "/api/v1/assistant/conversation",
                json={"message": "Organise un voyage de 3 jours à Marrakech pour 2 personnes avec 3000 DH"},
                headers={"X-Request-ID": "trace-e2e-42"},
            )
            assert resp.status_code == 200
            assert resp.headers["x-request-id"] == "trace-e2e-42"
            body = resp.json()
            assert body["kind"] == "planner"
            assert body["planner"]["plan"] is not None
            assert captured and captured[0]["path"] == "/api/v1/planner/conversation"
            assert captured[0]["headers"].get("x-request-id") == "trace-e2e-42"

            # "Qu'est-ce qui se passe à Marrakech ?" must NOT be hijacked as modify_trip
            passe = client.post(
                "/api/v1/assistant/conversation",
                json={"message": "Qu'est-ce qui se passe à Marrakech ?"},
            )
            assert passe.status_code == 200
            assert passe.json()["kind"] == "rag"

            # Weather / foreign city / ticket price handled safely (no crash, no hallucination)
            for q in (
                "Quel temps fait-il demain à Marrakech ?",
                "Que visiter à Paris en 2 jours ?",
                "Quel est le prix du billet d'entrée du Palais Bahia ?",
            ):
                r = client.post("/api/v1/assistant/conversation", json={"message": q})
                assert r.status_code in (200, 503)
                if r.status_code == 200:
                    payload = r.json()
                    assert payload["kind"] == "rag"
                    assert payload["rag"]["status"] != "provider_error"

            # Documentary query when Ollama is offline stays grounded without crashing
            doc = client.post(
                "/api/v1/assistant/conversation",
                json={"message": "Parle-moi de la Koutoubia à Marrakech"},
            )
            assert doc.status_code in (200, 503)
            if doc.status_code == 200:
                rag_res = doc.json()["rag"]
                assert rag_res["status"] in {"answer", "excerpt", "insufficient", "no_results", "no_evidence", "unsupported", "ambiguous"}


def _parse_schema_columns(sql_path: Path, schema: str) -> dict[str, set[str]]:
    """Extract {table: {column, ...}} from CREATE TABLE IF NOT EXISTS <schema>.<table> (...) blocks."""
    sql_text = sql_path.read_text(encoding="utf-8")
    tables: dict[str, set[str]] = {}
    pattern = re.compile(
        rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{re.escape(schema)}\.(\w+)\s*\((.*?)\);",
        re.IGNORECASE | re.DOTALL,
    )
    skip_keywords = {"PRIMARY", "UNIQUE", "FOREIGN", "CHECK", "CONSTRAINT"}
    for match in pattern.finditer(sql_text):
        table, body = match.group(1).lower(), match.group(2)
        cols: set[str] = set()
        for raw_line in body.splitlines():
            line = raw_line.split("--", 1)[0].strip().rstrip(",")
            if not line:
                continue
            first = line.split()[0]
            if first.upper() in skip_keywords:
                continue
            cols.add(first.lower())
        tables[table] = cols
    return tables


def _extract_auth_service_sql_statements() -> list[str]:
    """Extract every SQL string passed to conn.execute(...) in services/auth-service/auth_app/service.py."""
    service_path = ROOT / "services/auth-service/auth_app/service.py"
    tree = ast.parse(service_path.read_text(encoding="utf-8"), filename=str(service_path))
    constants: dict[str, str] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            constants[node.targets[0].id] = node.value.value

    def render(expr: ast.AST) -> str | None:
        if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
            return expr.value
        if isinstance(expr, ast.JoinedStr):
            parts: list[str] = []
            for part in expr.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    parts.append(part.value)
                elif isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Name):
                    if part.value.id in constants:
                        parts.append(constants[part.value.id])
                    else:
                        return None
                else:
                    return None
            return "".join(parts)
        return None

    statements: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "execute"
            and node.args
        ):
            sql = render(node.args[0])
            if sql is not None:
                statements.append(" ".join(sql.split()))
    return statements


def test_auth_service_sql_conforms_to_schema_and_grants():
    schema_path = ROOT / "database/06_app_auth.sql"
    roles_path = ROOT / "database/service_roles.sql"
    schema = _parse_schema_columns(schema_path, "app_auth")
    assert set(schema) == {"app_users", "sessions", "refresh_tokens"}

    roles_sql = " ".join(roles_path.read_text(encoding="utf-8").split())
    grant_match = re.search(
        r"GRANT\s+SELECT,\s*INSERT,\s*UPDATE,\s*DELETE\s+ON\s+TABLE\s+(.*?)\s+TO\s+svc_auth\b",
        roles_sql,
        re.IGNORECASE,
    )
    assert grant_match is not None, "svc_auth DML grant missing in database/service_roles.sql"
    granted_tables = {t.strip().lower() for t in grant_match.group(1).split(",")}
    assert {f"app_auth.{t}" for t in schema}.issubset(granted_tables)

    statements = _extract_auth_service_sql_statements()
    app_auth_statements = [s for s in statements if "app_auth." in s.lower()]
    assert len(app_auth_statements) >= 8

    sql_keywords = {
        "SET", "WHERE", "ON", "AND", "OR", "JOIN", "FROM", "VALUES", "AS", "FOR",
        "SELECT", "UPDATE", "INSERT", "INTO", "RETURNING", "IS", "NULL", "NOT", "NOW",
    }

    for sql in app_auth_statements:
        # 1. INSERT INTO app_auth.<table> (cols)
        ins = re.search(r"\bINSERT\s+INTO\s+app_auth\.(\w+)\s*\(([^)]+)\)", sql, re.IGNORECASE)
        if ins:
            table = ins.group(1).lower()
            cols = {c.strip().lower() for c in ins.group(2).split(",")}
            assert table in schema, f"Unknown table app_auth.{table} in SQL: {sql}"
            unknown = cols - schema[table]
            assert not unknown, f"Unknown INSERT columns {unknown} for app_auth.{table} in SQL: {sql}"
            ret = re.search(r"\bRETURNING\s+(.+)$", sql, re.IGNORECASE)
            if ret:
                ret_cols = {c.strip().lower() for c in ret.group(1).split(",")}
                unknown_ret = ret_cols - schema[table]
                assert not unknown_ret, f"Unknown RETURNING columns {unknown_ret} for app_auth.{table} in SQL: {sql}"

        # 2. UPDATE app_auth.<table> SET col=... WHERE ...
        upd = re.search(r"\bUPDATE\s+app_auth\.(\w+)\s+SET\s+(.*?)(?:\s+WHERE\s+(.*?))?(?:\s+RETURNING\s+(.+))?$", sql, re.IGNORECASE)
        if upd:
            table = upd.group(1).lower()
            assert table in schema, f"Unknown table app_auth.{table} in SQL: {sql}"
            set_clause, where_clause = upd.group(2), upd.group(3) or ""
            set_cols = {m.group(1).lower() for m in re.finditer(r"(\w+)\s*=", set_clause)}
            unknown_set = set_cols - schema[table]
            assert not unknown_set, f"Unknown UPDATE SET columns {unknown_set} for app_auth.{table} in SQL: {sql}"
            # Strip parenthesized subqueries before checking outer WHERE columns
            outer_where = re.sub(r"\([^)]*\)", "", where_clause)
            where_cols = {m.group(1).lower() for m in re.finditer(r"\b(\w+)\s*(?:=|!=|<>|<|>)", outer_where)}
            unknown_where = where_cols - schema[table]
            assert not unknown_where, f"Unknown UPDATE WHERE columns {unknown_where} for app_auth.{table} in SQL: {sql}"

        # 3. Aliased column references across FROM / JOIN app_auth.<table> [alias]
        aliases: dict[str, str] = {}
        for tbl_match in re.finditer(r"\b(?:FROM|JOIN)\s+app_auth\.(\w+)(?:\s+(?:AS\s+)?(\w+))?", sql, re.IGNORECASE):
            tbl = tbl_match.group(1).lower()
            assert tbl in schema, f"Unknown table app_auth.{tbl} in SQL: {sql}"
            alias = tbl_match.group(2)
            if alias and alias.upper() not in sql_keywords:
                aliases[alias.lower()] = tbl
        for ref_match in re.finditer(r"\b(\w+)\.(\w+)\b", sql):
            prefix, col = ref_match.group(1).lower(), ref_match.group(2).lower()
            if prefix == "app_auth":
                continue
            if prefix in aliases:
                tbl = aliases[prefix]
                assert col in schema[tbl], f"Unknown column {prefix}.{col} (table app_auth.{tbl}) in SQL: {sql}"

        # 4. Single-table unaliased SELECT ... FROM app_auth.<table> [WHERE ...]
        if re.match(r"^SELECT\b", sql, re.IGNORECASE) and not aliases and " JOIN " not in sql.upper():
            sel = re.match(r"^SELECT\s+(.*?)\s+FROM\s+app_auth\.(\w+)(?:\s+WHERE\s+(.*))?$", sql, re.IGNORECASE)
            assert sel is not None, f"Could not parse single-table SELECT: {sql}"
            table = sel.group(2).lower()
            sel_cols = {c.strip().lower() for c in sel.group(1).split(",")}
            unknown_sel = sel_cols - schema[table]
            assert not unknown_sel, f"Unknown SELECT columns {unknown_sel} for app_auth.{table} in SQL: {sql}"
            where_cols = {m.group(1).lower() for m in re.finditer(r"\b(\w+)\s*(?:=|!=|<>|<|>)", sel.group(3) or "")}
            unknown_w = where_cols - schema[table]
            assert not unknown_w, f"Unknown SELECT WHERE columns {unknown_w} for app_auth.{table} in SQL: {sql}"

        # 5. Subquery SELECT ... FROM app_auth.<table> WHERE ...
        for sub in re.finditer(r"\(\s*SELECT\s+(.*?)\s+FROM\s+app_auth\.(\w+)\s+WHERE\s+([^)]*)\)", sql, re.IGNORECASE):
            table = sub.group(2).lower()
            sub_cols = {c.strip().lower() for c in sub.group(1).split(",")}
            unknown_sub = sub_cols - schema[table]
            assert not unknown_sub, f"Unknown subquery SELECT columns {unknown_sub} for app_auth.{table} in SQL: {sql}"
            sub_where = {m.group(1).lower() for m in re.finditer(r"\b(\w+)\s*(?:=|!=|<>|<|>)", sub.group(3))}
            unknown_sw = sub_where - schema[table]
            assert not unknown_sw, f"Unknown subquery WHERE columns {unknown_sw} for app_auth.{table} in SQL: {sql}"


def test_auth_accounts_lifecycle_and_reuse_revocation_commit():
    """Verify Accounts executes valid 06_app_auth.sql queries and commits revocation on refresh reuse."""
    users: dict[str, dict] = {}
    sessions: dict[str, dict] = {}
    refresh_tokens: dict[bytes, dict] = {}
    tx_state = {"commits": 0, "rollbacks": 0}

    class FakeTxConn:
        def __init__(self):
            self._snapshot = None

        @contextmanager
        def transaction(self):
            snap = (
                {k: dict(v) for k, v in users.items()},
                {k: dict(v) for k, v in sessions.items()},
                {k: dict(v) for k, v in refresh_tokens.items()},
            )
            try:
                yield self
                tx_state["commits"] += 1
            except Exception:
                users.clear()
                users.update(snap[0])
                sessions.clear()
                sessions.update(snap[1])
                refresh_tokens.clear()
                refresh_tokens.update(snap[2])
                tx_state["rollbacks"] += 1
                raise

        def execute(self, sql: str, params=()):
            q = " ".join(sql.split())
            now = datetime.now(timezone.utc)
            if q.startswith("INSERT INTO app_auth.app_users"):
                uid, name, email, pw_hash = params
                rec = {
                    "id": uid,
                    "display_name": name,
                    "email": email,
                    "password_hash": pw_hash,
                    "active": True,
                    "created_at": now,
                    "updated_at": now,
                }
                users[email] = rec
                return FakeResult([{k: v for k, v in rec.items() if k != "password_hash"}])
            if q == "SELECT id, password_hash, active FROM app_auth.app_users WHERE email=%s":
                rec = users.get(params[0])
                return FakeResult(
                    [{"id": rec["id"], "password_hash": rec["password_hash"], "active": rec["active"]}]
                    if rec
                    else []
                )
            if q.startswith("INSERT INTO app_auth.sessions (id, user_id, access_hash, access_expires_at, expires_at)"):
                sid, uid, access_hash, access_exp, exp = params
                sessions[str(sid)] = {
                    "id": sid,
                    "user_id": uid,
                    "access_hash": access_hash,
                    "access_expires_at": access_exp,
                    "expires_at": exp,
                    "revoked_at": None,
                }
                return FakeResult([])
            if q.startswith("UPDATE app_auth.sessions SET access_hash=%s, access_expires_at=%s WHERE id=%s"):
                access_hash, access_exp, sid = params
                sessions[str(sid)]["access_hash"] = access_hash
                sessions[str(sid)]["access_expires_at"] = access_exp
                return FakeResult([])
            if q.startswith("INSERT INTO app_auth.refresh_tokens (token_hash, session_id)"):
                tok_hash, sid = params
                refresh_tokens[tok_hash] = {"token_hash": tok_hash, "session_id": sid, "used_at": None}
                return FakeResult([])
            if "FROM app_auth.sessions s JOIN app_auth.app_users u" in q:
                (access_hash,) = params
                for s in sessions.values():
                    u = next((x for x in users.values() if x["id"] == s["user_id"]), None)
                    if (
                        u
                        and s["access_hash"] == access_hash
                        and s["revoked_at"] is None
                        and u["active"]
                        and s["expires_at"] > now
                        and s["access_expires_at"] > now
                    ):
                        return FakeResult([{k: v for k, v in u.items() if k != "password_hash"}])
                return FakeResult([])
            if "FROM app_auth.refresh_tokens r JOIN app_auth.sessions s" in q:
                (tok_hash,) = params
                r = refresh_tokens.get(tok_hash)
                if not r:
                    return FakeResult([])
                s = sessions[str(r["session_id"])]
                u = next(x for x in users.values() if x["id"] == s["user_id"])
                return FakeResult([
                    {
                        "token_hash": r["token_hash"],
                        "used_at": r["used_at"],
                        "session_id": s["id"],
                        "user_id": s["user_id"],
                        "revoked_at": s["revoked_at"],
                        "session_expires": s["expires_at"],
                        "active": u["active"],
                    }
                ])
            if q == "UPDATE app_auth.sessions SET revoked_at=now() WHERE id=%s AND revoked_at IS NULL":
                (sid,) = params
                s = sessions.get(str(sid))
                if s and s["revoked_at"] is None:
                    s["revoked_at"] = now
                return FakeResult([])
            if q == "UPDATE app_auth.refresh_tokens SET used_at=now() WHERE token_hash=%s":
                refresh_tokens[params[0]]["used_at"] = now
                return FakeResult([])
            if q.startswith("UPDATE app_auth.sessions SET revoked_at=now() WHERE id = (SELECT session_id FROM app_auth.refresh_tokens WHERE token_hash=%s)"):
                r = refresh_tokens.get(params[0])
                if r:
                    sessions[str(r["session_id"])]["revoked_at"] = now
                return FakeResult([])
            raise AssertionError(f"Unexpected SQL from Accounts: {q}")

    class FakeAuthPool:
        @contextmanager
        def connection(self, timeout=None):
            yield FakeTxConn()

    accounts = Accounts()
    accounts.pool = FakeAuthPool()

    reg = accounts.register("Alice", "alice@example.com", "StrongPassword123!")
    assert reg["email"] == "alice@example.com"

    tokens = accounts.login("alice@example.com", "StrongPassword123!")
    assert accounts.profile(tokens["access_token"])["email"] == "alice@example.com"

    rotated = accounts.refresh(tokens["refresh_token"])
    assert rotated["access_token"] != tokens["access_token"]
    assert accounts.profile(rotated["access_token"])["email"] == "alice@example.com"

    # Reusing the already-consumed refresh token must fail AND commit session revocation
    with pytest.raises(AuthFailure) as exc:
        accounts.refresh(tokens["refresh_token"])
    assert exc.value.status == 401
    assert tx_state["rollbacks"] == 0
    assert all(s["revoked_at"] is not None for s in sessions.values())
    with pytest.raises(AuthFailure) as exc2:
        accounts.profile(rotated["access_token"])
    assert exc2.value.status == 401

    # Fresh session logout revokes session
    tokens2 = accounts.login("alice@example.com", "StrongPassword123!")
    assert accounts.profile(tokens2["access_token"])["email"] == "alice@example.com"
    accounts.logout(tokens2["refresh_token"])
    assert sessions[str(refresh_tokens[auth_digest(tokens2["refresh_token"])]["session_id"])]["revoked_at"] is not None


def test_intercity_corridor_and_two_city_extraction():
    from planner_app.trip_planner import TripRequest, generate as generate_trip
    from rag_app.conversation import extract_trip_state, looks_like_planning

    # 1. Two-city extraction respects text order in FR / EN / AR
    fr_state = extract_trip_state("Je suis à Casablanca et je veux partir à Rabat pour 2 jours", {})
    assert fr_state["origin"] == "Casablanca"
    assert fr_state["destination"] == "Rabat"
    assert fr_state["days"] == 2
    assert looks_like_planning("Je suis à Casablanca et je veux partir à Rabat", fr_state, None) is True

    rev_state = extract_trip_state("Je suis à Rabat et je veux partir à Casablanca", {})
    assert rev_state["origin"] == "Rabat"
    assert rev_state["destination"] == "Casablanca"

    en_state = extract_trip_state("From Marrakech to Essaouira for 3 days, 2 travelers, 3000 MAD", {})
    assert en_state["origin"] == "Marrakech"
    assert en_state["destination"] == "Essaouira"

    ar_state = extract_trip_state("أنا في الدار البيضاء وأريد السفر إلى الرباط", {})
    assert ar_state["origin"] == "Casablanca"
    assert ar_state["destination"] == "Rabat"

    # 2. Corridor planning generates monotone en-route stops + destination visits
    engine = PlannerEngine()
    req = TripRequest(
        origin="Casablanca",
        destination="Rabat",
        days=2,
        travelers=2,
        pace="balanced",
        mobility="reduced_mobility",
        budget={"budget": 3000, "travelers": 2, "days": 2, "prefer_free": True, "costs": []},
    )
    plan = generate_trip(engine, req)
    assert plan.route_summary is not None
    assert plan.route_summary["origin"] == "Casablanca"
    assert plan.route_summary["destination"] == "Rabat"
    assert plan.route_summary["en_route_stops"] >= 1

    en_route = [v for v in plan.days[0].visits if v.segment == "en_route"]
    assert len(en_route) == plan.route_summary["en_route_stops"]
    assert all(v.city not in {"Casablanca", "Rabat"} for v in en_route)
    assert all(v.time_slot in {"morning", "midday", "afternoon"} for d in plan.days for v in d.visits)
    dest_visits = [v for d in plan.days for v in d.visits if v.segment == "destination"]
    assert len(dest_visits) >= 1
    assert all(v.city == "Rabat" for v in dest_visits)
    assert plan.methodology["ordering"] == "angular_day_clustering_tsp_2opt"
