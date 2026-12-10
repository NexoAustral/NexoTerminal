# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Iconos vectoriales monocromáticos.

Los SVG de ``assets/icons`` usan ``currentColor``. Se rasterizan al tamaño
lógico multiplicado por el factor de escala del monitor (HiDPI/4K) y con el
color de primer plano del widget, de modo que siguen el tema y se ven nítidos.
Las superficies se cachean; no hay temporizadores ni sondeos.
"""

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk  # noqa: E402

from . import paths  # noqa: E402

_svg_cache = {}
_surface_cache = {}


def _svg_source(name: str) -> str:
    if name not in _svg_cache:
        _svg_cache[name] = (paths.ICONS_DIR / f"nexo-{name}.svg").read_text(encoding="utf-8")
    return _svg_cache[name]


def _hex(color: Gdk.RGBA) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        round(color.red * 255), round(color.green * 255), round(color.blue * 255))


def render_pixbuf(name: str, size: int, color_hex: str) -> GdkPixbuf.Pixbuf:
    data = _svg_source(name).replace("currentColor", color_hex).encode("utf-8")
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.set_size(size, size)
    loader.write(data)
    loader.close()
    return loader.get_pixbuf()


class Icon(Gtk.Image):
    """Gtk.Image que se vuelve a dibujar al cambiar el tema o la escala."""

    def __init__(self, name: str, size: int = 20):
        super().__init__()
        self._name = name
        self._size = size
        self._key = None
        self.set_size_request(size, size)
        self.connect("style-updated", self._refresh)
        self.connect("notify::scale-factor", self._refresh)
        self.connect("realize", self._refresh)

    def set_icon(self, name: str) -> None:
        self._name = name
        self._key = None
        self._refresh()

    def _refresh(self, *_args) -> None:
        if not self.get_realized():
            return
        ctx = self.get_style_context()
        color = _hex(ctx.get_color(ctx.get_state()))
        scale = self.get_scale_factor()
        key = (self._name, self._size, scale, color)
        if key == self._key:
            return
        surface = _surface_cache.get(key)
        if surface is None:
            pixbuf = render_pixbuf(self._name, self._size * scale, color)
            surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None)
            _surface_cache[key] = surface
        self._key = key
        self.set_from_surface(surface)
