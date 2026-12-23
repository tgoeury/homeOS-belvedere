"""
Tests des profils homeOS : sélecteur dans la page, profil courant, et rendu de
la page quand le portail est injoignable.
"""
import os
import subprocess
import sys
from pathlib import Path

from dash import Dash
from flask import Flask

from modules import profiles

ROOT = Path(__file__).resolve().parent.parent

_RENDER = """
import app
client = app.server.test_client()
for path in ("/", "/health"):
    r = client.get(path)
    print(path, r.status_code)
print("PICKER" if "profile-picker.js" in client.get("/").get_data(as_text=True) else "NOPICKER")
print("SERVICE" if 'data-service="main_dashboard"' in client.get("/").get_data(as_text=True) else "")
"""


def _render(tmp_path, **env) -> list[str]:
    full_env = {k: v for k, v in os.environ.items() if not k.startswith("HOMEOS_")}
    full_env.update({"HOMEOS_ANNOUNCE": "0", "HOMEOS_CONFIG_FILE": str(tmp_path / "absent.yml")},
                    **env)
    proc = subprocess.run([sys.executable, "-c", _RENDER], cwd=ROOT, env=full_env,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-3000:]
    return proc.stdout.split()


def test_page_renders_when_portal_down(tmp_path):
    """Portail injoignable : la page et /health répondent, le sélecteur est référencé
    (il ne se chargera pas, sans rien bloquer)."""
    out = _render(tmp_path, HOMEOS_PORTAL_URL="http://127.0.0.1:9")
    assert out[:4] == ["/", "200", "/health", "200"]
    assert "PICKER" in out and "SERVICE" in out


def test_no_picker_without_portal_url(tmp_path):
    out = _render(tmp_path)
    assert out[:4] == ["/", "200", "/health", "200"]
    assert "NOPICKER" in out


def test_inject_picker_once(monkeypatch):
    monkeypatch.setenv("HOMEOS_PORTAL_URL", "http://192.168.1.19/")
    app = Dash(__name__)
    assert profiles.inject_picker(app) and profiles.inject_picker(app)
    assert app.index_string.count("profile-picker.js") == 1
    head = app.index_string.split("</head>")[0]
    assert 'src="http://192.168.1.19/static/sdk/profile-picker.js"' in head


def test_current_profile_id():
    server = Flask(__name__)
    assert profiles.current_profile_id() is None          # hors requête
    with server.test_request_context("/?hos_profile=thomas"):
        assert profiles.current_profile_id() == "thomas"
    with server.test_request_context("/", headers={"Cookie": "hos_profile=zoe"}):
        assert profiles.current_profile_id() == "zoe"
    with server.test_request_context("/?hos_profile=../x"):
        assert profiles.current_profile_id() is None       # id invalide ignoré
