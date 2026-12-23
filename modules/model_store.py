"""
HomeOS — modules/model_store.py
═══════════════════════════════════════════════════════════════════════════════
Réception des modèles ONNX du moteur de confort, envoyés par le lab
(dev/home_model, commande push_model.py) — comme le MLOps de Vigie.

  POST /api/models
    Authorization: Bearer <models.push_token de config.yml>
    multipart : champs `limited` et/ou `full`, fichiers .onnx
  → 200 {"installed": ["limited"], "status": "limited"}
  → 400 {"error": "…"}  bundle invalide : RIEN n'est installé
  → 401 jeton absent ou faux ; 404 jeton vide dans config.yml (route désactivée)

Chaque fichier est d'abord écrit dans MODELS_DIR/.incoming/, ouvert par
onnxruntime et vérifié (métadonnée JSON `home_model_meta`, celle qu'écrit
l'export de home_model). Seulement si TOUS les fichiers du bundle sont valides,
ils remplacent les anciens par os.replace (atomique, même système de fichiers),
puis les caches du moteur de confort sont invalidés. Un bundle invalide ou
partiel laisse donc l'ancien modèle en service.
═══════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import shutil
import threading
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import IO

from flask import Flask, abort, jsonify, request

from modules.lazy import LazyModule

ort = LazyModule("onnxruntime")

logger = logging.getLogger(__name__)

FIELDS = ("limited", "full")          # modèles reconnus → <champ>.onnx
META_KEY = "home_model_meta"
MAX_BYTES = 256 * 1024 * 1024         # un modèle GRU pèse quelques Mo

_lock = threading.Lock()


class BundleError(ValueError):
    """Bundle refusé (message en français, renvoyé tel quel au client)."""


def validate_model(path: Path) -> dict:
    """Ouvre le modèle avec onnxruntime et renvoie sa métadonnée home_model_meta.
    BundleError si le fichier n'est pas un ONNX exécutable ou n'a pas de
    métadonnée JSON (objet)."""
    try:
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    except Exception as exc:  # noqa: BLE001 — onnxruntime lève des types variés
        raise BundleError(f"fichier ONNX illisible ({str(exc).splitlines()[0][:200]})") from None
    raw = sess.get_modelmeta().custom_metadata_map.get(META_KEY)
    if not raw:
        raise BundleError(f"métadonnée « {META_KEY} » absente (modèle non exporté par home_model ?)")
    try:
        meta = json.loads(raw)
    except ValueError:
        raise BundleError(f"métadonnée « {META_KEY} » : JSON invalide") from None
    if not isinstance(meta, dict):
        raise BundleError(f"métadonnée « {META_KEY} » : un objet JSON est attendu")
    return meta


def install_bundle(files: Mapping[str, IO[bytes]], models_dir: Path) -> list[str]:
    """Valide puis installe {"limited": flux, "full": flux} dans models_dir.
    Tout ou rien : BundleError si un seul fichier est invalide, et alors aucun
    modèle installé n'est touché. Renvoie les noms installés, dans l'ordre reçu."""
    unknown = [name for name in files if name not in FIELDS]
    if unknown:
        raise BundleError(f"champ(s) inconnu(s) : {', '.join(unknown)} (attendus : {', '.join(FIELDS)})")
    if not files:
        raise BundleError("aucun modèle reçu (champs attendus : limited et/ou full)")
    incoming = models_dir / ".incoming"
    with _lock:
        incoming.mkdir(parents=True, exist_ok=True)
        staged: dict[str, Path] = {}
        try:
            for name, stream in files.items():
                tmp = incoming / f"{name}-{uuid.uuid4().hex}.onnx"
                staged[name] = tmp
                with open(tmp, "wb") as out:
                    shutil.copyfileobj(stream, out)
                try:
                    validate_model(tmp)
                except BundleError as exc:
                    raise BundleError(f"{name} : {exc}") from None
            for name, tmp in staged.items():
                os.replace(tmp, models_dir / f"{name}.onnx")
        finally:
            for tmp in staged.values():
                tmp.unlink(missing_ok=True)
    return list(staged)


def register(server: Flask, token_getter: Callable[[], str]) -> None:
    """Ajoute POST /api/models au serveur Flask de Dash (app.server).
    `token_getter` renvoie le jeton attendu (models.push_token) ; vide → 404."""

    @server.route("/api/models", methods=["POST"])
    def push_models():
        from modules import comfort_engine as ce   # import tardif : moteur paresseux

        token = token_getter() or ""
        if not token:
            abort(404)
        auth = request.headers.get("Authorization", "")
        given = auth[7:].strip() if auth.startswith("Bearer ") else ""
        if not given or not hmac.compare_digest(given.encode(), token.encode()):
            logger.warning("[models] envoi refusé : jeton absent ou invalide (%s)", request.remote_addr)
            return jsonify(error="jeton absent ou invalide"), 401
        if request.content_length and request.content_length > MAX_BYTES:
            return jsonify(error=f"bundle trop gros (> {MAX_BYTES // 2**20} Mo)"), 413
        files = {name: request.files[name].stream for name in request.files}
        try:
            installed = install_bundle(files, ce.MODELS_DIR)
        except BundleError as exc:
            logger.warning("[models] bundle refusé : %s", exc)
            return jsonify(error=str(exc)), 400
        ce.reload_models()
        status = ce.model_status()
        logger.info("[models] installé(s) : %s — statut %s", ", ".join(installed), status)
        return jsonify(installed=installed, status=status)
