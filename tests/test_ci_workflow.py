"""Le test de démarrage de la CI cherche le vrai titre de la page : s'il diffère,
l'image n'est jamais publiée."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_ci_looks_for_the_real_page_title():
    workflow = (ROOT / ".github" / "workflows" / "docker.yml").read_text(encoding="utf-8")
    searched = re.findall(r"grep -q '(HomeOS [^']*)'", workflow)
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert searched == ["HomeOS Belvédère v"]
    assert searched[0] in source
