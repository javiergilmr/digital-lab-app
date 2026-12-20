"""Minimal i18n: English is the source language, Spanish is the translation.

Every user-facing string is written in English in the code and templates and wrapped in tr()
(or `_()` inside Jinja templates). When the current request language is Spanish, tr() looks the
English text up in locale_es.ES; a missing entry falls back to the English text.

The language lives in a ContextVar set by the middleware in main.py, so tr() works anywhere
(routes, services, background tasks) without passing the language around.
"""
from contextvars import ContextVar

from services.locale_es import ES, JS_STRINGS

LANGUAGES = ("en", "es")
DEFAULT_LANGUAGE = "en"
LANG_COOKIE = "lang"
LANG_COOKIE_MAX_AGE = 365 * 24 * 3600

_current = ContextVar("lang", default=DEFAULT_LANGUAGE)


def set_language(lang):
    _current.set(lang if lang in LANGUAGES else DEFAULT_LANGUAGE)


def current_language():
    return _current.get()


def tr(text, **values):
    """Translate an English string for the current language and fill its {placeholders}."""
    if _current.get() == "es":
        text = ES.get(text, text)
    return text.format(**values) if values else text


def js_strings():
    """Translations for the strings used by the static JavaScript files (empty in English)."""
    if _current.get() != "es":
        return {}
    return {text: ES[text] for text in JS_STRINGS if text in ES}


def ntr(singular, plural, count, **values):
    """Like tr(), choosing between a singular and a plural English text by count.
    {n} is available in the text and defaults to count (pass n= to format it differently)."""
    values.setdefault("n", count)
    return tr(singular if count == 1 else plural, **values)
