"""In-process ASGI contract tests covering all 4 SmartTourism Morocco microservices."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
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
from auth_app.service import AuthFailure  # noqa: E402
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
