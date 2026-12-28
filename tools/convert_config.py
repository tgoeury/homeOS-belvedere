#!/usr/bin/env python3
"""
HomeOS Belvédère — tools/convert_config.py
══════════════════════════════════════════════════════════════
Convertit un ancien config.py (config_dashboard partagé par Belvédère,
Almanach et Ruche) en config.yml pour Belvédère.
Sert à la bascule vers Majordome.

    python tools/convert_config.py <ancien config.py> <nouveau config.yml>

  · Seules les constantes lues par Belvédère sont reprises ; les autres
    (clés NextDNS, NAS, Enedis…) sont ignorées. Le jeton Enedis n'est pas
    recopié : il devient energy.enabled = true si ENEDIS_TOKEN et ENEDIS_PRM
    étaient renseignés (la collecte est le travail de Ruche).
  · Une constante absente de l'ancien fichier n'est pas écrite : la valeur par
    défaut (config.example.yml) s'appliquera.
  · Le fichier produit contient des secrets (Plex, Synology) : écrit en 0600.
  · Codes de sortie : 0 OK ; 1 ancien fichier illisible ; 2 fichier écrit
    mais non conforme au schéma (erreurs listées, à corriger à la main).

L'ancien module est EXÉCUTÉ (runpy) : ne convertir qu'un fichier de confiance.
══════════════════════════════════════════════════════════════
"""
from __future__ import annotations

import logging
import os
import runpy
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Constantes dont la conversion n'est pas une simple recopie.
_SPECIAL = {"ROOMS", "ENEDIS_ENABLED"}

HEADER = """\
# Belvédère — configuration (config.yml)
# Converti depuis {source} par tools/convert_config.py.
# Clés absentes = valeurs par défaut (voir config.example.yml pour la liste
# commentée). HOMEOS_MQTT_HOST/_PORT et HOMEOS_PUBLIC_PORT priment.

"""


def _set(tree: dict, dotted: str, value) -> None:
    *parents, leaf = dotted.split(".")
    for part in parents:
        tree = tree.setdefault(part, {})
    tree[leaf] = value


def _sensor(s: tuple) -> dict:
    sid, label, default, color, source = s[:5]
    out = {"id": sid, "label": label, "default": default, "color": color, "source": source}
    for opt in s[5:]:                       # facultatifs reconnus par leur type
        if isinstance(opt, str):
            out["kind"] = opt
        else:
            out["home_slot"] = opt
    return out


# Constantes de l'ancien config.py dont le nom a changé avec celui du service.
_OLD_NAMES = {"MAIN_DASHBOARD_PORT": "server.port"}


def convert(old: dict) -> dict:
    """Espace de noms d'un ancien config.py → dictionnaire de config.yml."""
    from config import LEGACY_MAPPING   # noqa: E402 — chargeur du service

    cfg: dict = {}
    for name, dotted in {**LEGACY_MAPPING, **_OLD_NAMES}.items():
        if name in _SPECIAL or name not in old:
            continue
        _set(cfg, dotted, old[name])
    if "ENEDIS_TOKEN" in old or "ENEDIS_PRM" in old:
        _set(cfg, "energy.enabled", bool(old.get("ENEDIS_TOKEN") and old.get("ENEDIS_PRM")))
    if "ROOMS" in old:
        cfg["rooms"] = [
            {"id": rid, "name": rname, "color": accent, "sensors": [_sensor(s) for s in sensors]}
            for rid, rname, accent, sensors in old["ROOMS"]
        ]
    return cfg


def _schema_errors(cfg: dict) -> list[str]:
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return []
    import config
    validator = Draft202012Validator(config.schema())
    return [f"{'.'.join(map(str, e.absolute_path)) or '(racine)'} : {e.message}"
            for e in validator.iter_errors(cfg)]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage : convert_config.py <ancien config.py> <nouveau config.yml>", file=sys.stderr)
        return 1
    source, target = Path(argv[0]), Path(argv[1])
    # Le chargeur config.py du service ne doit pas lire un config.yml existant.
    os.environ["HOMEOS_CONFIG_FILE"] = str(target.parent / ".convert-config-inexistant.yml")
    logging.getLogger("homeos_config").setLevel(logging.ERROR)   # « config absente » : normal ici
    try:
        old = runpy.run_path(str(source))
    except Exception as exc:  # noqa: BLE001 — tout échec de l'ancien module
        print(f"{source} : lecture impossible ({type(exc).__name__} : {exc})", file=sys.stderr)
        return 1
    cfg = convert(old)
    text = HEADER.format(source=source.name) + yaml.safe_dump(
        cfg, allow_unicode=True, sort_keys=False, default_flow_style=False)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(target, 0o600)
    errors = _schema_errors(cfg)
    if errors:
        print(f"{target} écrit, mais non conforme au schéma :", file=sys.stderr)
        for line in errors:
            print(f"  {line}", file=sys.stderr)
        return 2
    print(f"{target} écrit ({len(cfg)} section(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
