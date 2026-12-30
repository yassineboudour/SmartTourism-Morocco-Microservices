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

## État actuel vérifié (commit `0b79aa4` sur `main`)
- **Tests pytest** : `94 passed, 0 failed` (`tests/test_microservices_contracts.py`, `ml/tests`, `rag/tests`), incluant les contrats inter-services ASGI (`auth` ↔ `planner-ml` ↔ `ai-rag`), la propagation `X-Request-ID`, l'anti-IDOR et le routage des questions de prix de billet vers le RAG.
- **Catalogue & ML** : `python pipelines/sync_canonical_catalog.py --check` OK (`2 952` lieux, `0` divergence) ; `python -m ml.validate_release` OK (`v1.2.0`, `precision_at_5=1.0`).
- **Sécurité & migrations** : `python dev/check_guides.py` OK ; les 10 empreintes SHA-256 de `database/migrations.sha256` correspondent aux blobs LF de l'index Git.
- **Docker Compose** : `docker compose config -q` OK pour dev, `dev --profile llm` et `prod --profile llm`.

## Limites locales à connaître à la reprise
- Environnement Windows local : **Node v20** (alors que `mobile/package.json` exige Node `>=22.13` et `mobile/node_modules` n'est pas installé localement).
- **Docker Desktop** était arrêté lors de la création : les builds d'images réels et les tests de persistance PostgreSQL restent à lancer en live (et sont aussi vérifiés par la CI).
- **Python global** sans `psycopg` ni `email_validator` (simulés uniquement lors de l'exécution locale hors conteneur).

## Prochaines étapes prévues
1. Vérifier les résultats du workflow GitHub Actions (`.github/workflows/ci.yml` : jobs `python-microservices`, `mobile`, `docker`) et corriger tout problème éventuel.
2. Démarrer Docker Desktop, copier `.env.example` vers `.env`, exécuter `docker compose up -d --build`, puis tester la stack réelle bout-en-bout et la persistance PostgreSQL.
3. Tester l'application mobile Expo connectée au gateway `:8000` (parcours complet + historique + retours 👍/👎).
4. Préparer la démonstration et le support de soutenance alignés sur les 9 exigences du professeur.

## Règles obligatoires
- **Zéro PII et zéro secret** : ne jamais commiter `.env`, dumps SQL, `guides_clean.csv` ou `annuaire-des-guides-*`.
- Toujours exécuter `python dev/check_guides.py` avant chaque commit.
- Ne jamais faire de `git push --force` ni réécrire l'historique Git.
- Ne jamais présenter un test simulé ou une config validée statiquement comme une exécution réelle en environnement conteneurisé/mobile.
