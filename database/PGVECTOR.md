# Atelier 13 — pgvector

Le service `db` utilise `database/Dockerfile.pgvector`. L’image finale repose sur
`postgis/postgis:16-3.4` et reçoit la bibliothèque et les scripts SQL de l’image
officielle pgvector 0.8.7 pour PostgreSQL 16. Compose cible `linux/amd64`,
l’architecture de l’image initiale, et monte le volume persistant
`smarttourism-morocco_smarttourism_pgdata`.

Depuis la racine du projet, après vérification d’une sauvegarde et du montage,
reconstruire puis démarrer le seul service PostgreSQL.

```sh
docker compose -p smarttourism-morocco build db
docker compose -p smarttourism-morocco up -d --no-deps --no-build --wait db
docker exec smarttourism-db psql -X -v ON_ERROR_STOP=1 -U smarttourism -d smarttourism -c 'CREATE EXTENSION IF NOT EXISTS vector;'
docker exec -i smarttourism-db psql -X -U smarttourism -d smarttourism < database/check_pgvector.sql
```

Le contrôle SQL vérifie les 2 952 lieux et compare deux vecteurs. Il exécute
également un calcul PostGIS et annule la transaction de test avec `ROLLBACK`.
Lors de l’installation, PostgreSQL 16.4, PostGIS 3.4.3 et pgvector 0.8.7 ont
fonctionné ensemble.
