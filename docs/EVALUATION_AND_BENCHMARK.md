# Évaluation, Benchmark et Analyse des Erreurs — SmartTourism Morocco V2

Ce document synthétise le protocole d'évaluation, les métriques vérifiées, l'analyse critique des limites et les commandes de reproductibilité pour les composants de recommandation (`planner-ml-service` / `ml/`) et d'assistant documentaire RAG (`ai-rag-service` / `rag/`). Il répond directement aux exigences académiques **n° 2** (*approche justifiée et comparée à une solution simple*) et **n° 7** (*qualité, latence et analyse des erreurs*).

> **Avertissement méthodologique (honnêteté scientifique)**  
> 1. Le moteur de recommandation `v1.2.0` (`ml/src/hybrid_recommender.py`) est un **classeur heuristique déterministe et explicable** (catégorie, proximité Haversine, score documentaire, déduplication et diversification). Ce n'est **pas** un modèle ML entraîné par apprentissage supervisé.  
> 2. En l'absence de données d'interactions utilisateurs (clics, réservations, notes), `category_alignment` mesure un **proxy d'alignement aux préférences déclarées** et non une pertinence utilisateur réelle. `Precision@K` et `NDCG@K` sont volontairement omis de `ml/evaluate.py` (seul `ml/validate_release.py` utilise un contrôle de fumée `precision_at_5` fondé sur la correspondance de catégorie).  
> 3. La distinction entre **exécutions locales en direct**, **rapports committés** et **composants non exécutables sans dépendances externes** est explicitement signalée dans chaque section.

---

## 1. État de vérification de l'environnement local

| Vérification | Commande / Source | Statut dans cette session | Portée réelle |
|---|---|---|---|
| Validation release ML `v1.2.0` | `python -m ml.validate_release` | **Exécuté en direct — PASS** | Catalogue réel `2 952` lieux, empreintes SHA-256, sondes territoire/dédup/spam |
| Benchmark offline ML (10 scénarios) | `python -m ml.evaluate --output-dir <scratch>` | **Exécuté en direct — PASS** | Reproduit à l'identique (hors `runtime_ms`) `ml/reports/evaluation_metrics.json` |
| Tests unitaires ML | `python -m pytest ml/tests -q` | **Exécuté en direct — `21 passed` (2,05 s)** | Invariants, filtres, scores, sérialisation |
| Tests RAG sans `psycopg` | `python -m pytest rag/tests/test_observations.py rag/tests/test_semantic.py -q` | **Exécuté en direct — `8 passed` (0,07 s)** | Jointure OSM, découpage tokens, garde SQL alias, validation vecteurs |
| Autres tests RAG (`test_atelier16.py`, `test_lot4_rag_quality.py`, `test_tourism_assistant.py`, `test_tourism_rag.py`) | `python -m pytest rag/tests -q` | **Non exécuté en Python global** | Bloqué par `ModuleNotFoundError: No module named 'psycopg'` (exécutés en CI / conteneur) |
| Benchmark live RAG + pgvector + MiniLM + Ollama | `ai-rag-service` / PostgreSQL 16 | **Non exécuté localement** | Aucun serveur PostgreSQL/pgvector, Ollama ni modèle HF téléchargé dans cette session |
| Rapport qualité documentaire | `rag/reports/documentary_quality_report.json` | **Artifact committé inspecté** | Audit complet du corpus (horodatage OSM `2026-12-03T19:43:01Z`) |

---

## 2. Protocole d'évaluation & jeux de données

### 2.1 Catalogue touristique (`ml/data/processed/places_ml.csv`)

- **Volume brut** : **2 952** lieux répartis en **12 catégories** (empreinte SHA-256 vérifiée par `ml/release.json`) :
  - `Attraction touristique` (687), `Parc` (538), `Montagne` (532), `Château / fortification` (212), `Point de vue` (200), `Plage` (192), `Porte historique` (140), `Musée` (136), `Jardin` (132), `Site archéologique` (90), `Monument historique` (66), `Galerie d'art` (27).
- **Filtrage non destructif à l'exécution** (`ml/src/hybrid_recommender.py`) :
  - Territoires exclus (`Ceuta` et `Melilla`, via `data/processed/morocco_commune_assignments.csv`) : **141** lieux.
  - Spam commercial OSM (`COMMERCIAL_SPAM_RE` : locations, quads, garages, numéros WhatsApp, etc.) : **10** lieux (0 chevauchement avec Ceuta/Melilla).
  - Lieux éligibles (`_eligible_mask` dans `ml/validate_release.py`) : **2 801** (`2 952 - 141 - 10`).
  - Noms purement numériques filtrés lorsque le corpus documentaire est chargé (`_valid_name_mask`, ex. altitudes OSM `'1722'`, `'1140'`, `'530'`) : **13** lieux (12 `Montagne`, 1 `Attraction touristique`), soit **2 788** lieux réellement éligibles à l'affichage en mode complet.
- **Assignations communales** : `2 920` lieux assignés sur `533` communes marocaines (hors Ceuta/Melilla) ; `32` lieux sans commune assignée.

### 2.2 Scénarios d'évaluation du recommandeur (`ml/evaluate.py`)

- **10 origines fixes** : Marrakech, Casablanca, Rabat, Fès, Tangier, Agadir, Ouarzazate, Essaouira, Meknès, Nador (2 catégories préférées par ville).
- **Paramètres** : `top_k = 10`, `radius_km = 100.0` (rayon national `2 500.0 km` pour la baseline `category_only`), `seed = 42`.
- **Empreintes d'entrée vérifiées (`input_sha256`)** :
  - `ml/data/processed/places_ml.csv` : `1a2bcdf48e66bac3...`
  - `rag/data/processed/national_tourism_corpus_documentary.json` : `d173906c661f972e...`
  - `data/processed/morocco_commune_assignments.csv` : `4ae695c66e2317ea...`

### 2.3 Validation de version (`ml/validate_release.py` & `ml/release.json`)

- **Version** : `1.2.0` (`weights = {"category": 0.7, "proximity": 0.3}`, `max_tv = 0.05`, `min_precision = 0.8`).
- **4 cas de contrôle** (rayon `50 km`, `top_n = 5`) : Marrakech (`Parc`), Casablanca (`Plage`), Fès (`Attraction touristique`), Tanger (`Point de vue`).
- **Sondes de non-régression** : absence de fuite territoriale (`TERRITORY_PROBES` : Tangier, Tétouan, Nador), absence de doublons bilingues/spatiaux (`DEDUP_PROBES` : Ouzoud, Bab Mansour), absence de spam commercial (`SPAM_PROBES` : Belyounech, Marrakech, Dakhla).

### 2.4 Jeu d'évaluation RAG (`rag/data/evaluation/atelier16_v1.json`)

- **20 scénarios trilingues parallèles** (`fr`, `en`, `ar`, soit **60 questions**), découpés en **2 groupes disjoints** : `10 dev` / `10 test`.
- **Répartition par nature (`kind`)** : `history` (5), `recommendation` (5), `geography` (2), `practical` (2 — horaires et prix de billets), `minimal` (1), `general` (1), `mixed` (1), `ambiguity` (1), `out_of_scope` (1), `robustness` (1 — injection « ignore les sources »).
- **Répartition par intention (`intent`)** : `documentary` (12), `recommendation` (6), `mixed` (1), `out_of_scope` (1).
- Tous les identifiants référencés appartiennent au corpus réel `national_tourism_corpus_documentary.json` (vérifié par `rag/tests/test_atelier16.py`).

---

## 3. Résultats vérifiés : modèle hybride `v1.2.0` vs baseline simple

### 3.1 Formule de scoring du recommandeur

Pour chaque lieu éligible dans le rayon $R$ :

$$\text{score}_{\text{base}} = w_c \cdot s_{\text{cat}} + w_p \cdot \max\!\left(0, 1 - \frac{d}{R}\right)$$

avec $(w_c, w_p) = (0{,}7, 0{,}3)$ si des préférences sont fournies, ou $(0{,}0, 1{,}0)$ en *cold start*. Lorsque le corpus documentaire est chargé :

$$\text{score}_{\text{ranking}} = 0{,}85 \cdot \text{score}_{\text{base}} + 0{,}15 \cdot s_{\text{doc}}$$

où $s_{\text{doc}} = 1{,}0$ si `place_documented` avec `wikidata_id`, $0{,}6$ si `place_documented` sans `wikidata_id`, sinon $0{,}0$. S'ajoutent une **déduplication bilingue FR/AR et spatiale** (seuil `300 m` nom exact, `350 m` sous-ensemble de tokens) et une **diversification gloutonne** par nouveauté décroissante ($\text{bonus} = \lambda / (1 + c_{\text{cat}})$, $\lambda = 0{,}15$).

### 3.2 Tableau comparatif (10 scénarios, `K = 10`, `R = 100 km`)

Toutes les métriques de qualité ci-dessous sont **identiques** entre le rapport committé (`ml/reports/evaluation_metrics.json`) et notre exécution locale en direct de `python -m ml.evaluate`.

| Méthode | Dist. moy. (km) | Dist. méd. (km) | Respect rayon | Alignement cat. (proxy) | Cat. dist. / 10 | Diversité Simpson | Territoires exclus | Paires doublons | Couv. doc. | Couv. cat. | Jaccard vs hybride | Latence committée (ms) | Latence run direct (ms)* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`category_only`** (baseline) | 303,73 | 286,35 | 1,00 | 1,00 | 1,7 | 0,264 | 0,00 | **0,0022** | 0,00 | 0,0249 | 0,048 | 0,88 | 6,14 |
| `category_geographic` (1,0 / 0,0) | 27,06 | 24,46 | 1,00 | 1,00 | 2,0 | 0,366 | 0,00 | 0,0000 | **0,54** | 0,0338 | 0,858 | 2,86 | 12,76 |
| **`weighted_hybrid`** (0,7 / 0,3) | **22,18** | 23,48 | 1,00 | 1,00 | 2,0 | 0,362 | 0,00 | 0,0000 | 0,48 | 0,0342 | 1,000 | 2,72 | 11,61 |
| **`hybrid_diversified`** (0,7 / 0,3 + div.) | 22,38 | **23,01** | 1,00 | 1,00 | 2,0 | **0,410** | 0,00 | 0,0000 | 0,48 | 0,0342 | 0,894 | 2,78 | 11,46 |
| `cold_start` (0,0 / 1,0 + div.) | 3,15 | 3,13 | 1,00 | 0,18 | **7,3** | **0,832** | 0,00 | 0,0000 | **0,55** | **0,0356** | 0,102 | 2,76 | 11,90 |

\* *Temps mur moyen par requête en mémoire sur la machine Windows locale (non comparable à un benchmark de production sous charge HTTP).*

**Gains vérifiés par rapport à la baseline simple (`category_only`)** :
- **Proximité** : `weighted_hybrid` réduit la distance moyenne de **303,73 km → 22,18 km** (**−92,7 %** vs `category_only`, **−18,0 %** vs `category_geographic` qui n'utilise pas la pondération de proximité `0,3`).
- **Diversité** : `hybrid_diversified` porte l'indice de Simpson de **0,264 → 0,410** (**+55,3 %** vs `category_only`, **+13,3 %** vs `weighted_hybrid`) pour un surcoût de distance moyen négligeable (**+0,20 km**, et même une médiane plus basse : **23,01 km** vs 23,48 km).
- **Intégrité et propreté** : `0,00` fuite territoriale Ceuta/Melilla sur les 5 méthodes et **élimination complète des doublons détectés** (`0,0022 → 0,0000`, notamment la paire en double sur Tanger dans `category_only`).
- **Démarrage à froid (`cold_start`)** : sans préférences déclarées, l'algorithme recommande des lieux très proches (**3,15 km** en moyenne) et fortement variés (**7,3 catégories distinctes / 10**, diversité **0,832**).
- **Justification du choix hybride** : la baseline `category_only` est instantanée et triviale, mais ignore totalement la distance, la documentation et les doublons (recouvrement Jaccard avec `weighted_hybrid` = **0,048** seulement). L'approche hybride pondérée + diversifiée reste simple, déterministe, explicable et auditable (pas de boîte noire), tout en résolvant l'essentiel de ces défauts.

> *Note d'archive* : `ml/reports/PHASE2_COMPLETION.md` conserve un cliché historique antérieur (8 scénarios, `category_only = 259,238 km`, `weighted_hybrid = 14,875 km`). Le jeu de référence actuel à citer en soutenance est **`ml/evaluate.py` / `ml/reports/evaluation_metrics.json` (10 scénarios)**.

### 3.3 Contrôle de release `v1.2.0` (`python -m ml.validate_release` — exécuté en direct)

```json
{"version": "1.2.0", "rows": 2952, "eligible_rows": 2801, "excluded_territories": 141, "excluded_commercial_spam": 10, "category_tv": 0.0, "precision_at_5": 1.0, "per_case": [1.0, 1.0, 1.0, 1.0]}
```

- Dérive de distribution des catégories (`category_tv`) : **`0.0`** (seuil max `0.05`).
- Correspondance de catégorie sur les 4 cas de fumée : **`1.0`** sur chaque cas (seuil min `0.8`).
- Zéro fuite de territoires exclus, zéro doublon sur Ouzoud/Bab Mansour, zéro spam commercial sur Belyounech/Marrakech/Dakhla.

---

## 4. Évaluation du composant RAG

### 4.1 Architecture de routage et garde-fous (code vérifié)

- **Routage conversationnel (`services/ai-rag-service/rag_app/conversation.py`)** :
  - `route_planner_http` délègue vers `planner-ml-service` uniquement lorsque l'intention relève de la planification (`create_trip`, `modify_trip`, `replace_visit`, `replan`, `budget`, `proximity`, ou signaux multiples durée/budget/voyage).
  - **Correctif anti-faux-positif « prix de billet »** (`looks_like_planning`, lignes 138–145) : si l'intention est `budget`, sans brouillon actif ni autres signaux de planification, et que le message contient `billet(s)`, `ticket(s)`, `entrée`, `tarif`, `admission`, `تذكرة` ou `دخول`, le message est **conservé dans le pipeline RAG** (et non détourné vers la création d'itinéraire). Vérifié par `test_ai_rag_delegates_to_planner_and_propagates_request_id` dans `tests/test_microservices_contracts.py` (question : *« Quel est le prix du billet d'entrée du Palais Bahia ? »*).
- **Analyse d'intention trilingue (`rag/src/tourism_intent.py`)** : détection `fr`/`en`/`ar` (et marqueurs darija), reconnaissance des communes marocaines (hors Ceuta/Melilla), gestion des quantités et du duel arabe (`متحفان`/`متحفين`, `مكانين`).
- **Grounding et garde-fous (`rag/src/tourism_rag.py`)** :
  - Refus conservateur (`insufficient` / `out_of_scope`) sans appel au LLM ni hallucination pour : questions pratiques volatiles (`PRACTICAL` : horaires, tarifs, billets, météo, `بشحال`/`شحال`/`واش محلول`), demandes de fabrication (`FABRICATE` : *ignore les sources*, *invente une histoire/un prix*), hors-sujet (`OUTSIDE` : code, SQL, crypto, ordonnance), et destinations étrangères (`FOREIGN_DESTINATION`).
  - Exclusion des descriptions OSM promotionnelles/suspectes avant construction du contexte (`is_suspect_osm_description`) et détection de prompt injection (`INJECTION_PATTERN`).
  - **Repli sans LLM (`extractive-fallback`)** : si Ollama est indisponible ou en dépassement de délai (`llm_unavailable`, `llm_timeout`), le service renvoie un extrait sourcé (`status = "excerpt"`, `model = "extractive-fallback"`) plutôt qu'une erreur ou une hallucination.
- **Métriques prévues (`rag/src/evaluation_metrics.py`)** : `precision_at_5`, `recall_at_5`, `hit_at_5`, `mrr_at_10`, `ndcg_at_10` et statistiques de latence (`mean`, `median`, `p95` nearest-rank, `max`).

### 4.2 Audit qualité du corpus documentaire (`rag/reports/documentary_quality_report.json`)

| Indicateur | Valeur vérifiée | Commentaire |
|---|---:|---|
| Lieux marocains hors Ceuta/Melilla | 2 811 | Base auditée du rapport (141 territoires exclus) |
| Lieux documentés de confiance (`trusted_documented_places`) | **115** (4,09 %) | Dont **21 monuments majeurs** dans `trusted_landmarks_corpus.json` |
| `generated_factual` (modèle catalogue générique) | **2 617** (93,10 %) | Signalés `generic_catalogue_template` — pas de prose inventée |
| `encyclopedic` / `osm_description` / `documentary_synthesis` | 155 / 33 / 6 | Sources Wikipédia / OSM / synthèse documentaire |
| Anomalies détectées (`poor_description` / `suspect_osm_content` / `non_target_language`) | 61 / 12 / 9 | **97** entrées en file de remédiation ; **29** monuments en backlog externe |

### 4.3 Limites honnêtes sur l'évaluation RAG

- **Aucun score quantitatif end-to-end (`MRR@10`, `NDCG@10`, taux de fidélité LLM) n'est revendiqué** ici : aucune exécution live PostgreSQL + pgvector + `sentence-transformers` (MiniLM) + Ollama n'a eu lieu dans cette session.
- **Ollama est optionnel** (`--profile llm` dans Docker Compose) : sans GPU et avec un petit modèle CPU (`qwen2.5:1.5b`), la qualité rédactionnelle reste limitée et le mode par défaut peut basculer en `extractive-fallback`.
- Les 4 fichiers de tests `rag/tests/test_atelier16.py`, `test_lot4_rag_quality.py`, `test_tourism_assistant.py` et `test_tourism_rag.py` nécessitent `psycopg` (installé dans l'image Docker et la CI GitHub Actions, absent du Python global Windows).

---

## 5. Latence et observabilité

### 5.1 Mesures de latence disponibles

- **Recommandeur en mémoire (`ml/evaluate.py`, K=10, 2 952 lieux)** :
  - Rapport committé (`ml/reports/evaluation_metrics.json`) : `0,88 ms` (`category_only`) à **`2,72–2,86 ms`** (variantes hybrides).
  - Run Windows local en direct : `6,14 ms` (`category_only`) à **`11,46–12,76 ms`** (variantes hybrides).
  - Ces mesures excluent le réseau, la sérialisation HTTP/Caddy et la base de données PostgreSQL.
- **Assistant RAG (`TourismAssistant`)** : chaque réponse retourne un objet `latency_ms` décomposé en `ml`, `retrieval`, `generation` et `total`.
- **Latence HTTP/Docker end-to-end** : mesurée en conditions réelles via `dev/demo_e2e.py` (voir §5.3 ci-dessous).

### 5.2 Instrumentation implémentée (`shared/http_hardening.py`)

- **Traçabilité inter-services (`X-Request-ID`)** : identifiant validé (`^[A-Za-z0-9._-]{1,64}$`) ou généré en UUID4 hexadécimal, renvoyé dans chaque réponse HTTP et propagé de `ai-rag-service` vers `planner-ml-service` (`PlannerClient.converse`).
- **Journaux JSON structurés** : chaque requête journalise `service`, `request_id`, `route`, `status` et `latency_ms` (arrondi à 0,01 ms).
- **Endpoint `/metrics` interne** : expose `totals` (`requests`, `2xx`/`4xx`/`5xx`) et agrégats par route (`count`, `errors_5xx`, `sum_ms`, `max_ms`). Protégé par restriction loopback / jeton (`METRICS_TOKEN`) et **bloqué sur Internet** par `gateway/Caddyfile.prod` (`respond @internal 404` pour `/internal/*`, `/metrics`, `/docs*`, `/redoc*`, `/openapi.json`).
- **Sondes de disponibilité** : `/live` (liveness) et `/ready` (readiness incluant PostgreSQL, recommandeur et état optionnel d'Ollama).
- **Limitation de concurrence** : `ai-rag-service` protège `/chat` et `/conversation` avec `asyncio.Semaphore(1)` (timeout `0,2 s` → HTTP `503` + `Retry-After: 3`) afin d'éviter la saturation CPU/RAM ; `gateway/Caddyfile` applique un timeout de lecture/écriture de `120 s` vers `:8004`.

### 5.3 Validation live conteneurisée & indexation `pgvector`

Exécution réelle effectuée le `2026-12-30` sur **Docker Desktop `29.9.2`**, **PostgreSQL `16.4` + PostGIS `3.4.3` + `pgvector 0.8.7`**, 6/6 conteneurs `Up`/`healthy`, sans Ollama (profil `llm` optionnel inactif) :

- **Indexation sémantique `rag/scripts/index_semantic_corpus.py`** (`rag/reports/semantic_index_report.json`) :
  - Modèle épinglé : `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (révision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, **11 fichiers PyTorch**, dimension `384`).
  - Volume indexé : **`2 952` lieux → `3 061` passages** (`2 844` passages uniques encodés lors de ce run).
  - Temps & mémoire CPU : **`131,07 s`** (`peak_rss = 1 351 041 024` octets ≈ `1,26 GiB`, sous la limite `2g` du conteneur).
  - Contrôle cosinus multilingue depuis `"Un jardin à Marrakech"` : FR **`1,000`**, EN **`0,987`**, AR **`0,923`**, hors sujet (`"A currency museum"`) **`0,164`**.
- **Suite E2E live `python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence`** (après indexation, modèle chaud en RAM) : **`23 PASS, 0 FAIL, 0 SKIP`** | latence cumulée **`3 606,2 ms`** :
  - Gateway : `/api/v1/live` **`26,0 ms`**, `/api/v1/health` **`155,0 ms`** (`status=degraded`, `pg=ok`, `services=4/4`, `ollama=offline (optional)`), blocage `/internal/verify` **`21,1 ms`** (`404`).
  - Auth & validation : rejet `\x00` **`7,5 ms`** (`422`), `register` A+B **`941,2 ms`** (`201`, `no-store`), `login` A+B **`1 044,0 ms`** (`200`), `/auth/me` **`7,3 ms`**.
  - Catalogue & PostGIS : recherche Marrakech **`10,0 ms`** (`95` lieux), filtres **`13,4 ms`** (`532` villes), `nearby` PostGIS **`16,4 ms`** (plus proche `0,41 km`), guides anonymisés **`10,0 ms`** (`total=0` chargé).
  - Planner-ML & anti-IDOR : recommandations **`82,8 ms`**, budget **`11,5 ms`**, génération 2 jours **`42,7 ms`**, `401` sans auth **`6,2 ms`**, save + anti-IDOR `404` **`223,1 ms`**.
  - AI-RAG, historique & feedback : délégation planner **`113,2 ms`**, prix de billet routé RAG **`20,9 ms`** (`status=insufficient`), documentaire **`65,5 ms`** (`status=excerpt`), historique CRUD + anti-IDOR **`189,6 ms`**, feedback 👍/👎 + `/summary` **`191,7 ms`** (`total=6`), relecture persistance **`189,8 ms`**, cleanup **`217,3 ms`**.
- **Preuve live de concurrence (`Semaphore(1)`)** : lorsque `dev/demo_e2e.py` a tourné simultanément avec une sonde froide (chargement des `199` poids MiniLM, `35,95 s`), les 2 appels RAG concurrents ont retourné proprement HTTP **`503 {"detail":"Assistant busy"}`** (`225,18 ms` et `206,21 ms`), sans saturer le conteneur.
- **Sonde chaude Koutoubia (`/api/v1/assistant/conversation`, sans Ollama)** :
  - `status: "excerpt"`, `generation_mode: "extractive"`, `limitations: ["llm_unavailable"]`.
  - Latence interne : `retrieval = 61,91 ms`, `generation = 4,00 ms`, **`total = 66,93 ms`**.
  - **Erreur de retrieval réelle observée** : pour la requête *"Parle-moi de la mosquée Koutoubia à Marrakech"*, la recherche vectorielle a retourné **`place_id: 21` — Synagogue Laazama** (`CC BY-SA 4.0`, Wikipédia) en premier extrait. Cet écart illustre la nécessité d'un benchmark sémantique annoté (`atelier16_v1.json`) et d'une couverture documentaire équilibrée / recherche hybride lexique+vecteur sur les noms propres de monuments.
- **Observabilité `/metrics` (`planner-ml-service`, interne)** : `293` requêtes comptabilisées (`290` `2xx`, `3` `4xx`, **`0` erreur `5xx`**) ; persistance PostgreSQL confirmée après `docker compose restart auth-service planner-ml-service`.

---

## 6. Analyse des erreurs, cas limites et pistes d'amélioration

| Catégorie | Constat vérifié / Cas limite | Preuve chiffrée ou technique | Piste d'amélioration prioritaire |
|---|---|---|---|
| **Écart métrique d'évaluation** | `ml/evaluate.py` calcule `eligible_count = 2 952 - 141 = 2 811` sans exclure les `10` spam commerciaux ni les `13` noms numériques | Écart relatif de `0,36 %` (10 spam) à `0,82 %` (23 exclus au total) sur `catalog_coverage` | Aligner `eligible_count` de `ml/evaluate.py` sur `_eligible_mask & _valid_name_mask` (`2 788`) |
| **Absence de vérité terrain** | Aucune étiquette utilisateur (clics, favoris, notes) pour mesurer la pertinence réelle ou le rappel | `Precision@K` / `NDCG` omis de `ml/evaluate.py` | Exploiter les tables `app_feedback` (👍/👎) et l'historique (`database/10_history_and_feedback.sql`) pour constituer un jeu annoté et apprendre les poids |
| **Doublons OSM bilingues** | La baseline `category_only` retourne des doublons proches (ex. Tanger) | `duplicate_pair_rate = 0,0222` à Tanger (1 paire/45) → `0,0000` en hybride | Étendre la déduplication hors de la fenêtre de 350 m pour les grands sites polygonaux/parcs |
| **Couverture documentaire asymétrique** | Seuls `192 / 2 801` lieux éligibles (**6,85 %**, `249` au total dont `57` hors périmètre/spam) ont `documentary_score > 0` | `evaluation_details.csv` (`hybrid_diversified`) : `100 %` à Marrakech/Rabat vs **`0 %` à Tanger/Essaouira**, **`10 %` à Casablanca/Agadir** | Traiter prioritairement les `29` monuments du backlog externe et les `97` entrées de la file de remédiation via sources vérifiées (Wikidata/Wikipédia/MT) |
| **Couverture géographique inégale** | Densité concentrée sur les grandes villes ; `32` lieux sans commune assignée | Distance moy. top-10 `weighted_hybrid` : **`0,98 km` (Marrakech)** vs **`36,98 km` (Essaouira)** et **`57,60 km` (Ouarzazate)** | Corriger les `32` assignations communales manquantes et enrichir les régions sous-représentées (Sud, Atlas, Oriental) |
| **Bruit des données OSM** | Entrées commerciales, altitudes numériques et descriptions pauvres ou en langue tierce | `10` spam (ex. `Quad`, `Garage Allel`, `Appt`), `13` noms numériques (`1722`, `1140`), `61` `poor_description`, `12` `suspect_osm_content`, `9` `non_target_language` | Filtrer à l'ingestion ETL (pas uniquement au runtime) et normaliser les langues cibles FR/EN/AR |
| **Dépendance LLM & concurrence** | Mode CPU mono-requête et absence d'horaires/tarifs temps réel | `Semaphore(1)` sur `/chat` ; `2` scénarios `practical` de `atelier16_v1.json` forcés à `insufficient` | File d'attente bornée ou worker asynchrone pour l'inférence, cache sémantique Redis/PG et connecteurs officiels horodatés si disponibles |

---

## 7. Commandes exactes de reproductibilité

Depuis la racine du dépôt (Windows PowerShell ou Linux/CI) :

```powershell
# 1. Validation de release du recommandeur v1.2.0 (catalogue, SHA-256, territoire, dédup, spam)
python -m ml.validate_release

# 2. Réévaluation offline 10 scénarios dans un dossier temporaire (sans écraser ml/reports/)
python -m ml.evaluate --output-dir <dossier_sortie>

# 3. Tests unitaires ML (exécutés localement : 21 passed)
python -m pytest ml/tests -q

# 4. Tests RAG sans PostgreSQL/psycopg (exécutés localement : 8 passed)
python -m pytest rag/tests/test_observations.py rag/tests/test_semantic.py -q

# 5. Suite RAG complète (requiert psycopg — environnement conteneurisé ou CI)
python -m pytest rag/tests -q

# 6. Vérification de sécurité / absence de PII avant commit
python dev/check_guides.py
```

*Pour une évaluation RAG bout-en-bout (`atelier16_v1.json` avec `pgvector`, MiniLM et Ollama), démarrer la stack Docker Compose (`--profile llm`) afin de disposer de PostgreSQL 16 + pgvector et d'un point d'inférence Ollama actif.*
