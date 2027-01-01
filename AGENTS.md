# SmartTourism Morocco V2 — Contexte & Guide de Reprise (`AGENTS.md`)

## Objectif & contexte
- Ce dépôt (`yassineboudour/SmartTourism-Morocco-Microservices`) est la **version V2 indépendante en architecture microservices** de SmartTourism Morocco, destinée à une **soutenance académique distincte** du PFA monolithique.
- **Ne jamais modifier** le dépôt PFA monolithique voisin (`smart tourism morocco`).
- Toute la communication avec l'utilisateur doit se faire en **français**, de façon concise et honnête.

## Les 9 exigences du professeur (socle de soutenance)
1. **Données** : source autorisée (OSM + annuaires officiels agrégés/anonymisés), description, nettoyage, limites.
2. **Composant intelligent** : recommandeur hybride + RAG, approche justifiée et **comparée à une solution simple**.
3. **Backend et API** : validation stricte (Pydantic, garde NUL -> `422`), gestion des erreurs, documentation OpenAPI.
4. **Interface** : application **React Native (Expo)** conservée et enrichie (saisie, visualisation, résultats compréhensibles, FR/EN/AR, RTL, mode sombre).
5. **Base de données** : utilisateurs, **historique d'interactions** et **retours de validation** (`app_feedback` dans `database/10_history_and_feedback.sql`).
6. **Sécurité** : authentification Argon2id / sessions opaques, autorisation (anti-IDOR), jeton interne inter-services, protection des secrets, zéro PII nominative.
7. **Évaluation** : qualité (`ml/evaluate.py`, `ml/validate_release.py`, `rag/data/evaluation/atelier16_v1.json`), latence (`X-Request-ID`, `/metrics`) et analyse des erreurs.
8. **Déploiement** : environnement reproductible, Docker Compose dev/prod, guide (`README.md`, `docs/MICROSERVICES_ARCHITECTURE.md`) et scénario de démonstration.
9. **Maintenance** : tests automatisés, CI GitHub Actions (`.github/workflows/ci.yml`), versioning du modèle (`v1.2.0`) et suivi des erreurs.

## Architecture
- **API Gateway (Caddy 2)** : `gateway/Caddyfile` (dev `:8000`) et `gateway/Caddyfile.prod` (HTTPS TLS 1.2/1.3, HSTS, blocage externe de `/internal/*`, `/metrics`, `/docs*`).
- **`auth-service` (`:8001`)** : comptes, sessions opaques Argon2id/SHA-256, `POST /internal/verify` protégé par `X-Internal-Service-Token`, rôle PG `svc_auth`.
- **`catalogue-service` (`:8002`)** : catalogue national (2 952 lieux), PostGIS, annuaires officiels (guides anonymisés par défaut), `/api/v1/health`, rôle PG lecture seule `svc_catalogue`.
- **`planner-ml-service` (`:8003`)** : recommandeur hybride `v1.2.0`, planificateur + budget, voyages sauvegardés, `/api/v1/history*` et `/api/v1/feedback*` (dont `/feedback/summary`), rôle PG `svc_planner_ml`.
- **`ai-rag-service` (`:8004`)** : seul service embarquant PyTorch CPU / `sentence-transformers` (MiniLM) + RAG, délégation HTTP vers `planner-ml-service` avec propagation `X-Request-ID`, rôle PG `svc_ai_rag`.
- **PostgreSQL 16 + PostGIS + pgvector** : 10 migrations (`database/01..10`, empreintes `database/migrations.sha256`), 4 rôles moindres privilèges (`database/service_roles.sql`), **Ollama** optionnel (`--profile llm`).
- **Mobile React Native (Expo)** : `mobile/app/history.tsx`, `mobile/src/services/feedback.ts`, boutons de validation 👍/👎 sur l'assistant (`mobile/app/(tabs)/assistant.tsx`) et les itinéraires (`mobile/app/trip/index.tsx`), tests `mobile/tests/feedback-history.test.mjs`.

## État actuel vérifié (après intégration RAG hybride + planner APIs + mobile UX sur `main`)
- **CI GitHub Actions** : Runs **#3 (`52734452376`)** et **#4 (`52747307793`, `97c5898`)** **3/3 `success`** (`python-microservices`, `mobile`, `docker`) ; vérifications post-push exécutées après publication.
- **Stack Docker Compose live (`2027-01-01`)** : **6/6 conteneurs `Up`/`healthy`** (`db`, `auth-service`, `catalogue-service`, `planner-ml-service:2.0.0`, `ai-rag-service:2.0.0`, `gateway` `:8000`). **PostgreSQL `16.4` + PostGIS `3.4.3` + `pgvector 0.8.7`** : 10 migrations (`01..10`) + 4 rôles `svc_*`, volume `smarttourism_ms_pgdata` intact (`2 952` lieux, `3 061` passages vectoriels MiniLM dim `384`).
- **RAG hybride Koutoubia résolu en live** : `services/ai-rag-service/rag_app/rag_service.py` (fusion lexique/alias + vecteur, garde alias génériques, score `<= 1.0`, `29` tests `rag/tests/test_hybrid_retrieval.py`) retourne désormais **`place_id=59` (`Koutoubia Gardens`, `score=0.95`)** au lieu de `place_id=21` (`Synagogue Laazama`) — sonde froide `10,7 s`, E2E chaud **`56,8 ms`** (`status=excerpt`, `generation_mode: "extractive"` sans Ollama).
- **Planificateur enrichi** : corridor inter-villes **`Casablanca → Rabat`** (`84,72 km`, `en_route_stops=2`), météo **Open-Meteo live** (`partly_cloudy`, `7.6..16.7 °C`, `source="open-meteo"`, froid `536,5 ms` / E2E en cache **`84,5 ms`**), routage **OSRM optionnel** (`OSRM_BASE_URL`, repli Haversine explicite), hook de re-ranking feedback (`feedback_ranker.py`).
- **E2E live & tests** : `python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence --timeout 60` → **`24 PASS, 0 FAIL, 0 SKIP`** (`4 569,8 ms` cumulés) ; `/metrics` `planner-ml-service` `26` req, **`0` `5xx`**. `pytest` local : **`69 passed`** (`ml/tests` + `test_observations` + `test_semantic` + `test_hybrid_retrieval` + `test_planner_upgrades`). `ml/evaluate.py` aligné sur **`eligible_catalog_size=2 801`** (`2 952 - 141 - 10`).
- **Mobile local (Node `v22.24.0` via `fnm`) & vidéo démo** : refonte **UI/UX ProMax + Antigravity** (skills globaux `ui-ux-pro-max`, `antigravity-design-expert`), cache voyage hors-ligne `AsyncStorage`, toggle **`MAD/EUR/USD`** indicatif (Frankfurter), bandeau météo, `useReducedMotion`, fix contraste `routeBannerMeta` (`colors.brandMarkIcon`) : `npm run typecheck` OK, `npm test` **`78/78 PASS`**, export Android OK (`1 263` modules, bundle Hermes **`3 MB`**, `28` assets). Sources vidéo `2m30s` dans `demo-video/`.
- **Catalogue, ML & sécurité** : `python pipelines/sync_canonical_catalog.py --check` OK (`2 952` lieux, `0` divergence) ; `python -m ml.validate_release` OK (`v1.2.0`, `precision_at_5=1.0`) ; `python dev/check_guides.py` OK ; 10 empreintes SHA-256 de `database/migrations.sha256` intactes (`10/10 OK`).
- **Documentation soutenance** : [docs/EVALUATION_AND_BENCHMARK.md](docs/EVALUATION_AND_BENCHMARK.md) et [docs/SOUTENANCE_GUIDE.md](docs/SOUTENANCE_GUIDE.md) à jour avec les mesures réelles.

## Limites locales & points assumés
- **Ollama optionnel** non démarré par défaut (`status=degraded` sur `/api/v1/health`, repli `generation_mode: "extractive"`, `limitations: ["llm_unavailable"]`).
- **OSRM optionnel** (`OSRM_BASE_URL` non défini par défaut) : repli transparent vers distances Haversine à vol d'oiseau.
- **Annuaire guides** non chargé dans la base de test (`total=0`) ; **test visuel interactif Expo** sur émulateur/téléphone physique à réaliser pour la soutenance.
- **Python global Windows** sans `psycopg` ni `email_validator` (les tests complets `tests/` + `rag/tests/` tournent dans la CI Linux et sous Docker) ; Node global est `v20.19.6`, utiliser `fnm` / Node `v22.24.0` pour `mobile/`.

## Prochaines étapes prévues
1. Répéter la démonstration complète avant soutenance (Docker Desktop actif + `dev/demo_e2e.py` + app Expo sur émulateur/téléphone physique avec Node `v22.24.0`).
2. Préparer les slides finales à partir de `docs/SOUTENANCE_GUIDE.md` et `docs/EVALUATION_AND_BENCHMARK.md` (10 scénarios `ml.evaluate`, et non `PHASE2_COMPLETION.md`).
3. *(Optionnel)* Évaluer `atelier16_v1.json` avec `--profile llm` (Ollama) et configurer `OSRM_BASE_URL` pour les tracés routiers.

## Règles obligatoires
- **Zéro PII et zéro secret** : ne jamais commiter `.env`, dumps SQL, `guides_clean.csv` ou `annuaire-des-guides-*`.
- Toujours exécuter `python dev/check_guides.py` avant chaque commit.
- Ne jamais faire de `git push --force` ni réécrire l'historique Git.
- Ne jamais présenter un test simulé ou une config validée statiquement comme une exécution réelle en environnement conteneurisé/mobile.
