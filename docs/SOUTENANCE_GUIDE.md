# Guide de Soutenance & Préparation Jury — SmartTourism Morocco V2

> **Note de version & honnêteté méthodologique** : ce document prépare la soutenance académique de **SmartTourism Morocco V2** (architecture microservices indépendante du dépôt PFA monolithique). Tous les chemins, endpoints, rôles SQL, métriques et statuts ci-dessous reflètent des **exécutions réelles vérifiées** : stack Docker Compose live (6/6 conteneurs `Up`/`healthy`, PostgreSQL 16.4 + PostGIS 3.4.3 + `pgvector 0.8.7`, `3 061` passages indexés, retrieval hybride Koutoubia `place_id=59`, corridor `Casablanca → Rabat` + météo Open-Meteo live, E2E **`24/24 PASS`**), validation mobile locale sous Node `v22.24.0` (`fnm`, **`78/78 PASS`**, export Android Hermes `3 MB`), et CI GitHub Actions (Runs #3 & #4 **3/3 VERT**, Run post-release vérifié ci-dessous). Les limites optionnelles restantes sont explicitement assumées (Ollama hors ligne → mode extractif, `OSRM_BASE_URL` optionnel non configuré → repli Haversine, `0` guide chargé dans la base de test, test visuel interactif sur smartphone/émulateur).

---

## 1. Positionnement en une phrase

SmartTourism Morocco V2 refond le système touristique marocain en une **architecture microservices modulaire** (4 services FastAPI indépendants, API Gateway Caddy 2, PostgreSQL 16 + PostGIS + pgvector, application mobile React Native / Expo) combinant un **recommandeur hybride déterministe versionné (`v1.2.0`)**, un **planificateur budgétaire transparent en MAD** et un **assistant RAG sourcé multilingue** (FR/EN/AR/Darija) avec repli extractif sans LLM.

---

## 2. Matrice des 9 exigences du professeur

| # | Exigence | Preuves concrètes (fichiers & endpoints) | Limites honnêtes & points d'attention |
|---|---|---|---|
| **1** | **Données** | Sources autorisées : OpenStreetMap (ODbL), `data.gov.ma`, Wikipédia/Wikidata (CC BY-SA / CC0). Catalogue canonique vérifié par `pipelines/sync_canonical_catalog.py --check` (`2 952` lieux, `0` divergence). Données OSM factuelles extraites via `rag/data/processed/national_osm_tags.json`. **Zéro PII nominative de guides** dans le dépôt, vérifié par `dev/check_guides.py` (`PASS`, exit 0 — noms bloqués, empreintes d'objets historiques, détection d'en-têtes CSV/TSV nominatifs). | Sur les `2 811` lieux hors Ceuta/Melilla (`rag/reports/documentary_quality_report.json`), `2 617` descriptions (`93,10 %`) sont `generated_factual`, `115` (`4,09 %`) sont de confiance (dont `21` monuments majeurs dans `trusted_landmarks_corpus.json`). `141` lieux hors territoire marocain (Ceuta/Melilla) et `10` entrées commerciales sont exclus du classement ML (`2 801` éligibles, puis `2 788` affichables après filtrage de `13` noms numériques). `32` lieux sans commune assignée (`2 920/2 952`). |
| **2** | **Composant intelligent** | **Recommandeur hybride `v1.2.0`** (`ml/src/hybrid_recommender.py`, `ml/release.json`) : pondération `0.70` catégorie / `0.30` proximité + couche documentaire + déduplication spatiale + hook de re-ranking feedback (`feedback_ranker.py`), comparé aux baselines simples via `ml/evaluate.py` aligné (`eligible_catalog_size = 2 801`). **Planificateur enrichi** : corridor inter-villes (`Casablanca → Rabat`, `84.72 km`, `2` arrêts en route), météo **Open-Meteo** live (`partly_cloudy`, `7.6..16.7 °C`), routage **OSRM** optionnel (`OSRM_BASE_URL`). **RAG hybride lexique + vecteur** (`services/ai-rag-service/rag_app/rag_service.py`, `29` tests `test_hybrid_retrieval.py`, `pgvector 0.8.7` + MiniLM, `3 061` passages) : Koutoubia retourne désormais **`place_id=59` (`Koutoubia Gardens`, score `0.95`)** en live au lieu de `place_id=21`. | Le moteur ML est une **heuristique déterministe** (non entraînée par apprentissage supervisé). Ollama est optionnel (`--profile llm`) → repli extractif (`generation_mode: "extractive"`, `limitations: ["llm_unavailable"]`). `OSRM_BASE_URL` est désactivé par défaut (repli transparent Haversine). |
| **3** | **Backend & API** | 4 APIs FastAPI (Python 3.13) avec validation stricte Pydantic v2 (`extra="forbid"`, rejet caractère NUL `\x00` -> `422`), limite de corps HTTP `16 Ko` (`BodyLimit` -> `413`), rate-limiting par IP/route (`429`, `Retry-After: 60`), en-têtes de sécurité (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` sur routes sensibles), gestion d'erreurs `422`/`503`/`500` sans fuite de stacktrace (`shared/http_hardening.py`). Documentation OpenAPI `/docs` activable en dev (`TOURISM_ENABLE_DOCS=1`) et désactivée en prod (`0`). | Les tests de contrat inter-services `tests/test_microservices_contracts.py` utilisent `httpx.ASGITransport` (et non un réseau Docker réel). En prod, les schémas OpenAPI sont bloqués au niveau de Caddy (`gateway/Caddyfile.prod`). |
| **4** | **Interface mobile** | Application **React Native (Expo 58, React 19, TypeScript 6)** (`mobile/`), refonte **UI/UX ProMax + Antigravity** (skills globaux `ui-ux-pro-max`, `antigravity-design-expert`), contrastes WCAG AA `>= 4.5:1` vérifiés (dont `routeBannerMeta` -> `colors.brandMarkIcon`), `useReducedMotion` + animations natives, bandeau météo, cache voyage hors-ligne (`AsyncStorage` via `tripSession.ts`), sélecteur **`MAD / EUR / USD`** indicatif (Frankfurter + fallback honnête), FR/EN/AR, RTL, mode sombre, boutons 👍/👎 et écran Historique (`mobile/app/history.tsx`). Sources vidéo de démo (`2m30s`) dans `demo-video/`. **Local (Node `v22.24.0` via `fnm`) : `typecheck` OK, `npm test` `78/78 PASS`, export Android OK (`1 263` modules, bundle Hermes `3 MB`, `28` assets).** | Le test interactif visuel sur émulateur ou téléphone physique connecté au gateway reste à jouer pour la démo live (Node `v20.19.6` global contourné proprement via `fnm` `v22.24.0`). |
| **5** | **Base de données** | **PostgreSQL 16.4 + PostGIS 3.4.3 + pgvector 0.8.7** (`database/Dockerfile.pgvector`), 10 migrations SQL versionnées et vérifiées par SHA-256 (`database/01_schema.sql` à `database/10_history_and_feedback.sql`, `database/migrations.sha256` : **10/10 OK** contre les blobs LF de l'index Git) — **appliquées en live sans erreur**. `2 952` lieux canoniques importés (`pipelines/import_morocco_national.py`), `3 061` passages vectoriels indexés dans `rag.semantic_passages`, `database/check_pgvector.sql` **PASS**. Endpoints `POST/GET/DELETE /api/v1/history*`, `POST /api/v1/feedback`, `GET /api/v1/feedback/mine`, `GET /api/v1/feedback/summary` (`services/planner-ml-service/planner_app/feedback_routes.py`). **Persistance vérifiée après `docker compose restart auth-service planner-ml-service`.** | Une discordance entre `database/06_app_auth.sql` et `services/auth-service/auth_app/service.py` (`access_hash`, sans `updated_at`, `refresh_tokens` sans `id`/`expires_at`) a été corrigée sans altérer les migrations immuables (`a500d4d`) puis validée en live sur PostgreSQL 16.4. L'annuaire nominatif de guides n'a pas été chargé dans cette base de test (`total=0`). |
| **6** | **Sécurité** | Hachage **Argon2id** (`time_cost=3`, `memory_cost=65536`, `parallelism=2`, `HASH_SLOTS=2`), tokens opaques 256 bits stockés en SHA-256 avec rotation verrouillée `FOR UPDATE` et révocation de session en cas de réutilisation (`services/auth-service/auth_app/service.py`). **Anti-IDOR** : chaque lecture/suppression de voyage (`app_travel.saved_plans`) ou d'historique (`app_feedback.interaction_history`) filtre par `AND user_id=%s` (`404` sinon). Jeton inter-services `X-Internal-Service-Token` vérifié en temps constant (`hmac.compare_digest`) sur `POST /internal/verify` (`shared/auth_client.py`). **4 rôles PG moindres privilèges** (`database/service_roles.sql`) : `svc_auth`, `svc_catalogue` (colonnes guides sans nom/prénom), `svc_planner_ml`, `svc_ai_rag`. **Prod durcie** (`docker-compose.prod.yml`, `gateway/Caddyfile.prod`) : TLS 1.2/1.3, HSTS, `read_only: true`, `cap_drop: ["ALL"]`, `no-new-privileges`, blocage externe `/internal/*`, `/metrics`, `/docs*`. | `X-Internal-Service-Token` est obligatoire en prod (`:?Set INTERNAL_SERVICE_TOKEN in prod`) mais facultatif en dev. Les annuaires de guides restent anonymisés par défaut (`TOURISM_PUBLISH_GUIDE_NAMES=0`). Les rate-limiters sont en mémoire par processus (adaptés à 1 réplica ; nécessiteraient Redis en multi-réplicas). |
| **7** | **Évaluation** | Protocole ML reproductible (`ml/validate_release.py`, `ml/evaluate.py`, `ml/release.json`), jeu d'évaluation RAG trilingue (`rag/data/evaluation/atelier16_v1.json` : 20 scénarios FR/EN/AR, 60 questions, 10 dev / 10 test), audit documentaire (`rag/reports/documentary_quality_report.json`). Observabilité distribuée (`X-Request-ID` propagé, logs JSON sans PII, `/metrics` par route). Agrégation des retours réels via `GET /api/v1/feedback/summary`. Rapport complet dans `docs/EVALUATION_AND_BENCHMARK.md`. | **Métriques exactes en §6.** `ml/evaluate.py` est reproductible hors `runtime_ms`. Seuls `ml/tests` (`21 passed`) et `rag/tests/test_observations.py` + `test_semantic.py` (`8 passed`) ont pu tourner localement (les 4 autres fichiers `rag/tests/` et `tests/test_microservices_contracts.py` requièrent `psycopg`, absent du Python global). Aucune métrique LLM `MRR`/`NDCG` n'est revendiquée. |
| **8** | **Déploiement** | Stack **Docker Compose** (`docker-compose.yml` dev `:8000` / PG `:5433` loopback, `docker-compose.prod.yml` prod HTTPS `80`/`443` / `HF_HUB_OFFLINE=1`), profil optionnel `--profile llm` (`ollama/ollama:0.6.5`), `.env.example`, script E2E stdlib `dev/demo_e2e.py` (23 étapes). **Validé en LIVE** : 6/6 conteneurs `Up`/`healthy` après correction de `ROOT` dynamique dans 3 services (`97c5898`), **`23/23 PASS`** (`3 606,2 ms` cumulés avec `pgvector` chaud), persistance vérifiée après redémarrage. **Job CI `docker` : PASS.** | Le volume PostgreSQL démarre vide tant que les migrations `01..10`, `service_roles.sql`, `import_morocco_national.py` et `index_semantic_corpus.py` n'ont pas été exécutés (non montés en `initdb.d`). Le profil `ollama` optionnel n'a pas été lancé localement. |
| **9** | **Maintenance** | Pipeline **GitHub Actions** (`.github/workflows/ci.yml`) en 3 jobs (`python-microservices`, `mobile`, `docker`). Manifeste versionné `ml/release.json` (`v1.2.0`, empreintes SHA-256 du code et des données). Checksums `database/migrations.sha256` (10 migrations). Sondes `/live`, `/ready` (agrégée sur `/api/v1/health`) et `/metrics` (vérifié live sur `planner-ml-service` : `0` erreur 5xx). | **CI GitHub Actions** : après correction des guillemets ligne 21 (`a500d4d`), du test mobile Windows (`7aeea7f`) et de la résolution `ROOT` conteneur (`97c5898`), les Runs **#3 (`52734452376`)** et **#4 (`52747307793`)** sont **3/3 `success`**. En Python global Windows, `psycopg` reste absent (5 tests non collectables hors conteneur/CI). |

---

## 3. Architecture & flux clés

### 3.1 Vue globale microservices

```mermaid
flowchart LR
    Mobile["App Mobile React Native (Expo)"] -->|"HTTP/HTTPS /api/v1/*"| Gateway["API Gateway Caddy 2 (:8000 dev / :443 prod)"]

    Gateway -->|"/api/v1/auth/*"| Auth["auth-service (:8001)"]
    Gateway -->|"/api/v1/places*, /travel*, /health"| Cat["catalogue-service (:8002)"]
    Gateway -->|"/api/v1/recommendations*, /planner*, /history*, /feedback*"| Planner["planner-ml-service (:8003)"]
    Gateway -->|"/api/v1/assistant*"| Rag["ai-rag-service (:8004)"]

    Planner -->|"POST /internal/verify (X-Internal-Service-Token + X-Request-ID)"| Auth
    Rag -->|"POST /api/v1/planner/conversation (X-Request-ID)"| Planner
    Rag -.->|"LLM optionnel (--profile llm)"| Ollama["Ollama (:11434)"]

    Auth -->|"svc_auth (app_auth.*)"| PG["PostgreSQL 16 + PostGIS + pgvector"]
    Cat -->|"svc_catalogue (public.* RO, guides anonymisés)"| PG
    Planner -->|"svc_planner_ml (app_travel.*, app_feedback.*, public RO)"| PG
    Rag -->|"svc_ai_rag (rag.*, public RO)"| PG
```

### 3.2 Points techniques à souligner à l'oral

- **Isolation des dépendances lourdes** : seul `ai-rag-service` embarque PyTorch CPU et `sentence-transformers` (MiniLM, `mem_limit: 2g`). `auth-service` (`384m`), `catalogue-service` (`512m`) et `planner-ml-service` (`768m`) restent légers et indépendants.
- **Cloisonnement des données** : un seul cluster PostgreSQL 16 (`smarttourism-postgis-pgvector:16-3.4-0.8.7`) mais **5 schémas** et **4 rôles SQL moindres privilèges** (`database/service_roles.sql`) — si `catalogue-service` est compromis, il ne peut ni lire `app_auth.app_users`, ni lire `last_name`/`first_name` de `public.government_tourist_guides`, ni écrire dans aucune table.
- **Traçabilité distribuée** : tout appel entrant reçoit ou conserve un `X-Request-ID` validé (`^[A-Za-z0-9._-]{1,64}$`), propagé par `shared/auth_client.py` et `PlannerClient` (`ai-rag-service`), renvoyé dans la réponse HTTP et journalisé en JSON structuré sans PII.
- **Protection de charge IA** : `ai-rag-service` applique un sémaphore `asyncio.Semaphore(1)` sur `/chat` (timeout `0,2 s` -> `503` avec `Retry-After: 3`) pour éviter de saturer le CPU.

### 3.3 Séquence d'authentification et action protégée (anti-IDOR)

```mermaid
sequenceDiagram
    participant M as "Mobile (Expo)"
    participant G as "Gateway (Caddy 2)"
    participant P as "planner-ml-service"
    participant A as "auth-service"
    participant DB as "PostgreSQL 16"

    M->>G: POST /api/v1/feedback (Bearer token)
    G->>P: Proxy /api/v1/feedback (X-Request-ID)
    P->>A: POST /internal/verify (X-Internal-Service-Token + Bearer)
    A->>DB: SELECT session et user (role svc_auth)
    DB-->>A: Profil actif ou 401
    A-->>P: 200 Profile (user_id)
    P->>DB: INSERT app_feedback.validation_feedback (role svc_planner_ml)
    DB-->>P: 201 FeedbackItem
    P-->>G: 201 + X-Request-ID
    G-->>M: 201 FeedbackItem
```

---

## 4. Plan de présentation (12–15 minutes)

| Temps | Slide | Message clé | Preuves à montrer / citer |
|---|---|---|---|
| **0:00–1:30** | 1. Problématique & périmètre V2 | Passer d'un prototype touristique monolithique à une plateforme V2 **sécurisée, maintenable et observable**, indépendante du PFA. | Périmètre V2 : `2 952` lieux, 4 microservices, 10 migrations, mobile Expo FR/EN/AR. |
| **1:30–3:00** | 2. Données, qualité & gouvernance | Sources ouvertes et autorisées ; zéro donnée personnelle de guides exposée ; limites documentées. | `pipelines/sync_canonical_catalog.py --check`, `dev/check_guides.py`, `2 617/2 811` (`93,10 %`) `generated_factual`, exclusion Ceuta/Melilla (`141`) et spam (`10`). |
| **3:00–5:00** | 3. Architecture microservices | Découpage motivé par les dépendances (PyTorch isolé), la sécurité (4 rôles PG) et la résilience (`503` propres / repli extractif). | Diagramme Mermaid §3.1, `gateway/Caddyfile`, `gateway/Caddyfile.prod`, `database/service_roles.sql`. |
| **5:00–7:00** | 4. Composant intelligent (ML + RAG) | Recommandeur hybride `v1.2.0` **justifié face aux baselines simples** (−92,7 % distance vs baseline, +55,3 % diversité Simpson avec diversification) + RAG sourcé multilingue. | Tableau comparatif ML/RAG §6, `ml/release.json`, `rag/data/evaluation/atelier16_v1.json`. |
| **7:00–9:30** | 5. Démonstration guidée (live ou Plan B) | Montrer le parcours complet : santé, auth + anti-IDOR, catalogue anonymisé, itinéraire/budget, RAG, historique & 👍/👎. | `dev/demo_e2e.py` (23 étapes) + app Expo (FR/EN/AR, RTL, mode sombre) ; voir §5. |
| **9:30–11:00** | 6. Base de données & sécurité | Argon2id, rotation de tokens, anti-IDOR, `X-Internal-Service-Token`, cloisonnement SQL, TLS/HSTS en prod. | `database/10_history_and_feedback.sql`, `shared/auth_client.py`, `shared/http_hardening.py`, `docker-compose.prod.yml`. |
| **11:00–12:30** | 7. Évaluation, observabilité & limites | Qualité mesurée, latences suivies par `X-Request-ID`/`/metrics`, analyse honnête des erreurs et distinction strictement assumée simulé vs live. | `docs/EVALUATION_AND_BENCHMARK.md`, `/api/v1/feedback/summary`, §6. |
| **12:30–14:00** | 8. Déploiement, CI & conclusion | Reproductibilité Compose dev/prod, stack live validée (`23/23 PASS`), CI **3/3 `success`** (Runs #3 & #4), versioning `v1.2.0`. | `.github/workflows/ci.yml`, `database/migrations.sha256`, bilan des 9 exigences §2. |

*(Prévoir 1 minute de marge avant la session Q&R de 5–10 minutes.)*

---

## 5. Scénario de démonstration pas à pas

> **Statut d'exécution réelle** : **VALIDÉ EN LIVE (`2027-01-01`)** — stack Docker Compose `6/6` conteneurs `Up`/`healthy`, `10` migrations SQL + `4` rôles `svc_*`, `2 952` lieux, `3 061` passages vectoriels dans `rag.semantic_passages`, et `dev/demo_e2e.py --check-persistence --timeout 60` → **`24 PASS, 0 FAIL, 0 SKIP` (`4 569,8 ms` cumulés)** dont `planner.corridor` (`Casablanca → Rabat`, `84.72 km`, `en_route_stops=2`, météo Open-Meteo live `partly_cloudy 7.6..16.7°C`) et `rag.documentary` (`status=excerpt`, `top_place=59 Koutoubia Gardens`, `56,8 ms`).

### 5.1 Préparation & lancement Docker Compose (dev)

```powershell
# 1. Copier la configuration d'exemple et renseigner des secrets forts locaux (.env est gitignoré)
Copy-Item .env.example .env
# (Renseigner POSTGRES_PASSWORD et INTERNAL_SERVICE_TOKEN dans .env)

# 2. Vérifier l'absence de PII/secrets avant démonstration
python dev/check_guides.py

# 3. Construire et démarrer les 4 microservices + Caddy + PostgreSQL/PostGIS/pgvector
docker compose up -d --build
# Optionnel avec Ollama conteneurisé :
# docker compose --profile llm up -d --build

# 4. Vérifier l'état des conteneurs et des sondes
docker compose ps
```

### 5.2 Script automatisé bout-en-bout (`dev/demo_e2e.py`)

`dev/demo_e2e.py` n'a **aucune dépendance externe** (stdlib `urllib` uniquement, bypass proxy automatique sur `127.0.0.1`/`localhost`/`::1`), utilise des comptes synthétiques non-PII (`demo_{a,b}_<hex>@example.com`, mot de passe aléatoire — domaine RFC 2606 accepté par `email_validator`) et exécute **24 étapes** en mesurant la latence réelle (ms) et l'écho `X-Request-ID` sur chaque appel :

```powershell
# Plan des 24 étapes sans aucun appel réseau (vérifié PASS)
python dev/demo_e2e.py --dry-run
python dev/demo_e2e.py --dry-run --json

# Exécution live contre la stack Docker active (VÉRIFIÉ 24/24 PASS — 4 569,8 ms cumulés)
python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence --timeout 60

# Avec relecture de persistance et sortie JSON structurée
python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence --json

# Option pour conserver les données de démonstration en base
python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --keep-data
```

Périmètre couvert par les 23 étapes :
1. Santé gateway (`/api/v1/health`) + vérification du blocage externe `/internal/verify`.
2. Rejet de caractère NUL `\x00` -> `422`.
3. Auth `register` / `login` / `me` pour deux utilisateurs synthétiques (`a` et `b`).
4. Catalogue : recherche, exclusion Ceuta/Melilla, requête PostGIS `nearby`, et vérification d'anonymisation des guides (`TOURISM_PUBLISH_GUIDE_NAMES=0`).
5. Planner-ML : recommandations, calcul budget MAD (`indeterminate`), génération d'itinéraire, sauvegarde et test **anti-IDOR** (`404` inter-utilisateurs).
6. AI-RAG : délégation HTTP vers `planner-ml-service`, question de tarif de billet routée vers le RAG, documentation Koutoubia.
7. Historique CRUD (`/api/v1/history`) + test anti-IDOR.
8. Validation feedback 👍/👎 (`/api/v1/feedback`), `/feedback/mine` et `/feedback/summary`. *(Note honnête : les 2 lignes synthétiques `validation_feedback` restent en base car aucun endpoint `DELETE` n'est exposé pour le feedback.)*
9. Option `--check-persistence`, nettoyage des entrées réversibles et `logout`.

### 5.3 Démonstration mobile Expo (nécessite Node `>=22.13`)

```powershell
cd mobile
# Configurer l'URL du gateway (IP LAN pour téléphone physique, ou 10.0.2.2 pour émulateur Android)
npm ci
npm run typecheck
npm test
npx expo start
```

Parcours recommandé à montrer au jury (2 min) :
1. **Multilingue & accessibilité** : basculer Français -> English -> العربية (passage en **RTL**) puis activer le **mode sombre** (`mobile/src/ui/Locale.tsx`, `mobile/src/ui/theme.ts`).
2. **Assistant RAG** (`mobile/app/(tabs)/assistant.tsx`) : poser une question de visite ou de tarif, montrer les citations de sources/lieux, le bandeau mode extractif si Ollama est coupé, puis cliquer **👍 Utile** ou **👎 Inexact**.
3. **Planificateur** (`mobile/app/trip/index.tsx`) : générer un itinéraire 2 jours à Marrakech (budget 2 000 MAD), montrer les coûts connus vs inconnus, la carte `MapView`, sauvegarder le voyage et noter le plan (👍/👎).
4. **Historique & retours** (`mobile/app/history.tsx`) : montrer les entrées enregistrées, les statistiques anonymes de `/api/v1/feedback/summary`, et la suppression d'une entrée.

### 5.4 Plan B (si Docker arrêté, panne réseau ou Node < 22)

1. Lancer en direct les contrôles locaux vérifiés :
   ```powershell
   python dev/check_guides.py
   python pipelines/sync_canonical_catalog.py --check
   python -m ml.validate_release
   python -m pytest ml/tests -q
   python -m pytest rag/tests/test_observations.py rag/tests/test_semantic.py -q
   python dev/demo_e2e.py --dry-run
   ```
2. Montrer les résultats réels des jobs **CI GitHub Actions** (`python-microservices`, `mobile`, `docker` — **3/3 `success`** sur les Runs #3 `52734452376` et #4 `52747307793` après `a500d4d`, `7aeea7f` et `97c5898`).
3. Appuyer la démonstration d'architecture sur le diagramme §3, `gateway/Caddyfile.prod`, `database/service_roles.sql` et `database/10_history_and_feedback.sql`.

---

## 6. Synthèse des résultats d'évaluation vérifiés

> Sources : exécution locale directe + recoupement avec `ml/reports/evaluation_metrics.json` et `rag/reports/documentary_quality_report.json` (rapport détaillé : `docs/EVALUATION_AND_BENCHMARK.md`, branche `swarm-eval-bench-6c9be276`, commit `a614d16`).

### 6.1 Validation de release du recommandeur (`v1.2.0`)

`python -m ml.validate_release` : **PASS**
- `rows=2952`, `eligible_rows=2801` (`excluded_territories=141`, `excluded_commercial_spam=10`)
- `category_tv=0.0`, `precision_at_5=1.0` (`[1.0, 1.0, 1.0, 1.0]`)
- Avec le corpus documentaire chargé, `13` noms purement numériques (`_valid_name_mask`) sont également écartés → **`2 788` lieux affichables**.

### 6.2 Comparaison offline `ml.evaluate` (10 scénarios, `K=10`, `R=100 km`)

> **Attention soutenance** : `ml/reports/PHASE2_COMPLETION.md` est un cliché antérieur sur **8 scénarios**. Citer **`ml/evaluate.py` / `ml/reports/evaluation_metrics.json` (10 scénarios)**.

| Stratégie | Dist. moy. (km) | Dist. méd. (km) | Align. proxy | Diversité Simpson | Doublons | Couv. doc. | Couv. cat. | Jaccard | Latence (commit / local) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `category_only` (baseline, `R=2 500 km`) | **303,73** | 286,35 | 1,00 | 0,264 | 0,0022 *(0,0222 Tanger)* | 0,00 | 0,0249 | 0,048 | `0,88 ms` / `6,14 ms` |
| `category_geographic` (1,0 / 0,0) | 27,06 | 24,46 | 1,00 | 0,366 | 0,0000 | 0,54 | 0,0338 | 0,858 | `2,86 ms` / `12,76 ms` |
| `weighted_hybrid` (0,7 / 0,3) | **22,18** *(−92,7 % vs baseline ; −18,0 % vs `cat_geo`)* | 23,48 | 1,00 | 0,362 | 0,0000 | 0,48 | 0,0342 | 1,000 | `2,72 ms` / `11,61 ms` |
| `hybrid_diversified` (0,7 / 0,3 + div. `λ=0,15`) | **22,38** | **23,01** | 1,00 | **0,410** *(+55,3 % vs baseline ; +13,3 % vs `weighted`)* | 0,0000 | 0,48 | 0,0342 | 0,894 | `2,78 ms` / `11,46 ms` |
| `cold_start` (0,0 / 1,0 + div.) | 3,15 | 3,13 | 0,18 | 0,832 *(7,3 cat./10)* | 0,0000 | 0,55 | 0,0356 | 0,102 | `2,76 ms` / `11,90 ms` |

### 6.3 Qualité RAG & corpus documentaire

- **Jeu d'évaluation** : `rag/data/evaluation/atelier16_v1.json` — `20` scénarios trilingues FR/EN/AR (`60` questions : `10 dev` / `10 test`).
- **Audit documentaire** (`rag/reports/documentary_quality_report.json`, `2 811` lieux hors Ceuta/Melilla) :
  - `115` lieux de confiance (`4,09 %`, dont `21` monuments majeurs dans `trusted_landmarks_corpus.json`) ;
  - `2 617` `generated_factual` (`93,10 %`) ;
  - anomalies identifiées : `61` `poor_description`, `12` `suspect_osm_content`, `9` `non_target_language` (`97` en file de remédiation, `29` en backlog externe).
- **Tests exécutés localement** : `python -m pytest ml/tests rag/tests/test_observations.py rag/tests/test_semantic.py rag/tests/test_hybrid_retrieval.py tests/test_planner_upgrades.py -q` = **`69 passed`** (dont `29` tests de retrieval hybride).
- **Limites non masquées** :
  - Les 4 autres fichiers `rag/tests/` et `tests/test_microservices_contracts.py` échouent à la collecte locale faute de `psycopg` / `email_validator` dans le Python global (exécutés en CI Linux / Docker).
  - **Aucun benchmark quantitatif LLM (`MRR`, `NDCG`)** n'est revendiqué sans Ollama actif (`--profile llm`).
  - `ml/evaluate.py` est désormais aligné sur **`eligible_catalog_size = 2 801`** (`2 952 - 141 - 10`).
  - Seulement **`192 / 2 801` (`6,85 %`)** des lieux éligibles ont `documentary_score > 0` (`0 %` à Tanger/Essaouira, `100 %` à Marrakech/Rabat).

### 6.4 État CI GitHub Actions (Runs vérifiés via API publique)

| Job CI | Run #1 (`0b79aa4`) | Run #2 (`ea51c81`) | Run #3 (`53a86d1`, `52734452376`) | Run #4 (`97c5898`, `52747307793`) |
|---|---|---|---|---|
| `docker` | **success** | **success** | **success** | **success** |
| `mobile` | **success** | **success** | **success** | **success** |
| `python-microservices` | failure *(ligne 21)* | failure *(ligne 21)* | **success** | **success** |

*Correctifs ayant permis le passage au vert complet et le fonctionnement live : `.github/workflows/ci.yml:21` + alignement SQL `auth-service` (`a500d4d`), `fileURLToPath` dans `mobile/tests/lot2-quality.test.mjs` (`7aeea7f`), résolution dynamique `ROOT` conteneurs + `@example.com` dans `dev/demo_e2e.py` (`97c5898`).*

---

## 7. Banque de 10 questions probables du jury (réponses courtes & honnêtes)

1. **Pourquoi être passé du monolithe PFA à une architecture microservices en V2 ?**
   > Pour isoler la seule dépendance lourde (**PyTorch CPU + MiniLM** dans `ai-rag-service`, `2 Go` RAM), cloisonner les droits SQL par domaine (4 rôles PG dédiés) et permettre un déploiement/scaling indépendant de l'authentification et du catalogue. En contrepartie, cela ajoute une complexité réseau (propagation `X-Request-ID`, gestion des `503`) que nous avons couverte par des tests de contrat inter-services.

2. **Pourquoi un seul cluster PostgreSQL 16 (PostGIS + pgvector) plutôt qu'une base par service ?**
   > Pour éviter de multiplier les conteneurs et la synchronisation de données sur un projet académique, tout en gardant un **cloisonnement logique strict** : 5 schémas séparés et 4 rôles SQL sans privilèges superuser (`database/service_roles.sql`). La migration vers des bases physiques séparées resterait simple car aucun service n'écrit dans le schéma d'un autre (et seul `auth-service` lit `app_auth`).

3. **Comment empêchez-vous un utilisateur de lire ou supprimer les voyages ou l'historique d'un autre (anti-IDOR) ?**
   > Toutes les routes privées vérifient le Bearer token auprès de `auth-service` via `POST /internal/verify` (`shared/auth_client.py`). Ensuite, chaque requête SQL dans `planner-ml-service` impose `WHERE id=%s AND user_id=%s` (`app_travel.saved_plans`, `app_feedback.interaction_history`), et renvoie `404` si la ligne n'appartient pas au demandeur (sans révéler son existence).

4. **Comment protégez-vous les données personnelles des guides touristiques ?**
   > Double verrou : (1) **au niveau dépôt**, `dev/check_guides.py` bloque les fichiers nominatifs, les `.env`, les dumps SQL et même les CSV/TSV dont l'en-tête contient des paires nominatives (`nom`/`prenom`, etc.) ; (2) **au niveau base et API**, `TOURISM_PUBLISH_GUIDE_NAMES=0` par défaut et le rôle SQL `svc_catalogue` n'a `SELECT` que sur `(id, city, category, working_language, source_file, created_at)`, sans accès aux colonnes nominatives.

5. **En quoi votre recommandeur hybride `v1.2.0` est-il meilleur qu'une solution simple ?**
   > Sur les 10 scénarios `ml.evaluate` (`K=10`, `R=100 km`), la baseline `category_only` a une distance moyenne de **303,73 km** et une diversité Simpson de **0,264** (avec doublons à Tanger). `weighted_hybrid` (`0.70`/`0.30`) réduit la distance moyenne à **22,18 km** (**−92,7 %** vs baseline, **−18,0 %** vs `category_geographic`), et `hybrid_diversified` porte la diversité à **0,410** (**+55,3 %** vs baseline) pour **22,38 km** et `0,0000` doublon. Nous assumons toutefois qu'il s'agit d'une heuristique déterministe, pas d'un modèle entraîné sur des clics réels.

6. **Votre assistant RAG fonctionne-t-il sans GPU ni Ollama ?**
   > Oui : `ai-rag-service` embarque PyTorch **CPU-only** et MiniLM pour la recherche sémantique. Si Ollama est absent ou indisponible, le service bascule en repli extractif sourcé (`generation_mode: "extractive"`) et indique clairement à l'utilisateur dans l'interface mobile qu'il s'agit d'un mode de repli.

7. **Quelles garanties avez-vous contre les hallucinations et les fausses URL dans le RAG ?**
   > Les citations renvoient à des `place_id` du catalogue vérifié, les URL externes sont filtrées côté backend et validées côté mobile (`/^https?:\/\/[^\s/]+/i`), et les questions factuelles sensibles (comme les tarifs de billets) sont routées vers le RAG sourcé plutôt que vers le planificateur heuristique. Les limites sont retournées explicitement dans le champ `limitations`, et aucune métrique LLM `MRR`/`NDCG` non mesurée n'est revendiquée.

8. **Comment gérez-vous la sécurité des sessions et des appels internes ?**
   > Mots de passe hachés avec **Argon2id** (`time_cost=3`, `memory_cost=65536`, `parallelism=2`) et concurrence bornée (`HASH_SLOTS=2`). Tokens opaques de 256 bits stockés en SHA-256, avec rotation verrouillée (`FOR UPDATE`) : réutiliser un refresh token consommé révoque toute la session. Les appels `planner-ml` -> `auth` exigent `X-Internal-Service-Token` vérifié par `hmac.compare_digest`, et `/internal/*` est bloqué par Caddy en production.

9. **Comment maintenez-vous le projet dans le temps (CI, versioning, tests) ?**
   > GitHub Actions (`.github/workflows/ci.yml`) exécute 3 jobs (`python-microservices`, `mobile`, `docker`), tous **`success`** sur les Runs #3 (`52734452376`) et #4 (`52747307793`, commit `97c5898`). Les 10 migrations SQL sont vérifiées par `database/migrations.sha256` et le modèle ML est figé par empreintes SHA-256 dans `ml/release.json`.

10. **Quelles limites concrètes restent assumées avant la soutenance ?**
    > Quatre points assumés honnêtement : (1) le profil optionnel **Ollama** n'est pas lancé par défaut (repli extractif `generation_mode: "extractive"`, `limitations: ["llm_unavailable"]`) ; (2) `OSRM_BASE_URL` est optionnel et non activé par défaut (repli Haversine explicite ; en revanche, la météo Open-Meteo et le retrieval hybride Koutoubia `place_id=59` sont validés en live) ; (3) l'annuaire de guides n'est pas chargé dans la base de test (`total=0`) ; (4) le test visuel interactif sur smartphone/émulateur Expo reste à exécuter le jour de la démo (alors que `typecheck`, `npm test` `78/78` et l'export Android Hermes `3 MB` passent en local sous Node `v22.24.0`).

---

## 8. Checklist avant le jour J

- [x] Pousser `main` (incluant `a500d4d`, `7aeea7f`, `97c5898`) et confirmer les 3 jobs CI au vert (Runs #3 & #4 : **3/3 `success`**).
- [x] Exécuter `python dev/check_guides.py` (zéro secret/PII dans Git) et vérifier `database/migrations.sha256` (10/10 LF intactes).
- [x] Lancer Docker Compose (`6/6` `healthy`), `2 952` lieux, `3 061` passages `pgvector`, Koutoubia hybride (`place_id=59`), corridor `Casablanca → Rabat` + Open-Meteo live, et valider `python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence --timeout 60` (**24/24 PASS**).
- [x] Valider mobile localement sous Node `v22.24.0` (`fnm`) : `typecheck`, `npm test` **78/78 PASS**, export Android (`1 263` modules, `3 MB`).
- [ ] Vérifier le jour J que Docker Desktop est démarré (`docker ps`), ouvrir l'app Expo sur émulateur/téléphone physique (FR, EN, AR/RTL, mode sombre, 👍/👎, historique, devise `MAD/EUR/USD`, bandeau météo), et démarrer optionnellement `--profile llm` si souhaité.
- [ ] Relire `docs/EVALUATION_AND_BENCHMARK.md` et aligner les chiffres des slides (10 scénarios `ml.evaluate`, et non `PHASE2_COMPLETION.md`).
