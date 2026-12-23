"""
HomeOS main_dashboard — config.py
══════════════════════════════════════════════════════════════
Chargeur de la configuration : lit config.yml (homeos_config), le valide
contre config.schema.json et pose les constantes historiques (HOME_NAME,
ROOMS, PLEX_TOKEN…) pour le code qui fait `import config as CFG`.

  · Fichier : HOMEOS_CONFIG_FILE, sinon /app/config/config.yml (dossier
    config/ monté en lecture seule par le deployer).
  · Défauts : config.example.yml (modèle commenté, livré avec le code).
  · Déploiement : HOMEOS_MQTT_HOST, HOMEOS_MQTT_PORT et HOMEOS_PUBLIC_PORT,
    posés par le deployer, priment sur config.yml.
  · Fichier absent : défauts + avertissement. Fichier invalide : message
    clair (chemin de la clé) et arrêt, sans trace Python.

Ce fichier ne contient aucun réglage : modifier config.yml, pas ce fichier.
Reprise d'un ancien config.py : tools/convert_config.py.
══════════════════════════════════════════════════════════════
"""

import json
import logging
from pathlib import Path

import yaml

from homeos_config import ConfigError, env_override, load_config, to_module_globals

_HERE = Path(__file__).resolve().parent
EXAMPLE_FILE = _HERE / "config.example.yml"
SCHEMA_FILE = _HERE / "config.schema.json"

# Constante historique → clé de config.yml.
LEGACY_MAPPING: dict[str, str] = {
    "HOME_NAME": "home.name",
    "GEO_LATITUDE": "geo.latitude",
    "GEO_LONGITUDE": "geo.longitude",
    "GEO_LABEL": "geo.label",
    "DASH_HOST": "server.host",
    "MAIN_DASHBOARD_PORT": "server.port",
    "DASH_DEBUG": "server.debug",
    "INTERVAL_CLOCK_MS": "intervals_ms.clock",
    "INTERVAL_SENSORS_MS": "intervals_ms.sensors",
    "INTERVAL_SYSTEM_MS": "intervals_ms.system",
    "INTERVAL_WEATHER_MS": "intervals_ms.weather",
    "INTERVAL_MINUTEURS_MS": "intervals_ms.timers",
    "INTERVAL_CHATBOT_MS": "intervals_ms.chatbot",
    "PLEX_HOST": "plex.host",
    "PLEX_PORT": "plex.port",
    "PLEX_TOKEN": "plex.token",
    "PLEX_SERVER_NAME": "plex.server_name",
    "PLEX_HOME_USER": "plex.home_user",
    "ENEDIS_ENABLED": "energy.enabled",
    "ELECTRICITY_PRICE_KWH": "energy.price_kwh",
    "SYNOLOGY_CHAT_WEBHOOK_URL": "synology_chat.webhook_url",
    "SYNOLOGY_CHAT_TOKEN": "synology_chat.token",
    "CHATBOT_API_URL": "chatbot.api_url",
    "ALERT_TEMP_MIN": "alerts.temp_min",
    "ALERT_TEMP_MAX": "alerts.temp_max",
    "ALERT_HYGRO_MIN": "alerts.hygro_min",
    "ALERT_HYGRO_MAX": "alerts.hygro_max",
    "ALERT_HUMI_MIN": "alerts.humi_min",
    "ALERT_HUMI_MAX": "alerts.humi_max",
    "ALERT_PLANT_WATER_MIN": "alerts.plant_water_min",
    "ALERT_FRIDGE": "alerts.fridge",
    "ALERT_FREEZER": "alerts.freezer",
    "COMFORT_N_CANDIDATES": "comfort.n_candidates",
    "MODELS_PUSH_TOKEN": "models.push_token",
    "MQTT_BROKER_HOST": "mqtt.host",
    "MQTT_BROKER_PORT": "mqtt.port",
    "MQTT_USERNAME": "mqtt.username",
    "MQTT_PASSWORD": "mqtt.password",
    "ZIGBEE_DEVICES": "zigbee_devices",
}

# Variables de déploiement (posées par le deployer) → clé qu'elles remplacent.
ENV_MAPPING = {
    "HOMEOS_MQTT_HOST": ("mqtt.host", str),
    "HOMEOS_MQTT_PORT": ("mqtt.port", int),
    "HOMEOS_PUBLIC_PORT": ("server.port", int),
}

_DEFAULT_COLOR = "cyan"


def defaults() -> dict:
    """Valeurs par défaut : le modèle commenté config.example.yml."""
    return yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8")) or {}


def schema() -> dict:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def rooms_to_legacy(rooms: list[dict]) -> list[tuple]:
    """Pièces de config.yml → ancien format ROOMS :
    (id, nom, couleur, [(sid, libellé, défaut, couleur, source, home_slot, kind)])."""
    out = []
    for room in rooms:
        color = room.get("color", _DEFAULT_COLOR)
        sensors = [
            (s["id"], s["label"], s.get("default", "--"), s.get("color", color),
             s.get("source", ""), s.get("home_slot", 0), s.get("kind", "room"))
            for s in room.get("sensors", [])
        ]
        out.append((room["id"], room["name"], color, sensors))
    return out


def load() -> dict:
    """config.yml fusionné aux défauts, validé, surchargé par le déploiement.
    ConfigError si invalide."""
    cfg = load_config(defaults(), schema=schema())
    return env_override(cfg, ENV_MAPPING)


try:
    CONFIG = load()
    to_module_globals(CONFIG, globals(), LEGACY_MAPPING)
    ROOMS = rooms_to_legacy(CONFIG.get("rooms", []))
except ConfigError as _exc:
    logging.getLogger("main_dashboard").critical(
        "Configuration invalide, démarrage impossible :\n%s\n"
        "Corriger config.yml (portail : Installés → main_dashboard → Configuration).", _exc)
    # 3 = WORKER_BOOT_ERROR : gunicorn s'arrête au lieu de relancer le worker en boucle.
    raise SystemExit(3) from None
