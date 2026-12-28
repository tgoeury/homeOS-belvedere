"""
HomeOS — modules/profiles.py
Profils homeOS (sans mot de passe, à la Netflix) dans le dashboard principal.

  · inject_picker(app) : ajoute le sélecteur de profil du portail
    (profile-picker.js, via homeos_profiles.picker_tag) dans le <head> de la
    page Dash. Sans HOMEOS_PORTAL_URL : rien. Portail injoignable : le script
    ne se charge pas, la page s'affiche normalement.
  · current_profile_id() : profil courant de la requête en cours (paramètre
    ?hos_profile=, sinon cookie hos_profile posé par le sélecteur), utilisable
    dans un callback Dash. Aucune préférence propre au dashboard pour l'instant :
    elles iront sous le scope "main_dashboard" (homeos_profiles.get_prefs /
    set_prefs).

Thème (préférence globale `theme`) : appliqué dans le navigateur par
assets/00-homeos-theme.js (charte homeOS) dès que le sélecteur donne le profil.
"""
from __future__ import annotations

from flask import has_request_context, request

import homeos_profiles

SERVICE_ID = "main_dashboard"
PREFS_SCOPE = SERVICE_ID


def inject_picker(app) -> bool:
    """Insère la balise du sélecteur avant </head> de l'index Dash.
    Renvoie False si HOMEOS_PORTAL_URL est absent (rien n'est ajouté)."""
    tag = homeos_profiles.picker_tag(SERVICE_ID)
    if not tag or tag in app.index_string:
        return bool(tag)
    app.index_string = app.index_string.replace("</head>", f"    {tag}\n    </head>", 1)
    return True


def current_profile_id() -> str | None:
    """Id du profil courant de la requête Flask en cours, ou None."""
    if not has_request_context():
        return None
    return homeos_profiles.current_profile_id(request.args, request.cookies)
