"""
Tests de la réception des modèles ONNX : POST /api/models (modules/model_store.py).

Le lab (home_model, push_model.py) envoie limited.onnx et/ou full.onnx ; le
dashboard les valide (onnxruntime + métadonnée home_model_meta), les installe
atomiquement dans MODELS_DIR et invalide les caches du moteur de confort.
"""
import io
import json

import onnx
import pytest
from flask import Flask
from onnx import TensorProto, helper

import modules.comfort_engine as ce
from modules import model_store

TOKEN = "jeton-de-test"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def onnx_bytes(meta: dict | None = None, *, tag: float = 0.0) -> bytes:
    """Petit modèle ONNX valide (y = x + tag), avec home_model_meta si `meta`."""
    x = helper.make_tensor_value_info("x_limited", TensorProto.FLOAT, [None, 1])
    y = helper.make_tensor_value_info("predictions", TensorProto.FLOAT, [None, 1])
    c = helper.make_tensor("c", TensorProto.FLOAT, [1], [tag])
    graph = helper.make_graph([helper.make_node("Add", ["x_limited", "c"], ["predictions"])],
                              "g", [x], [y], initializer=[c])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    if meta is not None:
        entry = model.metadata_props.add()
        entry.key, entry.value = "home_model_meta", json.dumps(meta)
    return model.SerializeToString()


META = {"limited_stats": {"mean": [0.0], "std": [1.0]},
        "target_stats": {"mean": [0.0], "std": [1.0]},
        "limited_columns": ["a"], "target_columns": ["b"]}


@pytest.fixture
def models_dir(tmp_path, monkeypatch):
    d = tmp_path / "models"
    monkeypatch.setattr(ce, "MODELS_DIR", d)
    monkeypatch.setattr(ce, "_MODEL_CACHE", None)
    return d


def make_client(token=TOKEN):
    app = Flask(__name__)
    model_store.register(app, lambda: token)
    return app.test_client()


def post(client, files: dict[str, bytes], headers=AUTH):
    data = {name: (io.BytesIO(raw), f"{name}.onnx") for name, raw in files.items()}
    return client.post("/api/models", data=data, headers=headers,
                       content_type="multipart/form-data")


def test_push_requires_token(models_dir):
    # Jeton vide dans config.yml : route désactivée.
    assert post(make_client(token=""), {"limited": onnx_bytes(META)}).status_code == 404
    client = make_client()
    assert post(client, {"limited": onnx_bytes(META)}, headers={}).status_code == 401
    bad = {"Authorization": "Bearer pas-le-bon"}
    assert post(client, {"limited": onnx_bytes(META)}, headers=bad).status_code == 401
    assert not (models_dir / "limited.onnx").exists()


def test_push_installs_and_reloads(models_dir, monkeypatch):
    monkeypatch.setattr(ce, "_INFERENCE_CACHE", {("x",): (0.0, {"status": "ok"})})
    resp = post(make_client(), {"limited": onnx_bytes(META, tag=1.0)})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json() == {"installed": ["limited"], "status": "limited"}
    assert (models_dir / "limited.onnx").read_bytes() == onnx_bytes(META, tag=1.0)
    assert ce._INFERENCE_CACHE == {}
    assert ce.model_status() == ce.STATUS_LIMITED
    # Le chargeur lit le nouveau dossier (chemin évalué à l'appel, pas à l'import).
    _, meta = ce._load_onnx_model()
    assert meta["limited_columns"] == ["a"]

    # Nouvel envoi : remplacé, caches invalidés, plus de fichier en transit.
    ce._MODEL_CACHE = ("ancien", None, None)
    resp = post(make_client(), {"limited": onnx_bytes(META, tag=2.0), "full": onnx_bytes(META)})
    assert resp.get_json() == {"installed": ["limited", "full"], "status": "full"}
    assert ce._MODEL_CACHE is None
    assert (models_dir / "limited.onnx").read_bytes() == onnx_bytes(META, tag=2.0)
    assert list((models_dir / ".incoming").iterdir()) == []


def test_bad_bundle_keeps_previous_model(models_dir):
    client = make_client()
    assert post(client, {"limited": onnx_bytes(META, tag=1.0)}).status_code == 200
    before = (models_dir / "limited.onnx").read_bytes()

    cases = [
        {"limited": onnx_bytes(META, tag=2.0), "full": b"pas un modele onnx"},   # partiel
        {"limited": onnx_bytes(None, tag=3.0)},                                  # sans métadonnée
        {"limited": onnx_bytes(META)[:40]},                                      # tronqué
    ]
    for files in cases:
        resp = post(client, files)
        assert resp.status_code == 400, files.keys()
        assert resp.get_json()["error"]
        assert (models_dir / "limited.onnx").read_bytes() == before
        assert not (models_dir / "full.onnx").exists()
        assert list((models_dir / ".incoming").iterdir()) == []


def test_push_rejects_empty_or_unknown_fields(models_dir):
    client = make_client()
    assert post(client, {}).status_code == 400
    assert post(client, {"autre": onnx_bytes(META)}).status_code == 400
    assert not models_dir.exists() or not (models_dir / "autre.onnx").exists()


def test_models_dir_from_env(tmp_path):
    """HOMEOS_MODELS_DIR prime ; défaut <racine>/state/models (/app/state/models en image)."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    root = Path(ce.__file__).resolve().parent.parent
    code = "import modules.comfort_engine as ce; print(ce.MODELS_DIR)"
    env = {**os.environ, "HOMEOS_MODELS_DIR": str(tmp_path / "ailleurs")}
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip().splitlines()[-1] == str(tmp_path / "ailleurs"), out.stderr
    env.pop("HOMEOS_MODELS_DIR")
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip().splitlines()[-1] == str(root / "state" / "models"), out.stderr


def test_route_mounted_in_app(tmp_path):
    """Dans l'application réelle : jeton de config.yml exigé, vide → 404."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    root = Path(ce.__file__).resolve().parent.parent
    code = ("import app\nc = app.server.test_client()\n"
            "print(c.post('/api/models', headers={'Authorization': 'Bearer faux'}).status_code)")
    with_token = tmp_path / "config.yml"
    with_token.write_text("models:\n  push_token: un-jeton\n", encoding="utf-8")
    results = []
    for cfg in (with_token, tmp_path / "absent.yml"):
        env = {k: v for k, v in os.environ.items() if not k.startswith("HOMEOS_")}
        env.update(HOMEOS_ANNOUNCE="0", HOMEOS_CONFIG_FILE=str(cfg),
                   HOMEOS_MODELS_DIR=str(tmp_path / "models"))
        out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                             capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr[-3000:]
        results.append(out.stdout.split()[-1])
    assert results == ["401", "404"]
