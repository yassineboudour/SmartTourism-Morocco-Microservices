# Architecture & Dossier Technique — SmartTourism Morocco V2 (Microservices)

## 1. Justification de la stack

- **Backend : FastAPI (Python 3.13)** — typage strict Pydantic v2, génération OpenAPI automatique, performances asynchrones adaptées à l'orchestration HTTP inter-services, et écosystème natif Data/ML/RAG (`numpy`, `pandas`, `sentence-transformers`).
- **Interface : React Native (Expo)** — application mobile multiplateforme (iOS/Android), carte interactive, géolocalisation, stockage sécurisé (`SecureStore`), cache hors ligne (`AsyncStorage`), FR/EN/AR avec RTL et mode sombre WCAG AA.
- **API Gateway : Caddy 2** — routage simple `/api/v1/*`, limite de corps (`16 Ko`), en-têtes de sécurité, HTTPS automatique (TLS 1.2/1.3) en production (`gateway/Caddyfile.prod`).
- **Base de données : PostgreSQL 16 + PostGIS + pgvector** — requêtes géospatiales exactes, recherche vectorielle cosinus et schémas cloisonnés (`public`, `rag`, `app_auth`, `app_travel`, `app_feedback`).

## 2. Découpage en microservices

| Service | Port interne | Responsabilités | Dépendances lourdes | Rôle PostgreSQL |
|---|---:|---|---|---|
| `gateway` | `8000` (dev) / `443` (prod) | Point d'entrée unique, routage, TLS, blocage `/internal/*` et `/metrics` | Aucune | Aucun |
| `auth-service` | `8001` | Inscription, connexion (Argon2id), rotation/révocation tokens, `POST /internal/verify` | Aucune (léger) | `svc_auth` (`app_auth.*`) |
| `catalogue-service` | `8002` | Lieux (2 952), carte PostGIS, annuaires historiques anonymisés, santé agrégée | Aucune (léger) | `svc_catalogue` (`public.*` RO, colonnes guides restreintes) |
| `planner-ml-service` | `8003` | Moteur ML `v1.2.0`, budget MAD transparent, itinéraires, voyages sauvegardés, **historique & feedback** | `numpy`, `pandas` | `svc_planner_ml` (`app_travel.*`, `app_feedback.*`) |
| `ai-rag-service` | `8004` | RAG sourcé FR/EN/AR/Darija, repli extractif sans Ollama, orchestration vers `planner-ml-service` | PyTorch CPU + MiniLM | `svc_ai_rag` (`rag.*` RO) |

**Communication inter-services :**
- `planner-ml-service` vérifie les jetons Bearer auprès de `auth-service` via `POST /internal/verify` (`shared/auth_client.py`) avec `X-Internal-Service-Token` et propagation de `X-Request-ID`.
- `ai-rag-service` délègue les tours de planification de voyage en HTTP (`POST /api/v1/planner/conversation`) à `planner-ml-service` avec propagation de `X-Request-ID`.
- En cas de panne d'un service amont, le service appelant renvoie un `503` propre (ou bascule en repli extractif lorsqu'Ollama est indisponible).

## 3. Mapping des 9 exigences communes

1. **Données** : OpenStreetMap (ODbL), `data.gov.ma`, Wikipédia/Wikidata (CC BY-SA / CC0). **Aucun fichier nominatif de guides** n'est présent dans ce dépôt (contrôlé par `dev/check_guides.py`). Source canonique vérifiée par `pipelines/sync_canonical_catalog.py --check`. Limites : `91,6 %` de descriptions catalogue génériques hors des sites documentés ; 141 lieux hors territoire marocain (Ceuta/Melilla) et 10 entrées de spam commercial exclus du classement ML.
2. **Composant intelligent (comparaison avec solution simple)** :
   - **ML (`v1.2.0`)** : moteur hybride pondéré (`0.70` catégorie / `0.30` proximité + couche documentaire `0.15` + déduplication spatiale) comparé aux baselines `category_only` et `category_geographic` dans `ml/evaluate.py` et `ml/reports/`.
   - **RAG** : recherche sémantique MiniLM (`pgvector`) + génération contrainte Ollama comparée au repli lexical et aux alias exacts prudents (citations vérifiées par allowlist d'hôtes, zéro URL inventée).
3. **Backend et API** : validation stricte Pydantic v2, rejet `\x00` (`422`), limite de corps `16 Ko` (`413`), rate-limiting (`429`), contrat OpenAPI/Swagger par service (désactivable en prod via `TOURISM_ENABLE_DOCS=0`).
4. **Interface** : app React Native (Expo) conservant le contrat `/api/v1/*`, enrichie des boutons 👍/👎 de validation sur l'assistant et le planificateur, et d'un écran **`Historique & retours`** (`mobile/app/history.tsx`).
5. **Base de données** : utilisateurs (`app_auth.*`), voyages sauvegardés (`app_travel.saved_plans`), **historique d'interactions** (`app_feedback.interaction_history`) et **retours de validation** (`app_feedback.validation_feedback`) ajoutés dans la migration `database/10_history_and_feedback.sql`.
6. **Sécurité** : Argon2id, tokens opaques SHA-256 à rotation verrouillée, anti-IDOR, rôles PostgreSQL dédiés par microservice (`database/service_roles.sql`), `X-Internal-Service-Token`, headers HTTP stricts, conteneurs non-root `read_only: true` en prod, HTTPS TLS 1.2/1.3 via Caddy.
7. **Évaluation** : métriques reproductibles ML (`ml/validate_release.py`, `ml/evaluate.py`), qualité documentaire RAG (`rag/reports/documentary_quality_report.json`), **et** endpoint d'agrégation des retours réels `GET /api/v1/feedback/summary` (`total`, `helpful_rate`, `average_rating`, répartition par module et verdict).
8. **Déploiement** : `docker-compose.yml` (dev), `docker-compose.prod.yml` (prod HTTPS durci), `.env.example` documenté, réseau interne isolé et volumes persistants.
9. **Maintenance** : CI GitHub Actions (`.github/workflows/ci.yml`), manifeste versionné `ml/release.json` (`v1.2.0`), checksums `database/migrations.sha256` (10 migrations), logs JSON corrélés par `X-Request-ID`, endpoints `/live`, `/ready` et `/metrics`.

## 4. Limites connues et honnêteté méthodologique

- Le moteur ML reste un **classement heuristique déterministe** (aucun historique de clics/réservations réels n'étant disponible pour entraîner un modèle supervisé).
- Les tests automatisés de contrat inter-services s'exécutent via `httpx.ASGITransport` en CI/local ; la recette complète avec PostgreSQL/Docker/Ollama et sur téléphone physique nécessite Docker Desktop actif et Node.js 22+.
- Un déploiement public nécessite un nom de domaine valide (`TOURISM_DOMAIN`), les mots de passe des 4 rôles SQL (`database/service_roles.sql`) et un jeton `INTERNAL_SERVICE_TOKEN` fort.
