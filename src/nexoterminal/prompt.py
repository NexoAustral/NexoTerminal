# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Prompt personalizado (solo visual y solo en las sesiones de NexoTerminal).

El prompt se construye aquí como una cadena PS1 y llega al shell como dato
(variable de entorno que el archivo de integración asigna, nunca evalúa).
Los textos del usuario se validan: no pueden contener nada que Bash
interprete al mostrar el prompt (``\\``, ``$``, acentos graves, ``!``) ni
caracteres de control. Los nombres reales del usuario y del equipo no se
modifican: solo cambia lo que se muestra.

Los directorios se muestran con ``\\w``/``\\W`` o ``${PWD}``: Bash no vuelve a
expandir el resultado, así que un directorio llamado ``$(orden)`` se muestra
tal cual y nunca se ejecuta (comprobado en las pruebas).

Las rutas siempre son las reales de Linux: el antiguo perfil «CMD retro»
(rutas ficticias «C:\\…») se retiró en la Etapa 3.1; el aspecto de consola
clásica es solo tipográfico (perfil «CMD clásico» de Apariencia).
"""

import os
import socket
import unicodedata
from dataclasses import dataclass, replace
from .i18n import N_, _

PROFILES = ("original", "linux", "minimal", "nexoaustral", "custom")
PROFILE_LABELS = {
    "original": N_("User’s original"),
    "linux": N_("Classic Linux"),
    "minimal": N_("Minimal"),
    "nexoaustral": "NexoAustral",
    "custom": N_("Custom"),
}
PATH_STYLES = ("short", "full", "base")
PATH_LABELS = {
    "short": N_("Short (~/proyectos)"),
    "full": N_("Full (/home/user/proyectos)"),
    "base": N_("Current folder only"),
}
SYMBOLS = ("$", ">", "❯", "#", "»", "λ")
MAX_TEXT = 32
MAX_SYMBOL = 4

# Fragmentos PS1 escritos por NexoTerminal (no por el usuario).
_PATH_PS1 = {
    "short": r"\w",
    "full": "${PWD}",
    "base": r"\W",
}
# Título de la ventana como el de Debian/Mint («usuario@equipo: dir»): la
# detección del directorio lógico de NexoTerminal lo utiliza.
_TITLE_PS1 = r"\[\e]0;\u@\h: \w\a\]"


class PromptError(ValueError):
    pass


def validate_text(value: str, limit: int = MAX_TEXT, field: str = None) -> str:
    field = field or _("The text")
    if not isinstance(value, str):
        raise PromptError(_("{field} must be text.").format(field=field))
    if len(value) > limit:
        raise PromptError(_("{field} allows at most {limit} characters.").format(
            field=field, limit=limit))
    for ch in value:
        if ch in "\\$`!":
            raise PromptError(_("{field} cannot contain “{char}”: Bash would interpret it.").format(
                field=field, char=ch))
        category = unicodedata.category(ch)
        if category in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp") or ch == "\x7f":
            raise PromptError(_("{field} cannot contain control characters.").format(field=field))
    return value


def validate_symbol(value: str) -> str:
    if value == "$":
        return value          # se traduce a «\\$» (muestra «#» para root), nunca a texto libre
    value = validate_text(value, MAX_SYMBOL, _("The symbol"))
    if not value.strip():
        raise PromptError(_("The symbol cannot be empty."))
    return value


@dataclass(frozen=True)
class PromptSpec:
    show_user: bool = True
    show_host: bool = True
    user_text: str = ""            # vacío = nombre real
    host_text: str = ""            # vacío = nombre real del equipo
    path_style: str = "short"
    symbol: str = "$"
    two_lines: bool = False
    color_user: str = "#8fc56a"
    color_host: str = "#8fc56a"
    color_path: str = "#6ea6f0"
    color_symbol: str = "#d7dae0"


PRESETS = {
    "linux": PromptSpec(),
    "minimal": PromptSpec(show_user=False, show_host=False, path_style="base", symbol="❯",
                          color_path="#56b6c2", color_symbol="#c58ae0"),
    "nexoaustral": PromptSpec(path_style="short", symbol="❯", two_lines=True,
                              color_user="#6ea6f0", color_host="#8b9099",
                              color_path="#e5c07b", color_symbol="#56b6c2"),
}


def preset_spec(name: str, prefs) -> PromptSpec:
    """Perfil predefinido con los colores del esquema de colores en uso
    (0.3.0-beta.5): la forma la da el perfil y los colores, el esquema."""
    from . import schemes
    return replace(PRESETS[name], **schemes.prompt_colors(prefs))


def spec_from_prefs(prefs) -> PromptSpec:
    """Especificación efectiva (None para el prompt original del usuario).

    Los perfiles predefinidos usan los colores del esquema; «Personalizado»
    conserva los colores elegidos por el usuario."""
    profile = prefs.get("prompt.profile")
    if profile == "original":
        return None
    if profile in PRESETS:
        return preset_spec(profile, prefs)
    g = prefs.get
    return PromptSpec(show_user=g("prompt.show_user"), show_host=g("prompt.show_host"),
                      user_text=g("prompt.user_text"), host_text=g("prompt.host_text"),
                      path_style=g("prompt.path_style"), symbol=g("prompt.symbol"),
                      two_lines=g("prompt.two_lines"), color_user=g("prompt.color_user"),
                      color_host=g("prompt.color_host"), color_path=g("prompt.color_path"),
                      color_symbol=g("prompt.color_symbol"))


def _color(hex_color: str) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return rf"\[\e[38;2;{r};{g};{b}m\]"


_RESET = r"\[\e[0m\]"


def _symbol_ps1(symbol: str) -> str:
    # «$» se muestra como «#» para root, igual que el prompt de Debian.
    return r"\$" if symbol == "$" else symbol


def build_ps1(spec: PromptSpec) -> str:
    """Cadena PS1 segura para ``spec`` (textos ya validados)."""
    validate_text(spec.user_text, field=_("The user name"))
    validate_text(spec.host_text, field=_("The computer name"))
    validate_symbol(spec.symbol)
    if spec.path_style not in PATH_STYLES:
        raise PromptError(_("Invalid path style."))
    parts = []
    who = ""
    if spec.show_user:
        who += _color(spec.color_user) + (spec.user_text or r"\u")
    if spec.show_host:
        if spec.show_user:
            who += _color(spec.color_host) + "@"
        who += _color(spec.color_host) + (spec.host_text or r"\h")
    if who:
        parts.append(who + _RESET + (":" if not spec.two_lines else " "))
    parts.append(_color(spec.color_path) + _PATH_PS1[spec.path_style] + _RESET)
    first = "".join(parts)
    symbol = _color(spec.color_symbol) + _symbol_ps1(spec.symbol) + _RESET
    if spec.two_lines:
        return _TITLE_PS1 + first + r"\n" + symbol + " "
    return _TITLE_PS1 + first + symbol + " "


def preview(spec: PromptSpec, cwd: str = None, user: str = None, host: str = None) -> list:
    """Vista previa: lista de líneas, cada una lista de (texto, color)."""
    if spec is None:
        return []
    user = spec.user_text or user or _real_user()
    host = spec.host_text or host or socket.gethostname().split(".")[0]
    cwd = cwd or os.path.expanduser("~/proyectos")
    home = os.path.expanduser("~")
    short = "~" + cwd[len(home):] if cwd == home or cwd.startswith(home + "/") else cwd
    path = {"short": short, "full": cwd, "base": os.path.basename(cwd.rstrip("/")) or "/"}[spec.path_style]
    if spec.path_style == "base" and cwd == home:
        path = "~"
    first = []
    if spec.show_user:
        first.append((user, spec.color_user))
    if spec.show_host:
        if spec.show_user:
            first.append(("@", spec.color_host))
        first.append((host, spec.color_host))
    if first:
        first.append((":" if not spec.two_lines else " ", None))
    first.append((path, spec.color_path))
    symbol = "#" if spec.symbol == "$" and os.geteuid() == 0 else spec.symbol
    if spec.two_lines:
        return [first, [(symbol + " ", spec.color_symbol)]]
    return [first + [(symbol + " ", spec.color_symbol)]]


def _real_user() -> str:
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except (KeyError, ImportError):
        return os.environ.get("USER", "user")


def customize(spec: PromptSpec, **changes) -> PromptSpec:
    return replace(spec, **changes)

