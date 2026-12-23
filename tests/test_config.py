"""
Tests de config.py — chargeur de config.yml (homeos_config) et cale des
constantes historiques (`import config as CFG`).

config.py est importé une fois pour toutes par l'application : chaque cas est
donc joué dans un sous-processus, avec son propre HOMEOS_CONFIG_FILE.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PORTAL_CATALOG = ROOT.parent / "portal" / "app" / "catalog" / "main_dashboard.yml"

_DEPLOY_VARS = ("HOMEOS_MQTT_HOST", "HOMEOS_MQTT_PORT", "HOMEOS_PUBLIC_PORT", "HOMEOS_CONFIG_FILE")


def _run(code: str, config_file: Path, **env) -> subprocess.CompletedProcess:
    full_env = {k: v for k, v in os.environ.items() if k not in _DEPLOY_VARS}
    full_env.update({"HOMEOS_CONFIG_FILE": str(config_file), "HOMEOS_ANNOUNCE": "0"}, **env)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=full_env,
                          capture_output=True, text=True, timeout=60)


def _constants(config_file: Path, **env) -> dict:
    code = ("import json, config\n"
            "print(json.dumps({k: getattr(config, k) for k in dir(config) if k.isupper()}, default=str))")
    proc = _run(code, config_file, **env)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_starts_without_config(tmp_path):
    """Pas de config.yml (dev, premier lancement) : défauts + avertissement, pas de crash."""
    proc = _run("import config; print(config.HOME_NAME)", tmp_path / "absent.yml")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "Mon logement"
    assert "absente" in proc.stderr          # avertissement de homeos_config


def test_bad_config_message(tmp_path):
    """Clé inconnue ou faute de type : message clair avec le chemin, sans trace Python."""
    bad = tmp_path / "config.yml"
    bad.write_text("alerts:\n  temp_mni: 3\nplex:\n  port: abc\n", encoding="utf-8")
    proc = _run("import config", bad)
    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr
    assert "alerts.temp_mni" in proc.stderr and "clé inconnue" in proc.stderr
    assert "plex.port" in proc.stderr


def test_invalid_yaml_message(tmp_path):
    bad = tmp_path / "config.yml"
    bad.write_text("home: [\n", encoding="utf-8")
    proc = _run("import config", bad)
    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr and "YAML invalide" in proc.stderr


def test_values_from_file_and_rooms_shim(tmp_path):
    cfg = tmp_path / "config.yml"
    cfg.write_text(yaml.safe_dump({
        "home": {"name": "Chalet"},
        "plex": {"token": "x"},
        "alerts": {"fridge": None},
        "rooms": [{"id": "salon", "name": "Salon", "color": "cyan", "sensors": [
            {"id": "salon-temp", "label": "Température", "home_slot": 1},
            {"id": "frigo-temp", "label": "Frigo", "kind": "furniture"},
        ]}],
        "zigbee_devices": {"fenetre": {"window": "salon"}},
    }, allow_unicode=True), encoding="utf-8")
    c = _constants(cfg)
    assert c["HOME_NAME"] == "Chalet"
    assert c["PLEX_TOKEN"] == "x"
    assert c["PLEX_PORT"] == 32400                      # défaut conservé (fusion profonde)
    assert c["ALERT_FRIDGE"] is None
    assert c["ROOMS"] == [["salon", "Salon", "cyan", [
        ["salon-temp", "Température", "--", "cyan", "", 1, "room"],
        ["frigo-temp", "Frigo", "--", "cyan", "", 0, "furniture"],
    ]]]
    assert c["ZIGBEE_DEVICES"] == {"fenetre": {"window": "salon"}}


def test_deployment_env_wins(tmp_path):
    cfg = tmp_path / "config.yml"
    cfg.write_text("mqtt:\n  host: ancien\n  port: 1884\nserver:\n  port: 9000\n", encoding="utf-8")
    c = _constants(cfg, HOMEOS_MQTT_HOST="192.168.1.19", HOMEOS_MQTT_PORT="1883",
                   HOMEOS_PUBLIC_PORT="8050")
    assert (c["MQTT_BROKER_HOST"], c["MQTT_BROKER_PORT"], c["MAIN_DASHBOARD_PORT"]) == \
        ("192.168.1.19", 1883, 8050)


def test_retired_links_key_is_ignored(tmp_path):
    """Un config.yml déjà installé porte encore `links` (anciens boutons vers les
    autres dashboards) : le service démarre et n'en fait rien."""
    cfg = tmp_path / "config.yml"
    cfg.write_text('home: {name: Ancien}\nlinks:\n  data_broker_port: 8060\n  data_broker_url: ""\n'
                   '  extended_dashboard_port: 8070\n  extended_dashboard_url: ""\n', encoding="utf-8")
    assert _constants(cfg)["HOME_NAME"] == "Ancien"


def test_no_links_to_other_dashboards():
    """La navigation entre services passe par le portail."""
    from plotly.utils import PlotlyJSONEncoder

    from modules.dashboard_layout import build_layout

    text = json.dumps(build_layout(), cls=PlotlyJSONEncoder)
    assert "topbar-clock" in text
    assert "btn-open-" not in text and "links-cfg" not in text


def test_every_legacy_constant_is_defined(tmp_path):
    """Toutes les constantes lues par le code existent (cale complète)."""
    c = _constants(tmp_path / "absent.yml")
    needed = {
        "HOME_NAME", "GEO_LATITUDE", "GEO_LONGITUDE", "GEO_LABEL", "DASH_HOST", "DASH_DEBUG",
        "MAIN_DASHBOARD_PORT", "INTERVAL_CLOCK_MS", "INTERVAL_SENSORS_MS", "INTERVAL_SYSTEM_MS",
        "INTERVAL_WEATHER_MS", "INTERVAL_MINUTEURS_MS", "INTERVAL_CHATBOT_MS", "PLEX_HOST",
        "PLEX_PORT", "PLEX_TOKEN", "PLEX_SERVER_NAME", "PLEX_HOME_USER", "ENEDIS_ENABLED",
        "ELECTRICITY_PRICE_KWH", "SYNOLOGY_CHAT_WEBHOOK_URL", "SYNOLOGY_CHAT_TOKEN",
        "CHATBOT_API_URL", "ALERT_TEMP_MIN", "ALERT_TEMP_MAX", "ALERT_HYGRO_MIN",
        "ALERT_HYGRO_MAX", "ALERT_HUMI_MIN", "ALERT_HUMI_MAX", "ALERT_PLANT_WATER_MIN",
        "ALERT_FRIDGE", "ALERT_FREEZER", "COMFORT_N_CANDIDATES", "MODELS_PUSH_TOKEN",
        "MQTT_BROKER_HOST", "MQTT_BROKER_PORT", "MQTT_USERNAME", "MQTT_PASSWORD", "ROOMS",
        "ZIGBEE_DEVICES",
    }
    assert needed <= set(c)


def test_example_matches_schema():
    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT / "config.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    example = yaml.safe_load((ROOT / "config.example.yml").read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(example)) == []


def test_schema_properties_are_documented():
    """Chaque propriété porte title et description (formulaire du portail)."""
    schema = json.loads((ROOT / "config.schema.json").read_text(encoding="utf-8"))

    def walk(node, path):
        for key, sub in node.get("properties", {}).items():
            assert sub.get("title") and sub.get("description"), f"{path}{key}"
            walk(sub, f"{path}{key}.")

    walk(schema, "")


@pytest.mark.skipif(not PORTAL_CATALOG.is_file(), reason="dépôt du portail absent")
def test_catalog_entry_in_sync():
    """La fiche du catalogue reprend config.example.yml et config.schema.json."""
    entry = yaml.safe_load(PORTAL_CATALOG.read_text(encoding="utf-8"))
    assert entry["config_default"] == (ROOT / "config.example.yml").read_text(encoding="utf-8")
    assert entry["config_schema"] == json.loads((ROOT / "config.schema.json").read_text(encoding="utf-8"))
