# Template engine shared by every page.
# asset() appends ?v=<modification time> to CSS and JS URLs: when a file changes (or a new version
# is deployed) the URL changes, so the browser downloads the new file instead of using its cache.
from pathlib import Path

from fastapi.templating import Jinja2Templates

from services.i18n import current_language, js_strings, ntr, tr

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def asset(path: str) -> str:
    try:
        version = int((STATIC_DIR / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


templates = Jinja2Templates(directory="templates")
templates.env.globals["asset"] = asset
templates.env.globals["_"] = tr
templates.env.globals["ntr"] = ntr
templates.env.globals["lang"] = current_language
templates.env.globals["js_strings"] = js_strings
