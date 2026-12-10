# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Fuentes incluidas con NexoTerminal (solo para este proceso).

La fuente del perfil «CMD clásico» (PxPlus IBM EGA 8x14, de *The Ultimate
Oldschool PC Font Pack* de VileR, CC BY-SA 4.0; ver ``assets/fonts/``) se
registra como fuente de aplicación de fontconfig: queda disponible solo dentro
de NexoTerminal, sin copiarla a las carpetas de fuentes del usuario o del
sistema y sin regenerar ninguna caché. Desinstalar el paquete la elimina.

fontconfig (``libfontconfig.so.1``) ya es dependencia de GTK 3: no se añade
ninguna dependencia nueva. Si no está o falla, el perfil usa su aproximación
vectorial (``appearance.CMD_FALLBACKS``).
"""

import ctypes

from .paths import ASSETS_DIR

FONTS_DIR = ASSETS_DIR / "fonts"
# (familia, archivo dentro de assets/fonts/)
BUNDLED_FONTS = (
    ("PxPlus IBM EGA 8x14", "pxplus-ibm-ega-8x14/PxPlus_IBM_EGA_8x14.ttf"),
)

_registered = None


def register_bundled_fonts() -> list:
    """Registra las fuentes incluidas una sola vez; devuelve las familias añadidas.

    Llamar antes de crear widgets (al iniciar la aplicación): así el mapa de
    fuentes de Pango ya las incluye. Si ya existía, se le avisa del cambio.
    """
    global _registered
    if _registered is not None:
        return _registered
    _registered = []
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
        add_file = fontconfig.FcConfigAppFontAddFile
        add_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        add_file.restype = ctypes.c_int
    except (OSError, AttributeError):
        return _registered
    for family, relative in BUNDLED_FONTS:
        path = FONTS_DIR / relative
        if path.is_file() and add_file(None, str(path).encode()):
            _registered.append(family)
    if _registered:
        _notify_pango()
    return _registered


def ensure_registered() -> list:
    """Vuelve a registrar las fuentes si fontconfig se recargó y las perdió.

    GTK reinicia fontconfig (``FcInitReinitialize``) cuando el sistema avisa de
    un cambio de fuentes; la configuración nueva ya no incluye las fuentes de
    aplicación. Se comprueba con la lista de familias de Pango (sin E/S) y solo
    si falta alguna se vuelve a añadir.
    """
    global _registered
    if not _registered:
        return register_bundled_fonts()
    try:
        import gi
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import PangoCairo
        present = {f.get_name() for f in PangoCairo.FontMap.get_default().list_families()}
    except (ImportError, ValueError):
        return _registered
    if all(family in present for family in _registered):
        return _registered
    _registered = None
    return register_bundled_fonts()


def _notify_pango() -> None:
    """Si Pango ya creó su mapa de fuentes, que relea la configuración."""
    try:
        import gi
        gi.require_version("PangoCairo", "1.0")
        gi.require_version("PangoFc", "1.0")
        from gi.repository import PangoCairo, PangoFc
        font_map = PangoCairo.FontMap.get_default()
        if isinstance(font_map, PangoFc.FontMap):
            PangoFc.FontMap.config_changed(font_map)
    except (ImportError, ValueError, AttributeError):
        pass
