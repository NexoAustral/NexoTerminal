# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Esquemas de colores del terminal (0.3.0-beta.5).

Un esquema define todos los colores del área del terminal: fondo, texto,
cursor, selección, componentes del prompt de NexoTerminal, sugerencias de
órdenes y los 16 colores ANSI que usan las aplicaciones. Es independiente del
tema de la interfaz y de la tipografía: elegir un esquema no cambia la fuente.

Los colores de los enlaces no son configurables: VTE 0.76 no ofrece ninguna
función para ello (los subraya con el color del propio texto).

Los esquemas ajenos reproducen los valores publicados por sus autores (ver
CREDITS.md): Dracula (Zeno Rocha, MIT), Solarized (Ethan Schoonover, MIT) y
Nord (Arctic Ice Studio, MIT). «CMD clásico» usa la paleta CGA de 16 colores.
"""

import copy
from .i18n import N_

# Campos de color de un esquema (además de «palette», 16 colores ANSI).
COLOR_FIELDS = (
    "foreground", "background", "cursor", "cursor_foreground",
    "selection_background", "selection_foreground", "suggestion",
    "prompt_user", "prompt_host", "prompt_path", "prompt_symbol",
)

_CGA = ["#000000", "#aa0000", "#00aa00", "#aa5500", "#0000aa", "#aa00aa", "#00aaaa", "#aaaaaa",
        "#555555", "#ff5555", "#55ff55", "#ffff55", "#5555ff", "#ff55ff", "#55ffff", "#ffffff"]
_SOL = {"base03": "#002b36", "base02": "#073642", "base01": "#586e75", "base00": "#657b83",
        "base0": "#839496", "base1": "#93a1a1", "base2": "#eee8d5", "base3": "#fdf6e3",
        "yellow": "#b58900", "orange": "#cb4b16", "red": "#dc322f", "magenta": "#d33682",
        "violet": "#6c71c4", "blue": "#268bd2", "cyan": "#2aa198", "green": "#859900"}
_SOL_PALETTE = [_SOL[k] for k in ("base02", "red", "green", "yellow", "blue", "magenta", "cyan",
                                  "base2", "base03", "orange", "base01", "base00", "base0",
                                  "violet", "base1", "base3")]

SCHEMES = {
    "nexo-dark": {
        "label": "Nexo Dark",
        "foreground": "#d7dae0", "background": "#222327",
        "cursor": "#e8e8e8", "cursor_foreground": "#222327",
        "selection_background": "#3a4a63", "selection_foreground": "#f2f4f7",
        "suggestion": "#6e7075",
        "prompt_user": "#8fc56a", "prompt_host": "#8fc56a",
        "prompt_path": "#6ea6f0", "prompt_symbol": "#d7dae0",
        "palette": ["#2b2d31", "#e06c75", "#8fc56a", "#e5c07b", "#6ea6f0", "#c58ae0",
                    "#56b6c2", "#c8ccd4", "#5c6370", "#ff7b85", "#a6d98a", "#f0d08e",
                    "#8cbcff", "#d7a4f0", "#7fd0da", "#f2f4f7"],
    },
    "nexo-light": {
        "label": "Nexo Light",
        "foreground": "#2b2d31", "background": "#f6f6f7",
        "cursor": "#2b2d31", "cursor_foreground": "#f6f6f7",
        "selection_background": "#c5d8f5", "selection_foreground": "#2b2d31",
        "suggestion": "#a1a2a4",
        "prompt_user": "#3d8b1f", "prompt_host": "#3d8b1f",
        "prompt_path": "#2f6fd0", "prompt_symbol": "#2b2d31",
        "palette": ["#2b2d31", "#c0392b", "#3d8b1f", "#9a6b00", "#2f6fd0", "#8e44ad",
                    "#16848f", "#b9bcc2", "#5c6370", "#e0473a", "#4fa82a", "#b88400",
                    "#4a86e8", "#a75cc5", "#1fa2ad", "#f2f4f7"],
    },
    "dracula": {
        "label": "Dracula",
        "foreground": "#f8f8f2", "background": "#282a36",
        "cursor": "#f8f8f2", "cursor_foreground": "#282a36",
        "selection_background": "#44475a", "selection_foreground": "#f8f8f2",
        "suggestion": "#6272a4",
        "prompt_user": "#50fa7b", "prompt_host": "#50fa7b",
        "prompt_path": "#bd93f9", "prompt_symbol": "#ff79c6",
        "palette": ["#21222c", "#ff5555", "#50fa7b", "#f1fa8c", "#bd93f9", "#ff79c6",
                    "#8be9fd", "#f8f8f2", "#6272a4", "#ff6e6e", "#69ff94", "#ffffa5",
                    "#d6acff", "#ff92df", "#a4ffff", "#ffffff"],
    },
    "solarized-dark": {
        "label": "Solarized Dark",
        "foreground": _SOL["base0"], "background": _SOL["base03"],
        "cursor": _SOL["base1"], "cursor_foreground": _SOL["base03"],
        "selection_background": _SOL["base02"], "selection_foreground": _SOL["base1"],
        "suggestion": _SOL["base01"],
        "prompt_user": _SOL["green"], "prompt_host": _SOL["green"],
        "prompt_path": _SOL["blue"], "prompt_symbol": _SOL["base1"],
        "palette": list(_SOL_PALETTE),
    },
    "solarized-light": {
        "label": "Solarized Light",
        "foreground": _SOL["base00"], "background": _SOL["base3"],
        "cursor": _SOL["base01"], "cursor_foreground": _SOL["base3"],
        "selection_background": _SOL["base2"], "selection_foreground": _SOL["base01"],
        "suggestion": _SOL["base1"],
        "prompt_user": _SOL["green"], "prompt_host": _SOL["green"],
        "prompt_path": _SOL["blue"], "prompt_symbol": _SOL["base01"],
        "palette": list(_SOL_PALETTE),
    },
    "nord": {
        "label": "Nord",
        "foreground": "#d8dee9", "background": "#2e3440",
        "cursor": "#d8dee9", "cursor_foreground": "#2e3440",
        "selection_background": "#434c5e", "selection_foreground": "#eceff4",
        "suggestion": "#616e88",
        "prompt_user": "#a3be8c", "prompt_host": "#a3be8c",
        "prompt_path": "#88c0d0", "prompt_symbol": "#81a1c1",
        "palette": ["#3b4252", "#bf616a", "#a3be8c", "#ebcb8b", "#81a1c1", "#b48ead",
                    "#88c0d0", "#e5e9f0", "#4c566a", "#bf616a", "#a3be8c", "#ebcb8b",
                    "#81a1c1", "#b48ead", "#8fbcbb", "#eceff4"],
    },
    "retro-green": {
        "label": "Retro Green",
        "foreground": "#33ff66", "background": "#0b120b",
        "cursor": "#33ff66", "cursor_foreground": "#0b120b",
        "selection_background": "#1f5f2f", "selection_foreground": "#ccffcc",
        "suggestion": "#1f8f3f",
        "prompt_user": "#66ff88", "prompt_host": "#66ff88",
        "prompt_path": "#b8ffc8", "prompt_symbol": "#33ff66",
        # Tonos de fósforo, pero cada color ANSI conserva su matiz: las
        # aplicaciones siguen distinguiendo rojo, amarillo, azul…
        "palette": ["#0b120b", "#ff5f5f", "#33ff66", "#d7ff5f", "#5fafff", "#d787ff",
                    "#5fffd7", "#b8ffc8", "#2f5f3a", "#ff8787", "#87ffa0", "#efff9f",
                    "#87c7ff", "#e7afff", "#9fffe7", "#e8ffe8"],
    },
    "cmd": {
        "label": "CMD Clásico",
        "foreground": "#aaaaaa", "background": "#000000",
        "cursor": "#aaaaaa", "cursor_foreground": "#000000",
        "selection_background": "#aaaaaa", "selection_foreground": "#000000",
        "suggestion": "#555555",
        "prompt_user": "#aaaaaa", "prompt_host": "#aaaaaa",
        "prompt_path": "#aaaaaa", "prompt_symbol": "#aaaaaa",
        "palette": list(_CGA),
    },
}

DEFAULT = "nexo-dark"
CUSTOM = "custom"
IDS = tuple(SCHEMES) + (CUSTOM,)
LABELS = {key: value["label"] for key, value in SCHEMES.items()}
LABELS[CUSTOM] = N_("Custom")     # el único que se traduce: los demás son nombres propios


def values(name: str) -> dict:
    """Copia de los colores de un esquema predefinido (sin la etiqueta)."""
    scheme = SCHEMES.get(name, SCHEMES[DEFAULT])
    return {k: copy.deepcopy(v) for k, v in scheme.items() if k != "label"}


def complete(custom) -> dict:
    """Esquema personalizado completo: los campos que falten o no sean válidos
    se toman de Nexo Dark (compatibilidad con archivos antiguos o editados)."""
    result = values(DEFAULT)
    if isinstance(custom, dict):
        for field in COLOR_FIELDS:
            if _is_color(custom.get(field)):
                result[field] = custom[field].lower()
        palette = custom.get("palette")
        if isinstance(palette, list) and len(palette) == 16 and all(map(_is_color, palette)):
            result["palette"] = [c.lower() for c in palette]
    return result


def effective(prefs) -> dict:
    """Colores en uso según las preferencias."""
    name = prefs.get("appearance.color_scheme")
    if name == CUSTOM:
        return complete(prefs.get("appearance.custom_scheme"))
    return values(name)


def prompt_colors(prefs) -> dict:
    """Colores del prompt (campos de ``prompt.PromptSpec``) del esquema en uso."""
    scheme = effective(prefs)
    return {"color_user": scheme["prompt_user"], "color_host": scheme["prompt_host"],
            "color_path": scheme["prompt_path"], "color_symbol": scheme["prompt_symbol"]}


def _is_color(value) -> bool:
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True
