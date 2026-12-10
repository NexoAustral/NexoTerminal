# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Paletas ANSI de las versiones anteriores (16 colores: 8 normales + 8 brillantes).

Desde la 0.3.0-beta.5 los colores ANSI forman parte de cada esquema de colores
(``schemes.py``). Estas paletas se conservan para migrar las preferencias
antiguas (``preferences.migrate_v3``); los nombres sirven para las ayudas.
"""

from .i18n import NC_, N_

PALETTES = {
    "tango": [
        "#2e3436", "#cc0000", "#4e9a06", "#c4a000", "#3465a4", "#75507b", "#06989a", "#d3d7cf",
        "#555753", "#ef2929", "#8ae234", "#fce94f", "#729fcf", "#ad7fa8", "#34e2e2", "#eeeeec",
    ],
    "solarized": [
        "#073642", "#dc322f", "#859900", "#b58900", "#268bd2", "#d33682", "#2aa198", "#eee8d5",
        "#002b36", "#cb4b16", "#586e75", "#657b83", "#839496", "#6c71c4", "#93a1a1", "#fdf6e3",
    ],
    "linux": [
        "#000000", "#aa0000", "#00aa00", "#aa5500", "#0000aa", "#aa00aa", "#00aaaa", "#aaaaaa",
        "#555555", "#ff5555", "#55ff55", "#ffff55", "#5555ff", "#ff55ff", "#55ffff", "#ffffff",
    ],
}

# Nombres de las paletas ANSI anteriores a los esquemas (solo para la migración y
# las pruebas; en inglés, se traducen al mostrarlos).
LABELS = {
    "theme": N_("Theme colors"),
    "tango": "Tango",
    "solarized": "Solarized",
    "linux": N_("Linux console"),
    "custom": NC_("palette", "Custom"),
}

# Nombres de los 8 colores ANSI (en inglés; se traducen al mostrarlos).
COLOR_NAMES = [N_("Black"), N_("Red"), N_("Green"), N_("Yellow"), N_("Blue"), N_("Magenta"),
               N_("Cyan"), N_("White")]
