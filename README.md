# SmartTourism Morocco V2 — Architecture Microservices

Version **indépendante** orientée **microservices** de SmartTourism Morocco : **4 microservices FastAPI**, un **API Gateway Caddy 2**, **PostgreSQL 16 + PostGIS + pgvector**, **Ollama** (optionnel) et l'application mobile **React Native (Expo)**.

## Architecture

```text
React Native (Expo)
        │  HTTP / HTTPS (/api/v1/*)
        ▼
  API Gateway (Caddy 2 — :8000)
   ├── /api/v1/auth/*            ──► auth-service (:8001)        [app_auth]
   ├── /api/v1/places*, /travel* ──► catalogue-service (:8002)   [public RO]
   ├── /api/v1/recommendations*  ──► planner-ml-service (:8003)  [app_travel, app_feedback]
   │   /api/v1/planner/*
   │   /api/v1/history*, /feedback*
   └── /api/v1/assistant/*       ──► ai-rag-service (:8004)      [rag RO + Ollama]
                                       └─ HTTP POST ──► planner-ml-service (tours de voyage)
```

- **Images légères isolées :** seuls `ai-rag-service` embarquent PyTorch (CPU-only) et `sentence-transformers` (MiniLM). `auth-service`, `catalogue-service` et `planner-ml-service` restent légers et indépendants.
- **Moindres privilèges PostgreSQL :** 4 rôles dédiés (`svc_auth`, `svc_catalogue`, `svc_planner_ml`, `svc_ai_rag`) dans [`database/service_roles.sql`](database/service_roles.sql).
- **Historique & retours de validation :** migration [`database/10_history_and_feedback.sql`](database/10_history_and_feedback.sql) (`app_feedback.interaction_history` et `app_feedback.validation_feedback`) + boutons 👍/👎 et écran `Historique & retours` dans l'application mobile.
- **Observabilité distribuée :** `X-Request-ID` généré et propagé inter-services, logs JSON structurés sans PII, endpoints `/live`, `/ready` et `/metrics` (protégés par jeton/loopback).

## Démarrage rapide (Docker Compose)

```bash
cp .env.example .env
# Renseigner POSTGRES_PASSWORD dans .env
docker compose up -d --build
# Optionnel avec Ollama conteneurisé :
# docker compose --profile llm up -d --build
```

Points d'entrée :
- API Gateway : `http://127.0.0.1:8000/api/v1/health`
- Catalogue : `http://127.0.0.1:8000/api/v1/places?city=Marrakech`
- Statistiques de validation : `http://127.0.0.1:8000/api/v1/feedback/summary`

## Documentation complète

Voir [`docs/MICROSERVICES_ARCHITECTURE.md`](docs/MICROSERVICES_ARCHITECTURE.md) pour la justification des choix techniques, le mapping des exigences académiques, les comparaisons solution simple vs intelligente (ML et RAG), la sécurité, les tests et le guide de démonstration.
