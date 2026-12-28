# HomeOS — main_dashboard

Dashboard domotique auto-hébergé, pensé pour tourner en kiosque sur une tablette
murale et un Raspberry Pi. Interface Dash/Plotly à l'esthétique « cyberpunk »,
entièrement en français, qui agrège dans une seule page :

température et hygrométrie par pièce · humidité du sol des plantes · ouverture
des fenêtres · météo et prévisions · consommation électrique · lecteur musical
Plex · minuteurs de cuisine · supervision réseau et NAS · état de la machine ·
agent conversationnel · planification volets/fenêtres par modèle prédictif.

> **Aperçu** — dix onglets, un seul processus Python, aucune dépendance cloud
> hormis les API que vous configurez vous-même (OpenMeteo, Enedis, NextDNS).

---

## Sommaire

- [HomeOS — main\_dashboard](#homeos--main_dashboard)
  - [Sommaire](#sommaire)
  - [À quoi sert ce dépôt](#à-quoi-sert-ce-dépôt)
  - [Place dans l'écosystème HomeOS](#place-dans-lécosystème-homeos)
  - [Les dix onglets](#les-dix-onglets)
  - [Installation](#installation)
  - [Configuration](#configuration)
    - [Clés principales](#clés-principales)
    - [Déclarer une pièce et ses capteurs](#déclarer-une-pièce-et-ses-capteurs)
    - [Reprendre un ancien config.py](#reprendre-un-ancien-configpy)
  - [Utilisation](#utilisation)
    - [En production](#en-production)
  - [Profils homeOS](#profils-homeos)
  - [Modèles du moteur de confort](#modèles-du-moteur-de-confort)
  - [Déploiement Docker](#déploiement-docker)
    - [Dans homeOS (store du portail)](#dans-homeos-store-du-portail)
    - [Image publiée](#image-publiée)
  - [Architecture du code](#architecture-du-code)
    - [Principes de conception](#principes-de-conception)
  - [Détection d'anomalies](#détection-danomalies)
    - [Ce qui est donné au modèle](#ce-qui-est-donné-au-modèle)
    - [Deux choix qui méritent une explication](#deux-choix-qui-méritent-une-explication)
    - [Ce qu'affiche le panneau](#ce-quaffiche-le-panneau)
  - [Performance sur petit matériel](#performance-sur-petit-matériel)
  - [Tests](#tests)
  - [Limites connues](#limites-connues)
  - [Licence](#licence)

---

## À quoi sert ce dépôt

`main_dashboard` est **l'interface** de HomeOS. Il ne collecte presque rien
lui-même : il lit une base SQLite (`data/cache.db`) alimentée par un processus
séparé, `data_broker`, et se contente de la mettre en forme.

Cette séparation est le choix structurant du projet. Elle permet :

- de **redémarrer le dashboard sans perdre de données** — la collecte continue ;
- d'**ouvrir le dashboard depuis plusieurs postes** sans multiplier les
  connexions MQTT ni les appels aux API externes ;
- de garder l'interface **réactive sur un RPi 3**, puisqu'aucun callback n'attend
  jamais le réseau (voir [Performance](#performance-sur-petit-matériel)).

Quelques intégrations restent **directes**, parce qu'elles répondent à une action
de l'utilisateur et n'ont pas de sens en collecte de fond : Plex, le chatbot,
les minuteurs, le téléchargeur yt-dlp et le moteur de confort.

## Place dans l'écosystème HomeOS

```
                       ┌──────────────────────────┐
  MQTT / Zigbee2MQTT   │                          │
  OpenMeteo            │       data_broker        │   collecte, écrit
  Enedis               │        (port 8060)       │   ───────────────►┐
  NextDNS / nmap       │                          │                   │
  NAS Synology         └──────────────────────────┘                   │
                                                              ┌───────▼────────┐
                       ┌──────────────────────────┐           │ data/cache.db  │
  Plex ────────────────┤     main_dashboard       │ lit       │   (SQLite)     │
  Synology Chat  ──────┤       (port 8050)        │◄──────────┤                │
  yt-dlp / ONNX  ──────┤        ce dépôt          │           └───────▲────────┘
                       └──────────────────────────┘                   │
                                                                      │
                       ┌──────────────────────────┐           lit     │
                       │   extended_dashboard     │◄─────────────────-┘
                       │       (port 8070)        │
                       └──────────────────────────┘
```

Les trois services partagent le fichier `data/cache.db` (le `data/` de
data_broker, monté dans chacun) ; chacun a **son propre `config.yml`**, limité aux
clés qu'il utilise.

## Les dix onglets

| Onglet | Contenu | Source |
|---|---|---|
| **Accueil** | Météo extérieure, 3 capteurs au choix, lecteur musical, journal d'alertes, périphériques réseau | `cache.db` |
| **Capteurs** | Un panneau dépliable par pièce : température, hygrométrie, température ressentie, tendance sur 1 h, plantes, fenêtres, historique 24 h | `cache.db` |
| **Météo** | Conditions courantes, prévisions 7 jours, courbe horaire, comparaison intérieur/extérieur | `cache.db` (OpenMeteo via data_broker) |
| **Musique** | Lecteur Plex (lecture dans le navigateur), recherche, artistes, playlists, file d'attente, téléchargeur yt-dlp avec éditeur de tags ID3 | Plex (direct) |
| **Minuteurs** | Minuteurs multiples, presets classés par fréquence d'usage, alarme sonore et modal d'expiration | mémoire + `cache.db` |
| **Confort** | Plage de température souhaitée par pièce, puis inférence ONNX proposant un plan volets/fenêtres sur 24 h | modèle ONNX local |
| **Énergie** | Consommation Enedis : hier, mois en cours, mois précédent, barplot 30 jours et 13 mois, bascule kWh/€ | `cache.db` |
| **Réseau** | Appareils du LAN, statistiques NextDNS, volumes et santé du NAS, carte mondiale du trafic DNS | `cache.db` |
| **Système** | CPU, RAM, disque, température, uptime, état des services, scores d'anomalie par capteur | psutil + `cache.db` |
| **Chatbot** | Conversation avec un agent LangGraph via API REST, plus réception des messages Synology Chat | API externe |

Les onglets dont le service n'est pas configuré (`plex.token` ou
`synology_chat.webhook_url` vides, `energy.enabled: false`) affichent un panneau
d'aide expliquant quoi renseigner, au lieu d'une page vide ou d'une erreur.

## Installation

Prérequis : **Python 3.10+**, et `ffmpeg` si vous voulez le
téléchargeur audio de l'onglet Musique.

```bash
git clone <url-du-dépôt> main_dashboard
cd main_dashboard

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

mkdir -p config && cp config.example.yml config/config.yml
$EDITOR config/config.yml  # cf. section Configuration

HOMEOS_CONFIG_FILE=config/config.yml python app.py   # http://<machine>:8050
```

`data_broker` doit tourner en parallèle et écrire dans le **même**
`data/cache.db`, sans quoi tous les indicateurs resteront à `--` / `DOWN`. Le
dashboard démarre quand même : il affiche l'absence de données plutôt que de
refuser de se lancer.

## Configuration

Les réglages vivent dans **`config.yml`**, décrit par **`config.schema.json`** ;
le modèle commenté est **`config.example.yml`**, qui sert aussi de valeurs par
défaut. `config.py` n'est plus un fichier de réglages mais le **chargeur**
(versionné) : il lit `config.yml` avec `homeos_config.py` (copié du portail) et
pose les anciennes constantes (`HOME_NAME`, `ROOMS`, `PLEX_TOKEN`…) pour le code
qui fait `import config as CFG`.

- **Emplacement** : `HOMEOS_CONFIG_FILE`, sinon `/app/config/config.yml` (dossier
  `config/` monté en lecture seule par homeOS-deployer). Dans homeOS, il s'édite
  depuis le portail : *Installés → main_dashboard → Configuration*.
- **Fichier absent** : le dashboard démarre avec les défauts et le signale
  (avertissement `homeos_config`).
- **Fichier invalide** (YAML cassé, clé inconnue, mauvais type) : message clair
  avec le chemin de la clé, puis arrêt (code 3, gunicorn ne relance pas le
  worker en boucle) — pas de trace Python :

  ```
  Configuration invalide, démarrage impossible :
  /app/config/config.yml : config invalide
    alerts.temp_mni : clé inconnue
    plex.port : « abc » n'est pas un entier
  ```
- **Déploiement** : les variables posées par le deployer priment sur le fichier —
  `HOMEOS_MQTT_HOST` / `HOMEOS_MQTT_PORT` (`mqtt.host` / `mqtt.port`),
  `HOMEOS_PUBLIC_PORT` (`server.port`, port annoncé au portail), et, lues
  directement par les SDK, `HOMEOS_PUBLIC_HOST`, `HOMEOS_PUBLIC_URL`,
  `HOMEOS_HOST_LABEL`, `HOMEOS_PORTAL_URL`.
- **Secrets** (`plex.token`, `synology_chat.*`, `models.push_token`,
  `mqtt.password`) : marqués `x-homeos-secret` dans le schéma, masqués par le
  portail. `config.yml` n'est jamais commité (`.gitignore`).

### Clés principales

| Clé | Rôle |
|---|---|
| `home.name` | Libellé de la barre supérieure et du titre de l'onglet |
| `geo.latitude`, `geo.longitude`, `geo.label` | Position solaire du moteur de confort — doit correspondre à data_broker ; étiquette de la page Météo |
| `server.host`, `server.port`, `server.debug` | Serveur de développement (`python app.py`) ; `server.port` est aussi le port annoncé |
| `intervals_ms.*` | Cadence de rafraîchissement de chaque famille de callbacks |
| `plex.*` | Serveur Plex ; `plex.token` vide désactive l'onglet Musique |
| `energy.enabled`, `energy.price_kwh` | Onglet Énergie — c'est data_broker qui interroge Enedis : aucun jeton Enedis ici |
| `synology_chat.*`, `chatbot.api_url` | Agent conversationnel ; `synology_chat.token` protège `/webhook/chat` |
| `alerts.*` | Seuils de couleur et d'alerte (température, hygrométrie, humidité du sol, frigo/congélateur) |
| `comfort.n_candidates` | Plannings évalués par calcul du moteur de confort |
| `models.push_token` | Jeton de `POST /api/models` (envoi des modèles par le lab) ; vide = route désactivée |
| `mqtt.*` | Broker de l'annonce au portail (le deployer impose hôte et port) |
| `rooms`, `zigbee_devices` | **Doivent correspondre à la config de data_broker** |

### Déclarer une pièce et ses capteurs

`rooms` décrit ce que l'interface affiche ; `zigbee_devices` fait le lien avec
les noms publiés par Zigbee2MQTT.

```yaml
rooms:
  - id: salon
    name: Salon
    color: green
    sensors:
      - {id: salon-temp, label: Température, default: "--°C", color: green, source: "SNZB-02P · Zigbee2MQTT", home_slot: 1}
      - {id: salon-hygro, label: Hygrométrie, default: "-- %", color: green, source: "SNZB-02P · Zigbee2MQTT"}
      - {id: arum-salon, label: Arum, default: "-- %", color: green, source: "SGS01Z · Zigbee2MQTT"}
      - {id: salon-fenetre-1, label: Fenêtre 1, default: "--", color: green, source: "SNZB-04 · Zigbee2MQTT"}
  - id: cuisine
    name: Cuisine
    color: green
    sensors:
      - {id: cuisine-temp, label: Température, default: "--°C", source: "SNZB-02P · Zigbee2MQTT"}
      - {id: frigo-temp, label: Frigo, default: "--°C", source: "SNZB-02LD · Zigbee2MQTT", kind: furniture}

zigbee_devices:
  TH4_salon:         {type: snzb02p, room: salon}
  TH9_cuisine:       {type: snzb02p, room: cuisine}
  TH10_frigo:        {type: snzb02ld, room: frigo}      # capteur "furniture"
  MOIST3_arum-salon: {type: sgs01z, plant: arum-salon}
  OPN4_salon:        {type: snzb04, window: salon-fenetre-1}
```

Par capteur, seuls `id` et `label` sont obligatoires ; `color` reprend celle de
la pièce, `default` vaut `--`, `home_slot` 0 et `kind` `room`.

Quatre conventions à retenir :

- le suffixe de l'identifiant détermine la mesure lue : `-temp` → température,
  `-hygro` → humidité, `-lux` → luminosité ;
- un capteur référencé sous `"plant"` ou `"window"` dans `ZIGBEE_DEVICES` migre
  automatiquement dans la sous-section dépliable correspondante de la pièce ;
- `home_slot` (`1`, `2` ou `3`) place le capteur sur la page d'accueil ; `0` ou
  absent = pas affiché ;
- `kind` vaut `room` par défaut. Un capteur `furniture` mesure un meuble (frigo, congélateur…) et non l'ambiance : il
  s'affiche côte à côte sous les capteurs de la pièce, sans température
  ressentie, et n'apparaît pas sur les graphes 24h. Son entrée `zigbee_devices`
  doit porter `room` = préfixe de son identifiant (`frigo-temp` → `frigo`),
  sinon ses relevés écraseraient ceux de la pièce qui l'héberge. Les seuils
  `alerts.fridge` / `alerts.freezer` déclenchent une alerte accueil si
  `frigo-temp` / `congelateur-temp` passent au dessus.

Les couleurs sont des clés de la palette définie dans `modules/theme.py`
(`cyan`, `green`, `yellow`, `red`, `orange`, `cyan_dim`…) ; le schéma refuse les
autres.

### Reprendre un ancien config.py

Pour la bascule, `tools/convert_config.py` convertit l'ancien `config.py`
(partagé avec data_broker et extended_dashboard) en `config.yml` :

```bash
python tools/convert_config.py ancien/config_dashboard.py config/config.yml
```

Seules les constantes lues par ce dashboard sont reprises (les clés NextDNS, NAS…
sont ignorées) ; `ENEDIS_TOKEN` + `ENEDIS_PRM` deviennent `energy.enabled: true`
sans que le jeton soit recopié. Le fichier produit contient des secrets : il est
écrit en `0600`. Code de sortie 2 si le résultat ne respecte pas le schéma
(erreurs listées, fichier écrit quand même pour correction). L'ancien module est
exécuté (`runpy`) : ne convertir qu'un fichier de confiance.

## Utilisation

Naviguez entre les onglets par la barre horizontale. Quelques points non
évidents :

- **Capteurs** — cliquez sur le nom d'une pièce pour la replier. Une flèche
  ↑ / ↓ / = compare la valeur courante à la moyenne de la dernière heure. Un tag
  `OUTDATED` apparaît au-delà de 15 min sans mise à jour (jaune), puis 3 h (rouge).
- **Musique** — la lecture se fait dans le navigateur, pas sur le serveur. Un
  clic sur une piste l'insère juste après le morceau en cours ; `▶` la joue
  immédiatement, `+` l'ajoute en fin de file.
- **Confort** — réglez les plages de température, puis **CALCULER**. L'inférence
  prend plusieurs secondes sur RPi : le bouton affiche « inférence en cours » et
  le résultat est mémorisé 10 minutes. Nécessite un modèle `limited.onnx`
  (voir [Modèles du moteur de confort](#modèles-du-moteur-de-confort)).
- **Énergie** — le bouton bascule entre kWh et euros ; le trait pointillé marque
  le 75ᵉ percentile.
- **Minuteurs** — les presets se classent d'eux-mêmes par fréquence d'usage.

### En production

`python app.py` démarre le serveur de développement de Werkzeug, qui le signale
d'ailleurs dans les logs. Pour un usage permanent, servez l'objet WSGI avec
gunicorn :

```bash
gunicorn app:server -b 0.0.0.0:8050 -w 1 --timeout 300
```

**Un seul worker** (`-w 1`) : le processus détient les minuteurs en mémoire, la
file d'attente Plex et les jobs yt-dlp en cours. Un second worker aurait son
propre état et une requête sur deux verrait des données différentes.

## Profils homeOS

Le dashboard adopte les profils du portail (sans mot de passe, à la Netflix ;
détail dans `portal/README.md`, section *Profils*) :

- la page charge le **sélecteur de profil** servi par le portail
  (`profile-picker.js`, balise produite par `homeos_profiles.picker_tag`, copié
  du portail) — seulement si `HOMEOS_PORTAL_URL` est défini. Portail
  injoignable : le script ne se charge pas, la page s'affiche normalement ;
- le profil courant (paramètre `?hos_profile=`, sinon cookie `hos_profile`) est
  lu dans un callback par `modules.profiles.current_profile_id()` ;
- la préférence globale `theme` du profil est appliquée dans la page par
  `assets/00-homeos-theme.js` (thèmes de la charte homeOS). Aucune préférence propre pour l'instant ; elles iront sous le
  scope `main_dashboard` (`homeos_profiles.get_prefs` / `set_prefs`).

## Modèles du moteur de confort

Les modèles ONNX ne sont plus montés depuis un dossier `home_model/` : le lab
(`dev/home_model`) les **envoie** au dashboard, comme le MLOps de Vigie.

```
POST /api/models                     (multipart : champs limited et/ou full)
Authorization: Bearer <models.push_token>

200 {"installed": ["limited"], "status": "limited"}
400 {"error": "full : métadonnée « home_model_meta » absente …"}
401 jeton absent ou faux     404 models.push_token vide (route désactivée)
```

Chaque fichier est écrit dans `MODELS_DIR/.incoming/`, ouvert par onnxruntime et
doit porter la métadonnée JSON `home_model_meta` (celle de l'export de
home_model). **Tout ou rien** : si un seul fichier du bundle est invalide, rien
n'est installé et l'ancien modèle reste en service. Sinon les fichiers remplacent
les anciens par `os.replace` (atomique) et les caches du moteur (session ONNX,
plans mémorisés) sont vidés : le calcul suivant utilise le nouveau modèle.

`MODELS_DIR` = `HOMEOS_MODELS_DIR`, sinon `<racine>/state/models` — soit
`/app/state/models` dans l'image, c'est-à-dire `data/models/` du service dans
homeOS : sauvegardé et repris comme le reste. Côté lab :

```bash
HOMEOS_MODELS_TOKEN=… python push_model.py --url http://<rpi>:8050 --limited checkpoints/limited.onnx
```

## Déploiement Docker

```bash
docker build -t homeos-main-dashboard .

docker run -d --name homeos-main-dashboard \
  -p 8050:8050 \
  -v $(pwd)/config:/app/config:ro \
  -v /srv/homeos/services/data_broker/data:/app/data \
  -v $(pwd)/state:/app/state \
  homeos-main-dashboard
```

- `/app/config` : dossier contenant `config.yml` (monté en dossier, pas en
  fichier : un remplacement atomique garderait sinon l'ancien inode).
- `/app/data` : **le `data/` de data_broker**, **en écriture** — presets de
  minuteurs et journal yt-dlp dans `cache.db`, téléchargements yt-dlp dans
  `downloads/` (envoyés au NAS par file_transfer). `cache.db` est en WAL : même
  pour lire, SQLite a besoin de ses fichiers `-wal`/`-shm`, qu'un montage `:ro`
  empêcherait de créer.
- `/app/state` : état propre au dashboard, aujourd'hui `models/`.

L'image est multi-arch (amd64 et arm64) ; un RPi 3 nécessite un OS 64 bits.

### Dans homeOS (store du portail)

La fiche `portal/app/catalog/main_dashboard.yml` décrit l'installation par le
store : port 8050, dépendance `data_broker`, montages ci-dessus
(`../data_broker/data:/app/data`, `./data:/app/state`, `./config:/app/config:ro`),
variables de déploiement, schéma et modèle de `config.yml` (copies de
`config.schema.json` et `config.example.yml`, vérifiées par
`tests/test_config.py::test_catalog_entry_in_sync`). Toute modification du
schéma ou du modèle se reporte dans la fiche.

### Image publiée

Le workflow [`.github/workflows/docker.yml`](.github/workflows/docker.yml)
construit et publie l'image sur GitHub Container Registry à chaque push sur la
branche par défaut (`:latest` et `:<sha>`) et à chaque tag `v*` (`:1.2.3`,
`:1.2`, `:1`). Sur le Raspberry Pi, plus besoin de compiler localement :

```bash
docker pull ghcr.io/<utilisateur>/<dépôt>:latest
```

Les pull requests déclenchent le build des deux architectures et le test de
démarrage, mais ne publient rien. Aucun secret n'est à configurer — le
`GITHUB_TOKEN` du dépôt suffit pour `ghcr.io`.

## Architecture du code

```
app.py                      Point d'entrée : app Dash, webhook Synology,
                            callbacks clientside (lecteur audio, horloge, liens)
config.py                   Chargeur de config.yml + anciennes constantes (cale)
config.example.yml          Modèle commenté de config.yml (= valeurs par défaut)
config.schema.json          JSON Schema de config.yml (repris dans la fiche du catalogue)
homeos_config.py            SDK config du portail (copié tel quel)
homeos_profiles.py          SDK profils du portail (copié tel quel)
homeos_announce.py          SDK d'annonce au portail (copié tel quel)
tools/convert_config.py     Ancien config.py → config.yml (bascule)

modules/
  dashboard_layout.py       Construit tout le layout (les 10 pages, une seule
                            fois au démarrage) à partir de ROOMS
  callbacks.py              Tous les @callback, groupés par domaine
  theme.py                  Thème du dashboard : réexporte la charte + constantes propres
  homeos_theme.py           Palette, typographies, helpers de style, thème Plotly :
                            charte graphique homeOS (copie gérée par sync.py)
  data_cache.py             Accès SQLite : lecture cache/history, séries,
                            statistiques, purge
  db_status.py              État UP / OUTDATED / DOWN d'une source, déduit de la
                            fraîcheur des données en base
  sysinfo.py                CPU, RAM, disque, température, uptime (psutil + /proc)
  plex_client.py            Façade PlexAPI (recherche, albums, playlists, stream)
  ytdlp_service.py          Téléchargement audio en arrière-plan + tags ID3
  timer_service.py          Minuteurs en mémoire, presets persistés
  comfort_engine.py         Inférence ONNX + planification volets/fenêtres
  anomaly_engine.py         Isolation Forest (numpy) sur les séries capteurs
  chatbot_engine.py         File de messages Synology Chat
  logic_engine.py           Aiguillage du traitement des messages (stub FORWARD)
  lazy.py                   Proxy d'import paresseux (numpy, pandas, onnxruntime)
  model_store.py            POST /api/models : réception des modèles ONNX du lab
  profiles.py               Sélecteur de profil homeOS, profil courant

assets/00-homeos-*.css      Charte graphique homeOS (jetons + socle), polices dans
                            assets/fonts/ — copies gérées par homeos_theme/sync.py
assets/cyberpunk.css        Composants propres au dashboard (chargé après la charte)
homeos-theme.lock.json      Version et empreintes de la copie de la charte
tests/                      Tests unitaires
```

### Principes de conception

**Le layout est construit une seule fois.** `build_layout()` génère les dix
pages au démarrage ; la navigation ne fait que basculer un `display: none`. Aucun
onglet n'est reconstruit à l'affichage, au prix d'un HTML initial plus lourd.

**Les callbacks coûteux sont conditionnés à l'onglet visible.** Un `dcc.Store`
mémorise la page active ; les callbacks des pages masquées lèvent
`PreventUpdate` immédiatement. Sans cela, le graphe réseau et les figures
d'énergie seraient recalculés en permanence pour personne.

**Les figures Plotly sont des dictionnaires,** pas des objets `go.Figure`. Dash
sérialise en JSON de toute façon ; la validation de schéma de `graph_objects` est
un travail entièrement jeté ensuite (~15 à 57 ms par figure sur RPi).

**La base est la seule source de vérité.** Aucun état partagé entre callbacks
hormis les `dcc.Store` côté navigateur, ce qui rend chaque callback testable
isolément.

## Détection d'anomalies

La boîte **Alertes ML** de la page Système note chaque capteur de température et
d'hygrométrie sur son propre historique, par un **Isolation Forest** (Liu, Ting &
Zhou, ICDM 2008) implémenté en numpy dans
[`modules/anomaly_engine.py`](modules/anomaly_engine.py).

L'algorithme part d'une observation simple : une anomalie est *rare et
différente*, donc plus facile à isoler du reste. On construit des arbres en
coupant au hasard une variable à un seuil au hasard ; un point qui se retrouve
seul après peu de coupes est anormal. Le score est fonction de la profondeur
moyenne à laquelle le point s'isole, sur l'ensemble des arbres.

### Ce qui est donné au modèle

Chaque série `sensor_<pièce>_<mesure>` est rééchantillonnée sur une grille de
15 min couvrant 7 jours, puis décrite par cinq variables **sans dimension**, donc
comparables d'un capteur à l'autre :

| Variable | Ce qu'elle capte |
|---|---|
| `z` | écart à la médiane de la série, en IQR — valeur hors de la plage habituelle |
| `d1` | variation sur 15 min, en IQR — pic ou chute rapide |
| `d3h` | écart à la moyenne mobile 3 h, en IQR — dérive lente |
| `gap` | ancienneté du relevé rapportée à l'intervalle habituel — capteur intermittent |
| `xroom` | écart au mouvement commun des autres pièces — corrélation rompue |

Une **forêt par mesure** est entraînée sur les lignes de tous les capteurs mis en
commun : plus de données d'entraînement, et un capteur isolé profite du
comportement des autres. C'est la normalisation par capteur (médiane et IQR
propres à chaque série) qui rend cette mise en commun légitime — une pièce
structurellement plus froide qu'une autre ne ressort pas comme anomalie.

### Deux choix qui méritent une explication

**Le silence est détecté par une règle, pas par la forêt.** Un capteur muet est
marqué `SILENCIEUX` avant même d'atteindre le modèle. C'est délibéré : un capteur
tombé depuis trois jours remplit la moitié de la fenêtre d'entraînement de points
« silencieux », qui cessent donc d'être rares — une forêt d'isolation les jugerait
normaux. La forêt garde les silences courts et intermittents, via la variable
`gap`.

Le seuil est **relatif au rythme du capteur** : quatre fois son intervalle de
relevé habituel, avec une heure pour plancher. Un seuil fixe se tromperait dans
les deux sens — le SNZB-02LD d'un frigo émet toutes les 30 min et franchirait une
heure pour deux battements manqués, là où un capteur bavard peut se taire vingt
minutes sans que ce soit normal.

**Pas de scikit-learn.** L'implémentation de référence tirerait scipy avec elle :
~110 Mo d'image Docker et ~90 Mo de RSS pour une seule boîte d'interface, sur une
cible à 1 Go de RAM. L'algorithme tient en une centaine de lignes de numpy —
déjà une dépendance du moteur de confort. Les hyperparamètres sont ceux de
scikit-learn (100 arbres, sous-échantillon ψ = 256), et le coût ne dépend **ni du
nombre de capteurs ni de la profondeur d'historique**, seulement de ces deux
nombres.

### Ce qu'affiche le panneau

Le score brut du papier vaut ~0,5 pour un point de longueur de chemin moyenne et
tend vers 1 pour un point isolé en peu de coupes ; l'interface en montre une
remise à l'échelle affine dans `[0, 1]`, calibrée sur la bande observée en
exploitation (cf. `RAW_TYPICAL` / `RAW_ISOLATED`). Les statuts :

| Statut | Sens |
|---|---|
| `NORMAL` | score ≤ 0,3 |
| `ATTENTION` | 0,3 < score ≤ 0,5 |
| `ANOMALIE` | score > 0,5 |
| `SILENCIEUX` | aucun relevé depuis 4× son intervalle habituel, une heure au moins (règle, hors forêt) |
| `APPRENTISSAGE` | moins de 12 h d'historique exploitable — pas encore jugeable |

Survolez une ligne : l'infobulle donne le score brut et la taille du jeu
d'entraînement, ou la raison du statut.

L'entraînement dure quelques centaines de millisecondes (plusieurs secondes sur
RPi 3) alors que la page Système se rafraîchit toutes les 8 s. `get_scores()`
sert donc **toujours le dernier résultat connu** et déclenche le recalcul dans un
thread de fond, avec un TTL de 10 min : aucun callback Dash n'attend jamais la
forêt, ce qui laisse `update_system` à ses 2,6 ms.

## Performance sur petit matériel

La cible est un **Raspberry Pi 3** (4 cœurs à 1,2 GHz, 1 Go de RAM, stockage
microSD). Le principe directeur : *aucun callback périodique ne doit faire de
travail proportionnel à la taille de la base*.

Mesures prises sur une base réelle de 50 Mo (231 000 lignes d'historique), en
médiane sur 5 exécutions, hors machine RPi — les valeurs y sont environ dix fois
supérieures, mais les rapports sont conservés :

| Callback | Cadence | Avant | Après |
|---|---|---|---|
| `update_badges` (badges de la barre supérieure) | 5 s | 247 ms | **0,3 ms** |
| `update_system` (page Système) | 8 s | 347 ms | **2,6 ms** |
| `update_zigbee_discovery` (page Capteurs) | 5 s | 163 ms | **0,6 ms** |
| `update_meteo` | 10 min | 19,7 ms | **0,9 ms** |
| `update_energie` (page Énergie) | 60 s | 6,3 ms | **1,4 ms** |
| `update_home_status` (journal d'accueil) | 5 s | 4,5 ms | **0,7 ms** |

L'essentiel du gain vient d'un seul défaut : l'état « connecté à la base » de
chaque source était calculé par un `COUNT(*)` et un `GROUP BY name` sur toute la
table `history`, exécuté **deux fois par source et par appel** — soit six
parcours complets de 231 000 lignes toutes les 5 secondes. La même information se
lit dans la table `cache`, qui tient une ligne par clé et que `data_broker` écrit
*dans la même transaction* que l'historique : 46 ms deviennent 0,05 ms pour une
réponse identique.

Les autres optimisations en place, par ordre d'importance :

- **connexion SQLite unique et persistante**, partagée par tous les modules —
  ouvrir une connexion par requête coûte cher sur microSD ;
- **index couvrant `(name, ts, value)`** sur `history` : les lectures de courbes
  sont satisfaites depuis l'index seul, sans accès aléatoire à la table ;
- **`read_history_latest()`** plutôt que `read_history(...)[-1]`, qui chargeait
  toute une série pour n'en garder que le dernier point ;
- **filtrage borné en SQL** (`since_ts` / `until_ts` / `limit`) plutôt qu'en
  Python : les graphiques 24 h ne désérialisent jamais l'historique complet ;
- **mémo de la série Enedis** invalidé par l'horodatage de sa dernière ligne :
  elle ne change qu'une fois par jour mais était relue et retriée toutes les 5 s ;
- **sondes de services mises en cache 60 s** : `systemctl` et les connexions TCP
  forkaient un sous-processus à chaque tick ;
- **`psutil.cpu_percent(interval=None)`** — la variante bloquante gaspillait
  200 ms par tick ;
- **imports paresseux** de numpy, pandas et onnxruntime (~65 Mo de RSS) via
  `modules/lazy.py` : ils ne sont chargés qu'au premier clic sur CALCULER ou au
  premier entraînement de la forêt d'anomalies, ce qui compte sur une machine à
  1 Go ;
- **horloge et uptime calculés par le navigateur** : le callback serveur à 1 Hz coûtait
  86 400 requêtes par jour et par onglet ouvert ;
- **rien n'est calculé pour une page non affichée** (`update_system`, `update_sensors`),
  et le suivi des minuteurs passe à 5 s quand il n'y en a aucun ;
- **sonde du chatbot mise en cache 30 s** : hôte éteint, chaque essai bloquait 2 s
  l'unique worker gunicorn ;
- **graphiques 24 h rafraîchis toutes les 60 s** et non toutes les 5 s : un
  historique d'une journée ne change pas visiblement en 5 secondes.

Le profilage se refait facilement — chaque callback est une fonction ordinaire,
appelable hors de Dash :

```python
import time, modules.callbacks as CB
t0 = time.perf_counter(); CB.update_badges(1)
print(f"{(time.perf_counter() - t0) * 1000:.1f} ms")
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Les tests couvrent le moteur de confort, la détection d'anomalies, l'état de la
base, les minuteurs, le thème, les moteurs de chat, la lecture de `config.yml`
(démarrage sans fichier, messages d'erreur), sa conversion depuis un ancien
`config.py`, la réception des modèles ONNX (jeton, installation, bundle invalide)
et le sélecteur de profil (page servie même portail injoignable). Ils
s'exécutent en une poignée de secondes, sans réseau (`tmp_path` de pytest ;
`onnx` construit de petits modèles de test).

Ceux d'`anomaly_engine` vérifient d'abord les propriétés de l'algorithme lui-même
(un point isolé score au-dessus de tous les autres, un point typique autour de
0,5, une variable constante ne casse pas la construction), puis les verdicts sur
des séries synthétiques calibrées sur du relevé Zigbee réel — cycle jour/nuit et
bruit de 0,15 °C — où l'on sait ce que le modèle doit trouver.

Ils tournent aussi en intégration continue : le workflow
[`.github/workflows/docker.yml`](.github/workflows/docker.yml) refuse de publier
une image dont les tests échouent.

## Limites connues

À savoir avant de se fier à l'affichage :

- La détection d'anomalies est **non supervisée et sans vérité terrain** : elle
  signale ce qui est inhabituel *pour cette installation*, pas ce qui est
  défectueux. Un capteur détérioré de façon lente et régulière finit par définir
  sa propre normalité et cesse d'être signalé.
- Un capteur a besoin de **12 h d'historique exploitable** — pas forcément
  continues — avant d'être noté, et reste sinon en `APPRENTISSAGE`. Ne comptent
  que les pas de grille dont le relevé n'avait pas dépassé le seuil de silence
  du capteur : sur une base fraîche ou une collecte interrompue, la boîte ML est
  donc peu bavarde, ce qui est voulu.
- Le moteur de confort suppose volets et fenêtres **fermés** en état initial :
  les actionneurs ne sont pas encore intégrés, il propose un plan sans savoir
  lire l'état réel.
- Les sources collectées par `data_broker` (MQTT, météo, DNS, Enedis…) ne sont
  plus supervisées une par une : la topbar n'affiche que l'accès à la base
  (`DATABASE`) et la page Système la fraîcheur de sa donnée la plus récente. Une
  source qui décroche seule n'est donc visible que par ses données figées, ou
  dans le mini-dashboard de `data_broker`.
- Un seul worker gunicorn est supporté (état en mémoire).

## Licence

Ce projet est distribué sous **Apache License 2.0** — texte intégral dans
[`LICENSE`](LICENSE).