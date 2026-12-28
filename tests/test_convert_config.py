"""
Tests de tools/convert_config.py : ancien config.py (partagé config_dashboard)
→ config.yml de Belvédère. Uniquement sur un fichier FICTIF.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

OLD = '''
HOME_NAME = "Maison test"
HOME_CITY = "Ville"
GEO_LATITUDE = 44.5
GEO_LONGITUDE = 5.25
GEO_LABEL = f"{HOME_CITY} // EXT."
MAIN_DASHBOARD_PORT = 8059
DATA_BROKER_PORT = 8061
EXTENDED_DASHBOARD_URL = "http://autre:8070/"
INTERVAL_SENSORS_MS = 4000
PLEX_HOST = "10.0.0.2"
PLEX_TOKEN = "jeton-plex-fictif"
ENEDIS_TOKEN = "jeton-enedis-fictif"
ENEDIS_PRM = "00000000000000"
ELECTRICITY_PRICE_KWH = 0.25
SYNOLOGY_CHAT_TOKEN = "bot-fictif"
ALERT_FRIDGE = 7
MQTT_BROKER_HOST = "10.0.0.3"
NEXTDNS_API_KEY = "cle-inutile-ici"          # lue par Ruche seulement : ignorée
ROOMS = [
    ("salon", "Salon", "cyan", [
        ("salon-temp", "Température", "21°C", "cyan", "DHT22", 1),
        ("frigo-temp", "Frigo", "--°C", "green", "SNZB-02LD", "furniture"),
        ("salon-hygro", "Hygrométrie", "-- %", "yellow", "DHT22", 2, "room"),
    ]),
]
ZIGBEE_DEVICES = {"capteur-salon": {"room": "salon", "type": "snzb02p"}}
'''


def _convert(tmp_path, source_text: str):
    old = tmp_path / "config_old.py"
    old.write_text(source_text, encoding="utf-8")
    new = tmp_path / "config.yml"
    proc = subprocess.run([sys.executable, "tools/convert_config.py", str(old), str(new)],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)
    return proc, new


def test_convert_config_roundtrip(tmp_path):
    proc, new = _convert(tmp_path, OLD)
    assert proc.returncode == 0, proc.stderr
    data = yaml.safe_load(new.read_text(encoding="utf-8"))
    assert "NEXTDNS_API_KEY" not in new.read_text(encoding="utf-8")
    assert "cle-inutile-ici" not in new.read_text(encoding="utf-8")
    assert data["server"]["port"] == 8059                             # ancien nom MAIN_DASHBOARD_PORT
    assert data["energy"] == {"enabled": True, "price_kwh": 0.25}     # le jeton Enedis n'est pas recopié
    assert "jeton-enedis-fictif" not in new.read_text(encoding="utf-8")
    assert data["rooms"][0]["sensors"][1] == {
        "id": "frigo-temp", "label": "Frigo", "default": "--°C", "color": "green",
        "source": "SNZB-02LD", "kind": "furniture"}
    assert oct(new.stat().st_mode & 0o777) == "0o600"                 # contient des secrets

    # Relu par config.py : mêmes constantes que l'ancien module.
    env = {k: v for k, v in os.environ.items() if not k.startswith("HOMEOS_")}
    env["HOMEOS_CONFIG_FILE"] = str(new)
    code = "import json, config; print(json.dumps({k: getattr(config, k) for k in dir(config) if k.isupper()}, default=str))"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    c = json.loads(out.stdout.strip().splitlines()[-1])
    assert c["HOME_NAME"] == "Maison test" and c["GEO_LABEL"] == "Ville // EXT."
    assert (c["GEO_LATITUDE"], c["INTERVAL_SENSORS_MS"]) == (44.5, 4000)
    assert "links" not in data                    # anciens boutons entre dashboards : non repris
    assert (c["PLEX_HOST"], c["PLEX_TOKEN"], c["SYNOLOGY_CHAT_TOKEN"]) == \
        ("10.0.0.2", "jeton-plex-fictif", "bot-fictif")
    assert c["ENEDIS_ENABLED"] is True and c["ALERT_FRIDGE"] == 7
    assert c["MQTT_BROKER_HOST"] == "10.0.0.3"
    assert c["ROOMS"] == [["salon", "Salon", "cyan", [
        ["salon-temp", "Température", "21°C", "cyan", "DHT22", 1, "room"],
        ["frigo-temp", "Frigo", "--°C", "green", "SNZB-02LD", 0, "furniture"],
        ["salon-hygro", "Hygrométrie", "-- %", "yellow", "DHT22", 2, "room"],
    ]]]
    assert c["ZIGBEE_DEVICES"] == {"capteur-salon": {"room": "salon", "type": "snzb02p"}}


def test_convert_reports_invalid_values(tmp_path):
    proc, new = _convert(tmp_path, 'ROOMS = [("salon", "Salon", "violet", [])]\n')
    assert proc.returncode == 2
    assert "rooms.0.color" in proc.stderr and "Traceback" not in proc.stderr
    assert new.exists()                     # écrit quand même, à corriger à la main


def test_convert_unreadable_source(tmp_path):
    proc, _ = _convert(tmp_path, "HOME_NAME = (\n")
    assert proc.returncode == 1 and "Traceback" not in proc.stderr
