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

## État actuel vérifié (après `97c5898` sur `main`)
- **CI GitHub Actions** : Runs **#3 (`52734452376`)** et **#4 (`52747307793`, commit `97c5898`)** **3/3 `success`** (`python-microservices`, `mobile`, `docker`).
- **Stack Docker Compose live** : **6/6 conteneurs `Up`/`healthy`** (`db`, `auth-service`, `catalogue-service`, `planner-ml-service`, `ai-rag-service`, `gateway` `:8000`). **PostgreSQL `16.4` + PostGIS `3.4.3` + `pgvector 0.8.7`** : 10 migrations (`01..10`) + 4 rôles `svc_*` appliqués, **`2 952` lieux** importés (`check_pgvector.sql` **PASS**), **`3 061` passages vectoriels** (`paraphrase-multilingual-MiniLM-L12-v2`, dim `384`, `131,07 s` CPU, `rag/reports/semantic_index_report.json`) indexés.
- **E2E live & persistance** : `python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence` → **`23 PASS, 0 FAIL, 0 SKIP`** (`3 606,2 ms` cumulés, `rag.documentary` `status=excerpt` en `65,5 ms` sans Ollama). Persistance vérifiée après `docker compose restart auth-service planner-ml-service`. Protection `Semaphore(1)` (`503`) vérifiée en live.
- **Mobile local (Node `v22.24.0` via `fnm`)** : `npm ci` OK, `npm run typecheck` OK, `npm test` **`72/72 PASS`** (après fix Windows `7aeea7f`), export Android local OK (`1 259` modules, `2,9 MB` Hermes).
- **Catalogue, ML & sécurité** : `python pipelines/sync_canonical_catalog.py --check` OK (`2 952` lieux, `0` divergence) ; `python -m ml.validate_release` OK (`v1.2.0`, `precision_at_5=1.0`) ; `python dev/check_guides.py` OK ; 10 empreintes SHA-256 de `database/migrations.sha256` intactes.
- **Documentation soutenance** : [docs/EVALUATION_AND_BENCHMARK.md](docs/EVALUATION_AND_BENCHMARK.md) et [docs/SOUTENANCE_GUIDE.md](docs/SOUTENANCE_GUIDE.md) à jour avec les mesures réelles.

## Limites locales & points assumés
- **Ollama optionnel** non démarré par défaut (`status=degraded` sur `/api/v1/health`, repli `generation_mode: "extractive"`, `limitations: ["llm_unavailable"]`).
- **Erreur de retrieval live identifiée** : la requête documentaire Koutoubia retourne `place_id: 21` (Synagogue Laazama) en extractif sans Ollama (documentée dans `docs/EVALUATION_AND_BENCHMARK.md` §5.3).
- **Annuaire guides** non chargé dans la base de test (`total=0`) ; **test visuel interactif Expo** sur émulateur/téléphone physique à réaliser pour la soutenance.
- **Python global Windows** sans `psycopg` ni `email_validator` (les tests complets `tests/` + `rag/tests/` tournent dans la CI Linux et sous Docker) ; Node global est `v20.19.6`, utiliser `fnm` / Node `v22.24.0` pour `mobile/`.

## Prochaines étapes prévues
1. Répéter la démonstration complète avant soutenance (Docker Desktop actif + `dev/demo_e2e.py` + app Expo sur émulateur/téléphone physique avec Node `v22.24.0`).
2. Préparer les slides finales à partir de `docs/SOUTENANCE_GUIDE.md` et `docs/EVALUATION_AND_BENCHMARK.md` (10 scénarios `ml.evaluate`, et non `PHASE2_COMPLETION.md`).
3. *(Optionnel)* Améliorer le retrieval RAG sur les noms propres de monuments (recherche hybride lexique + vecteur) et évaluer `atelier16_v1.json` avec `--profile llm` (Ollama).

## Règles obligatoires
- **Zéro PII et zéro secret** : ne jamais commiter `.env`, dumps SQL, `guides_clean.csv` ou `annuaire-des-guides-*`.
- Toujours exécuter `python dev/check_guides.py` avant chaque commit.
- Ne jamais faire de `git push --force` ni réécrire l'historique Git.
- Ne jamais présenter un test simulé ou une config validée statiquement comme une exécution réelle en environnement conteneurisé/mobile.
