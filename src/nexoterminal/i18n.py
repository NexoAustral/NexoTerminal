# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Internacionalización con GNU gettext (Etapa 3.2).

- El **inglés es el idioma original**: los textos del código son ``msgid`` en
  inglés y se muestran tal cual si no hay traducción (respaldo).
- Las traducciones son catálogos ``po/<idioma>.po`` compilados en
  ``locale/<idioma>/LC_MESSAGES/nexoterminal.mo``. Un idioma nuevo no requiere
  tocar el código: basta con su ``.po`` compilado (ver ``docs/i18n.md``).
- El idioma se elige en Preferencias (``interface.language``) y se aplica al
  **iniciar** NexoTerminal: los textos se traducen al construir cada widget y la
  ventana principal no se reconstruye en caliente (contiene las terminales).
- Solo cambia el idioma de la interfaz. Los procesos que se ejecutan dentro de
  la terminal reciben exactamente el entorno regional original
  (:func:`child_environment`).
- ``NEXOTERMINAL_LANGUAGE`` (desarrollo y traducción) fuerza un idioma por
  encima de la preferencia, p. ej. para probar un catálogo nuevo.
"""

import contextlib
import gettext
import os
import re

DOMAIN = "nexoterminal"
DEFAULT = "en"                 # idioma original y de respaldo
SYSTEM = "system"              # valor de la preferencia: idioma del sistema
OVERRIDE_ENV = "NEXOTERMINAL_LANGUAGE"
LOCALE_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                           "..", "..", "locale"))
_CODE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")

# Entorno regional original del proceso, antes de que setup() ajuste LANGUAGE
# para los textos propios de GTK. Se restaura en los procesos hijos.
_ORIGINAL_LANGUAGE = os.environ.get("LANGUAGE")

_translation = gettext.NullTranslations()
_active = DEFAULT
_catalogs = {}                 # caché de catálogos (builtin_text)


def _(text: str) -> str:
    return _translation.gettext(text)


def N_(text: str) -> str:
    """Marca un texto para traducir sin traducirlo aún (se traduce al mostrarlo)."""
    return text


def NC_(context: str, text: str) -> str:
    """Como :func:`N_`, con contexto (se traduce con :func:`pgettext`)."""
    return text


def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)


def pgettext(context: str, text: str) -> str:
    return _translation.pgettext(context, text)


# ------------------------------------------------------------- catálogos
def is_language_code(value) -> bool:
    return isinstance(value, str) and bool(_CODE.match(value))


def available_languages(locale_dir: str = None) -> list:
    """Códigos con catálogo compilado (sin el inglés, que es el original)."""
    base = locale_dir or LOCALE_DIR
    try:
        names = os.listdir(base)
    except OSError:
        return []
    return sorted(code for code in names if is_language_code(code) and code != DEFAULT
                  and os.path.isfile(os.path.join(base, code, "LC_MESSAGES", DOMAIN + ".mo")))


def _catalog(code: str, locale_dir: str = None):
    key = (code, locale_dir or LOCALE_DIR)
    if key not in _catalogs:
        try:
            _catalogs[key] = gettext.translation(DOMAIN, key[1], languages=[code])
        except OSError:
            _catalogs[key] = None
    return _catalogs[key]


def language_name(code: str, locale_dir: str = None) -> str:
    """Nombre del idioma en ese idioma (cabecera ``X-Language-Name`` del .po)."""
    if code == DEFAULT:
        return "English"
    catalog = _catalog(code, locale_dir)
    name = catalog.info().get("x-language-name", "") if catalog else ""
    return name or code


def system_languages(environ=None) -> list:
    """Idiomas preferidos del sistema, en el orden de gettext.

    ``es_CL.UTF-8`` → ``["es_CL", "es"]``. «C»/«POSIX» equivalen al inglés.
    """
    env = os.environ if environ is None else environ
    if env is os.environ:
        env = dict(os.environ)
        if _ORIGINAL_LANGUAGE is None:
            env.pop("LANGUAGE", None)
        else:
            env["LANGUAGE"] = _ORIGINAL_LANGUAGE
    locale_name = ""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if env.get(var):
            locale_name = env[var]
            break
    candidates = []
    if locale_name not in ("", "C", "POSIX") and not locale_name.startswith("C."):
        # LANGUAGE solo cuenta si la configuración regional no es «C» (como en glibc).
        candidates.extend((env.get("LANGUAGE") or "").split(":"))
    candidates.append(locale_name)
    result = []
    for item in candidates:
        base = item.split(".")[0].split("@")[0]
        if base in ("C", "POSIX"):
            base = DEFAULT
        for code in (base, base.split("_")[0]):
            if is_language_code(code) and code not in result:
                result.append(code)
    return result or [DEFAULT]


def resolve(choice, environ=None, locale_dir: str = None) -> str:
    """Idioma efectivo de una preferencia: ``en``, un código con catálogo o
    ``system`` (primer idioma del sistema con catálogo; si no, inglés)."""
    available = available_languages(locale_dir)
    if choice == SYSTEM:
        for code in system_languages(environ):
            if code == DEFAULT or code in available:
                return code
        return DEFAULT
    return choice if choice in available else DEFAULT


def setup(choice, environ=None, locale_dir: str = None, set_env: bool = True) -> str:
    """Activa el idioma de la interfaz y devuelve el código efectivo.

    ``NEXOTERMINAL_LANGUAGE`` tiene prioridad sobre ``choice``. Con ``set_env``
    se ajusta ``LANGUAGE`` de este proceso para que los textos propios de GTK
    (selector de archivos, menús de edición) sigan el mismo idioma; los
    procesos hijos reciben el valor original (:func:`child_environment`).
    """
    global _translation, _active
    forced = os.environ.get(OVERRIDE_ENV, "")
    if forced:
        choice = forced
    code = resolve(choice, environ, locale_dir)
    catalog = _catalog(code, locale_dir) if code != DEFAULT else None
    if catalog is None:
        code = DEFAULT
    _translation = catalog or gettext.NullTranslations()
    _active = code
    if set_env:
        os.environ["LANGUAGE"] = code
    return code


def active_language() -> str:
    return _active


def child_environment(base=None) -> dict:
    """Entorno para procesos hijos: el de este proceso con ``LANGUAGE`` original."""
    env = dict(os.environ if base is None else base)
    if _ORIGINAL_LANGUAGE is None:
        env.pop("LANGUAGE", None)
    else:
        env["LANGUAGE"] = _ORIGINAL_LANGUAGE
    return env


@contextlib.contextmanager
def original_language_environment():
    """Restaura ``LANGUAGE`` tal como estaba al iniciar mientras dura el bloque.

    Para APIs que copian el entorno del proceso al lanzar un hijo (VTE) y no
    permiten quitar variables. Se usa solo en el hilo principal."""
    current = os.environ.get("LANGUAGE")
    _set_language_env(_ORIGINAL_LANGUAGE)
    try:
        yield
    finally:
        _set_language_env(current)


def _set_language_env(value) -> None:
    if value is None:
        os.environ.pop("LANGUAGE", None)
    else:
        os.environ["LANGUAGE"] = value


def builtin_text(stored: str, msgid: str, locale_dir: str = None) -> str:
    """Texto de un elemento de ejemplo (accesos y favoritos predeterminados).

    Si el usuario no lo ha cambiado (coincide con el original en inglés o con
    su traducción a cualquier idioma disponible), se muestra en el idioma
    actual. Un nombre personalizado se muestra siempre tal cual.
    """
    if stored == msgid:
        return _(msgid)
    for code in available_languages(locale_dir):
        catalog = _catalog(code, locale_dir)
        if catalog is not None and catalog.gettext(msgid) == stored:
            return _(msgid)
    return stored


# Idioma forzado para desarrollo y pruebas: activo desde la importación, de modo
# que también los módulos usados sin la aplicación muestran ese idioma.
if os.environ.get(OVERRIDE_ENV):
    setup(os.environ[OVERRIDE_ENV], set_env=False)
