# SmartTourism Morocco — Atelier 18

## Atelier 21 — Catalogue et fiches

Depuis la racine, arrêter l’ancien lanceur avec Ctrl+C puis exécuter
`bash dev/start_mobile_local.sh`. Relancer également FastAPI afin que
`GET /api/v1/places/filters` soit disponible. Cette route renvoie les
catégories et villes confirmées du catalogue. Le résumé facultatif
`description_excerpt` provient du corpus existant.

Explorer accepte les critères transmis par l’accueil, attend 350 ms
après une saisie et permet de cumuler les filtres. La liste affiche
20 résultats par requête. « Afficher plus de lieux » charge la suite ;
la liste annule les requêtes obsolètes et déduplique les lieux par ID.
Tirer vers le bas remet la pagination au début.

Une fiche utilise la description, les sources et les coordonnées
réellement disponibles. « Voir sur la carte » ouvre Google Maps via un
lien externe. « Partager le lieu » utilise la feuille de partage native.
L’onglet Carte conserve son écran d’entrée.

Validation HTTP depuis `mobile/`, après démarrage de l’API :

```sh
EXPO_PUBLIC_API_URL=http://IP_PRIVEE_DU_MAC:8001 node --experimental-strip-types scripts/verify-catalogue.mjs
```

Essai Expo Go : depuis l’accueil, toucher « Musées », rechercher Rabat,
effacer les filtres, charger deux pages, ouvrir une fiche, tester la carte
externe et le partage, puis revenir à la liste. Refaire le parcours en invité
et connecté. Les actions natives restent à vérifier sur appareil physique.

Résultats sur le Mac : 2 952 lieux, 12 catégories, 7 villes confirmées,
40 résultats distincts sur les deux premières pages. Bahia : 1 ; Rabat :
13 ; Musées : 136 ; Jardins : 132 ; Musées à Rabat : 5. La recherche
improbable était vide et l’identifiant inexistant a renvoyé HTTP 404.
TypeScript, 22 tests mobiles, 101 tests Python, 20/20 contrôles Expo Doctor
et les exports Hermes iOS/Android ont réussi.

## Atelier 20 — Accueil

- L’accueil utilise la session actuelle pour saluer le visiteur et ouvre
  le profil sans changer les règles d’authentification.
- La recherche transmet un nom ou une ville prise en charge à Explorer.
  Les filtres utilisent les catégories exactes de FastAPI. Explorer affiche
  les huit premiers résultats de la requête et son total.
- « À découvrir » charge quatre résumés et leurs fiches pour les extraits.
  Une fiche indisponible laisse la carte de base consultable. Le geste
  de rafraîchissement relance la vérification des services et la sélection.
- Le visuel du Haut Atlas est une illustration générée fournie localement.
  Les fiches restent textuelles comme le contrat de FastAPI.

La sonde HTTP se lance depuis `mobile/`, en reprenant l’origine affichée
par le lanceur :

```sh
EXPO_PUBLIC_API_URL=http://IP_PRIVEE_DU_MAC:8001 node --experimental-strip-types scripts/verify-home.mjs
```

Validation sur le Mac : 17 tests mobiles, TypeScript et 20/20 contrôles
Expo Doctor. FastAPI a renvoyé les quatre fiches initiales, le Palais Bahia,
13 résultats pour Rabat et des résultats pour les quatre catégories.
Sur iPhone, scanner le QR du lanceur, essayer en invité puis connecté,
rechercher Rabat et Bahia, sélectionner Musées, ouvrir une fiche et
revenir à l’accueil. Tirer vers le bas pour vérifier le rafraîchissement.

Pour lancer en une commande le backend avec authentification et Metro
sur le Wi-Fi privé, exécuter `bash dev/start_mobile_local.sh` depuis la
racine du projet. Le script détecte l’IPv4 du Mac. Le QR du terminal
correspond à cette session de lancement.

Le socle mobile utilise Expo SDK 58, React Native, TypeScript et Expo Router.
Les routes sont dans `app/`. Les composants, couleurs et typographies sont
dans `src/ui/`, les types FastAPI dans `src/types/` et le client HTTP dans
`src/services/`. Le lockfile fixe les dépendances installées.

Accueil vérifie la santé de FastAPI. Explorer affiche un aperçu de huit lieux
et ouvre la fiche du lieu par son identifiant. Carte, Suggestions et Assistant
sont des points d’entrée pour les ateliers suivants.

## Ouvrir sur iPhone ou Android

1. Relier le Mac et le téléphone au même Wi-Fi privé, avec les connexions
   entre appareils autorisées. Récupérer l’adresse IPv4 privée du Mac dans les
   réglages réseau. Sur macOS, `ipconfig getifaddr en0` peut également fonctionner
   si le Wi-Fi utilise cette interface.
2. Dans un terminal depuis la racine, configurer l’accès PostgreSQL selon
   [le guide du backend](../backend/README.md). Démarrer FastAPI sur cette IP
   privée dans un terminal distinct. Exemple si l’IP est `192.168.1.50` :

   ```sh
   .venv/bin/python -m uvicorn backend.app.main:app --host 192.168.1.50 --port 8000 --workers 1 --no-access-log
   ```

3. Depuis `mobile/`, utiliser le même hôte pour le client. L’adresse
   peut aussi être définie dans un fichier `.env` ignoré par Git, en suivant
   `.env.example`. Cette valeur est intégrée au bundle et doit rester publique.

   ```sh
   npm ci
   EXPO_PUBLIC_API_URL=http://192.168.1.50:8000 npm start -- --go --lan
   ```

4. Installer Expo Go compatible avec SDK 58. Sur iPhone, ouvrir le code QR
   Metro avec l’appareil photo. Si Expo Go le demande, utiliser le même compte
   Expo gratuit dans l’app et dans la CLI (`npx expo login`). Sur Android,
   ouvrir le QR avec Expo Go.
5. Vérifier la carte de connexion sur l’accueil. Sur téléphone, `localhost`
   pointe vers le téléphone. Diagnostiquer le LAN en essayant d’ouvrir
   `http://192.168.1.50:8000/api/v1/health` depuis le navigateur du téléphone.
   Vérifier le pare-feu du Mac et l’autorisation « Réseau local » d’Expo Go
   sur iOS si la connexion échoue.

L’URL HTTP ci-dessus sert au développement LAN. Les ports Metro et FastAPI
restent réservés au réseau de confiance. Le client ne contient ni identifiants
PostgreSQL ni configuration Ollama.

## Vérifications

### Authentification sur téléphone

Appliquer la migration et démarrer l’API avec [le guide auth](../backend/AUTH.md).
Pour un essai sur Wi-Fi privé, lier Uvicorn à l’IP privée du Mac et utiliser
un compte jetable. Par exemple, si l’API est sur le port 8001 et l’IP
privée est `192.168.1.50` :

```sh
EXPO_PUBLIC_API_URL=http://192.168.1.50:8001 EXPO_PUBLIC_ALLOW_INSECURE_AUTH=true npm start -- --go --lan
```

Ce réglage HTTP d’authentification fonctionne uniquement dans Expo en
mode développement et vers une IPv4 privée ou la boucle locale. Pour
une utilisation hors test local, servir l’authentification en HTTPS et
laisser ce réglage absent. Les variables Expo restent publiques.

Ouvrir le QR avec Expo Go, essayer le mode invité et ouvrir le profil,
puis créer un compte et se connecter. Fermer puis rouvrir l’application
pour vérifier la session restaurée. Depuis le profil, se déconnecter
et rouvrir l’application pour vérifier l’accueil. Tester également en
coupant le Wi-Fi. Si une déconnexion s’effectue sans réseau, l’application
efface le jeton local et signale que la révocation serveur n’a pas été
confirmée. Le refresh est conservé dans SecureStore et associé à l’origine
FastAPI. L’accès reste en mémoire. Le mode invité reste disponible sans
jeton. Le stockage persistant d’authentification est prévu pour iOS et Android.

```sh
npm run typecheck
npm test
npm run check:expo
EXPO_PUBLIC_API_URL=http://127.0.0.1:8000 npm run verify:api
```

La dernière commande vérifie depuis le Mac l’état FastAPI, l’aperçu de
catalogue et une fiche. La boucle locale est adaptée à ce contrôle sur le
Mac. L’essai sur téléphone utilise l’IP privée expliquée ci-dessus.

### Résultats de l’atelier

Environnement vérifié : Node.js 22.17.0, npm 10.9.2, Expo 58.1.1,
React Native 0.88.2, React 19.3.0, Expo Router 58.1.1 et TypeScript 6.0.3.
TypeScript, les trois tests et le contrôle Expo des versions ont réussi.
Metro a démarré sur le port 8081 et les deux bundles Hermes iOS et Android
ont été exportés. FastAPI a répondu sur le Mac avec le statut `ok`,
2 952 lieux, huit résultats dans l’aperçu et la fiche numéro 1.
Le simulateur iOS n’était pas disponible via les outils Xcode de cette
machine. L’ouverture sur un téléphone physique reste à vérifier sur le LAN.

## Atelier 22 — Carte et lieux à proximité

L’onglet **Carte** utilise `react-native-maps` (licence MIT) avec Apple Maps
sur iOS et Google Maps sur Android. Expo Go SDK 58 intègre les modules natifs
`react-native-maps` et `expo-location`. Pour cet essai dans Expo Go, aucune
clé personnelle, facturation ou development build n’est nécessaire. Le fond
de carte dépend du réseau et du fournisseur. Une future version Android
distribuée hors Expo Go devra configurer sa propre clé Google Maps.

Depuis **Carte**, zoomez, déplacez la carte et choisissez une catégorie ou
**Toutes les catégories**. Touchez un marqueur, puis **Voir la fiche**. Depuis
une fiche, **Afficher dans SmartTourism** recentre la carte sur le lieu.

**Me localiser** demande la permission au premier plan et relève une seule
position. **Près de moi** utilise cette position pour rechercher dans un rayon
de 5, 15 ou 30 km. Les distances sont calculées à vol d’oiseau par PostGIS.
L’application garde la position en mémoire et la transmet à l’API pour les
requêtes de proximité. Une permission refusée laisse la carte consultable.

`GET /api/v1/places/map` accepte `south`, `west`, `north`, `east`,
une `category` facultative et `limit` (1 à 100, 80 par défaut).
L’application demande au plus 60 marqueurs et attend 350 ms après un
changement de zone. Les requêtes obsolètes sont annulées. L’endpoint renvoie
les lieux les plus proches du centre de la zone parmi ceux qui s’y trouvent.
Les zones de plus de 35° en latitude ou 40° en longitude et celles qui
traversent l’antiméridien ne sont pas interrogées.

Pour essayer sur iPhone, arrêtez l’ancienne session SmartTourism dans son
terminal avec Ctrl+C afin de recharger aussi la nouvelle route FastAPI. Sur
le Mac, avec Docker Desktop ouvert et l’iPhone sur le même Wi-Fi privé :

```bash
cd /Users/mac/SmartTourism-Morocco
(cd mobile && npm ci)
bash dev/start_mobile_local.sh
```

Scannez le nouveau QR avec l’appareil photo et ouvrez Expo Go. Testez d’abord
un marqueur et la navigation dans les deux sens, puis **Me localiser** et
**Près de moi**. Pour vérifier les routes avec des requêtes HTTP en mémoire
et la vraie base, sans démarrer un serveur supplémentaire :

```bash
PGPASSWORD="$(docker exec smarttourism-db printenv POSTGRES_PASSWORD)" \
  HF_HUB_OFFLINE=1 .venv/bin/python -m backend.verify_geo
```

Pour tester l’instance LAN déjà lancée, utilisez l’URL d’API affichée
par le script de démarrage :

```bash
.venv/bin/python -m backend.verify_geo --base-url http://ADRESSE_IP_DU_MAC:8001
```

À faible zoom, une pastille numérotée regroupe les lieux chargés dont les
marqueurs se recouvriraient. Touchez-la pour choisir un lieu ou zoomer sur le
groupe. Le nombre indique les lieux chargés dans ce groupe, dans la limite de
60 résultats par zone. Des lieux aux mêmes coordonnées restent accessibles
séparément dans la liste du groupe.

## Atelier 22.5 — Organiser mon voyage

L'accès rapide **Organiser mon voyage** ouvre une navigation secondaire vers
les hébergements, agences, guides et statistiques issus des fichiers officiels
déjà importés. Ces données sont historiques : l'interface affiche leur source,
leur année ou période lorsqu'elle existe et demande de vérifier l'ouverture,
l'activité, l'agrément et les coordonnées actuels. Elle ne propose ni prix,
ni réservation, ni disponibilité.

Les listes acceptent la recherche, les filtres réellement présents dans les
données et une pagination de 20 lignes. Les liens téléphone et courriel ne
sont proposés que lorsqu'une coordonnée publiée existe.

### Points d'intégration IA futurs

Les routes `/api/v1/travel/*` constituent une source structurée distincte du
catalogue de lieux. Le moteur de recommandation pourra ultérieurement utiliser
ville, province et catégorie comme contraintes, mais devra exclure ces
annuaires historiques de tout signal de disponibilité ou de qualité actuelle.
L'assistant RAG pourra citer `source_file`, `reference_year`, `recorded_year`,
`year` ou `period` avec `freshness_note`. Les statistiques ne doivent jamais
servir de preuve de fréquentation actuelle sans une source plus récente. Aucun
embedding n'a été ajouté ou recalculé pendant cet atelier.

Vérification réelle du backend :

```sh
PGPASSWORD="$(docker exec smarttourism-db printenv POSTGRES_PASSWORD)" \
  HF_HUB_OFFLINE=1 .venv/bin/python -m backend.verify_travel
```

## Ateliers 23 et 24 — Suggestions et Assistant

**Suggestions** appelle le moteur hybride existant. Les préférences et la
position éventuellement autorisée restent en mémoire de session. Une ville
permet le cold start sans GPS. La distance est à vol d'oiseau et la justification
reprend uniquement les signaux réellement employés.

**Assistant** appelle le RAG local et garde la conversation uniquement dans
l'état React. Les sources et lieux cités sont affichés avec leur identifiant de
catalogue. Une réponse extractive ou limitée est étiquetée comme telle. Le rendu
arabe passe en RTL, sans prétendre à une qualité identique entre langues.

Pour la campagne réelle ML/RAG, PostgreSQL et Ollama doivent être démarrés :

```sh
PGPASSWORD="$(docker exec smarttourism-db printenv POSTGRES_PASSWORD)" \
  HF_HUB_OFFLINE=1 .venv/bin/python -m backend.verify_phase4
```

## Préférences et validation

Les menus de langue et de thème sont accessibles à l’accueil et au profil. AsyncStorage conserve
ui.language et ui.theme. Le choix manuel prime sur le système. Les styles sont préparés par palette,
puis sélectionnés à chaque changement sans réinitialiser l’état des composants.
Les filtres de ville reçoivent les alias du serveur et gardent la valeur canonique pour la requête.
Les textes sourcés et noms propres restent dans la langue fournie, sauf extrait vérifié disponible.

Les fiches associent OpenStreetMap par identifiant externe et une miniature Commons au jardin Majorelle
avec crédit, licence et remplacement neutre. La disponibilité réseau de l’image est à vérifier.
Consulter [la recette des appareils](../docs/MOBILE_ACCEPTANCE_CHECKLIST.md) et
[le bilan des tests](../docs/FINAL_PROJECT_AUDIT.md).
