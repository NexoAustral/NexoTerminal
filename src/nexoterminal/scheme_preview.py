# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Vista previa compacta de un esquema de colores (Preferencias → Apariencia).

Dibuja, con los colores del esquema y una fuente monoespaciada, un fragmento
de sesión ficticio: prompt, una orden, directorios y archivos, un enlace, una
advertencia, un error y el cursor. Solo dibuja: no inicia ningún proceso.
"""

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Pango, PangoCairo  # noqa: E402

from . import appearance  # noqa: E402
from .i18n import _, pgettext  # noqa: E402

PAD = 10


def _rgb(hex_color: str):
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _prompt(s):
    # Nombres de ejemplo traducibles (antes fijos en español).
    return [(pgettext("prompt preview", "user"), s["prompt_user"], ""),
            ("@" + pgettext("prompt preview", "computer"), s["prompt_host"], ""),
            (":", s["foreground"], ""),
            ("~/" + pgettext("prompt preview", "project"), s["prompt_path"], ""),
            ("$ ", s["prompt_symbol"], "")]


def preview_lines(s: dict) -> list:
    """Líneas de la vista previa: listas de (texto, color, atributos).
    Directorios, ejecutables, advertencias y errores usan los colores ANSI del
    esquema, como ``ls --color`` y la mayoría de las aplicaciones."""
    pal, fg = s["palette"], s["foreground"]
    return [
        _prompt(s) + [("ls --color", fg, "")],
        [("docs/", pal[4], "bold"), ("  ", fg, ""), ("src/", pal[4], "bold"), ("  ", fg, ""),
         ("README.md", fg, ""), ("  ", fg, ""), (_("build.sh"), pal[2], "bold")],
        [(_("More information: "), fg, ""), ("https://nexoaustral.tech", fg, "underline")],
        [(_("warning:"), pal[3], "bold"), (_(" 2 GB left"), fg, "")],
        [(_("error:"), pal[1], "bold"), (_(" “data.txt” does not exist"), fg, "")],
        _prompt(s) + [("CURSOR", s["cursor"], "")],
    ]


class SchemePreview(Gtk.DrawingArea):
    def __init__(self, scheme: dict):
        super().__init__()
        self.scheme = scheme
        self.get_style_context().add_class("nexo-scheme-preview")
        desc = Pango.FontDescription.from_string(appearance.system_monospace_font())
        desc.set_size(10 * Pango.SCALE)
        self._font = desc
        self._line_height = 0
        self.set_size_request(-1, 6 * 18 + 2 * PAD)
        self.connect("draw", self._on_draw)

    def set_scheme(self, scheme: dict) -> None:
        self.scheme = scheme
        self.queue_draw()

    def _layout(self, cr, text, attrs=""):
        layout = PangoCairo.create_layout(cr)
        desc = self._font.copy()
        if "bold" in attrs:
            desc.set_weight(Pango.Weight.BOLD)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        if "underline" in attrs:
            attr_list = Pango.AttrList()
            attr_list.insert(Pango.attr_underline_new(Pango.Underline.SINGLE))
            layout.set_attributes(attr_list)
        return layout

    def _on_draw(self, _widget, cr) -> bool:
        s = self.scheme
        width, height = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(*_rgb(s["background"]))
        cr.rectangle(0, 0, width, height)
        cr.fill()
        y = PAD
        for line in preview_lines(s):
            x = PAD
            line_height = 0
            for text, color, attrs in line:
                if text == "CURSOR":
                    probe = self._layout(cr, "M")
                    cw, ch = probe.get_pixel_size()
                    cr.set_source_rgb(*_rgb(s["cursor"]))
                    cr.rectangle(x, y, cw, ch)
                    cr.fill()
                    continue
                layout = self._layout(cr, text, attrs)
                cr.set_source_rgb(*_rgb(color))
                cr.move_to(x, y)
                PangoCairo.show_layout(cr, layout)
                w, h = layout.get_pixel_size()
                x += w
                line_height = max(line_height, h)
            y += line_height or 16
        return False
