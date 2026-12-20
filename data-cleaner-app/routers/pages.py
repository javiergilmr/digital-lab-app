from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from routers.auth import safe_next
from services.i18n import LANG_COOKIE, LANG_COOKIE_MAX_AGE, LANGUAGES
from services.templating import templates

router = APIRouter()

# The upload page ("/") lives in main.py: it needs the user's usage for the month


# About: public, with or without an account
@router.get("/about", response_class=HTMLResponse)
def about(request: Request):
    return templates.TemplateResponse(request, "about.html", {"request": request})


# Language switch: remembers the choice in a cookie and goes back to the page the user was on
@router.get("/lang/{code}")
def switch_language(request: Request, code: str, next: str = "/"):
    response = RedirectResponse(safe_next(next), status_code=303)
    if code in LANGUAGES:
        response.set_cookie(LANG_COOKIE, code, max_age=LANG_COOKIE_MAX_AGE, samesite="lax",
                            secure=request.url.scheme == "https", path="/")
    return response
