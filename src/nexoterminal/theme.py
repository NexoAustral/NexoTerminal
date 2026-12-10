# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Temas: paleta del terminal y hoja de estilos GTK de la interfaz."""

import json
from dataclasses import dataclass
from string import Template

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import paths  # noqa: E402
from .i18n import _  # noqa: E402

THEMES_DIR = paths.ASSETS_DIR / "themes"


def rgba(spec: str) -> Gdk.RGBA:
    color = Gdk.RGBA()
    if not color.parse(spec):
        raise ValueError(_("Invalid color: {color!r}").format(color=spec))
    return color


@dataclass
class Theme:
    name: str
    ui: dict
    terminal: dict

    @classmethod
    def load(cls, name: str = "dark") -> "Theme":
        with open(THEMES_DIR / f"{name}.json", encoding="utf-8") as fh:
            data = json.load(fh)
        palette = data["terminal"]["palette"]
        if len(palette) != 16:
            raise ValueError(_("The terminal palette must have 16 colors"))
        return cls(name=data["name"], ui=data["ui"], terminal=data["terminal"])

    def css(self) -> str:
        template = (THEMES_DIR / "nexo.css").read_text(encoding="utf-8")
        return Template(template).substitute(self.ui)

    # Colores ya convertidos para Vte.Terminal
    def terminal_colors(self):
        t = self.terminal
        return (rgba(t["foreground"]), rgba(t["background"]),
                [rgba(c) for c in t["palette"]])


_provider = None


def install_css(theme: Theme, extra: str = "") -> None:
    """Instala (o reemplaza) la hoja de estilos de la aplicación.

    ``extra``: reglas generadas a partir de las preferencias (transparencia).
    """
    global _provider
    screen = Gdk.Screen.get_default()
    if _provider is not None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _provider)
    _provider = Gtk.CssProvider()
    _provider.load_from_data((theme.css() + "\n" + extra).encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(
        screen, _provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
