# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Autocompletado en pantalla: texto predictivo gris y menú de coincidencias.

Se dibuja encima de ``Vte.Terminal`` (señal ``draw``, después de VTE): no hay
widgets añadidos, no se escribe nada en el PTY mientras se sugiere y nada se
ejecuta nunca. Solo se activa si la integración con Bash confirma que el shell
está mostrando su prompt (avisos P/C) **y** el modo del TTY y el proceso en
primer plano confirman que readline está editando (``readiness``). Durante una
contraseña, sudo, ssh, vim, nano, htop, Claude Code o cualquier otro programa
no se calcula ni se muestra nada y todas las teclas llegan intactas.

La línea escrita se lee de la fila del cursor, pero solo si empieza
exactamente por el texto del prompt que Bash acaba de comunicar.

Teclas (solo mientras hay una sugerencia visible; si no, llegan al shell):
- → o Fin (al final de la línea): acepta el texto predictivo;
- Ctrl+→: acepta la palabra siguiente del texto predictivo;
- ↓: entra en el menú; ↑/↓: se mueve; Intro o →: inserta la opción elegida
  (sin ejecutarla); Esc: cierra el menú. Tab sigue siendo el completado de Bash.
"""

import unicodedata

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, PangoCairo, Vte  # noqa: E402

from . import readiness  # noqa: E402
from .completion import Suggestions  # noqa: E402
from .i18n import N_, _  # noqa: E402

KIND_TAGS = {"history": N_("history"), "command": N_("command"), "alias": N_("alias"),
             "function": N_("function"), "dir": N_("folder"), "file": N_("file")}


def _kind_tag(kind: str) -> str:
    tag = KIND_TAGS.get(kind, "")
    return _(tag) if tag else ""


_MODS = (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
         | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK)
MENU_MAX_COLUMNS = 64


def _narrow(text: str) -> bool:
    return all(unicodedata.east_asian_width(ch) not in ("W", "F")
               and not unicodedata.combining(ch) for ch in text)


class SuggestionController:
    """Una instancia por pestaña. ``settings()`` devuelve las preferencias."""

    def __init__(self, view, engine, settings):
        self.view = view
        self.terminal = view.terminal
        self.engine = engine
        self.settings = settings
        self.suggestions = Suggestions()
        self.line = ""
        self.selected = -1
        self._menu_hidden = False
        self._dismissed = None
        self._idle = 0
        self._anchor = None         # (columna, fila) del cursor al calcular
        t = self.terminal
        self._handlers = [
            t.connect("contents-changed", self._on_contents),
            t.connect("key-press-event", self._on_key),
            t.connect_after("draw", self._on_draw),
            t.connect("focus-out-event", lambda *_: self.clear()),
        ]

    # -- ciclo de vida -------------------------------------------------------
    def destroy(self) -> None:
        if self._idle:
            GLib.source_remove(self._idle)
            self._idle = 0
        for handler in self._handlers:
            if self.terminal.handler_is_connected(handler):
                self.terminal.disconnect(handler)
        self._handlers = []

    def clear(self) -> None:
        had = bool(self.suggestions)
        self.suggestions = Suggestions()
        self.selected = -1
        self._menu_hidden = False
        if had:
            self.terminal.queue_draw()

    @property
    def visible(self) -> bool:
        return bool(self.suggestions)

    def menu_visible(self) -> bool:
        s = self.settings()
        items = self.suggestions.items
        if not s["menu"] or self._menu_hidden or not items:
            return False
        return len(items) >= 2 or not (s["inline"] and self.suggestions.inline)

    def inline_visible(self) -> bool:
        return bool(self.settings()["inline"] and self.suggestions.inline and self.selected < 0)

    # -- cálculo ---------------------------------------------------------------
    def _on_contents(self, _terminal) -> None:
        prompt = self.view.prompt
        if not (prompt.active and prompt.at_prompt and self.settings()["enabled"]):
            if self.suggestions:
                self.clear()
            return
        if not self._idle:
            self._idle = GLib.idle_add(self._compute)

    def refresh(self) -> None:
        """Recalcula ya (tras cambiar preferencias o aceptar una sugerencia)."""
        self._on_contents(self.terminal)

    def current_line(self):
        """Texto escrito tras el prompt o None si no puede leerse con certeza."""
        prompt = self.view.prompt
        if not (prompt.active and prompt.at_prompt):
            return None
        t = self.terminal
        col, row = t.get_cursor_position()
        before = t.get_text_range_format(Vte.Format.TEXT, row, 0, row, col)[0] if col else ""
        before = (before or "").split("\n")[0]
        after = t.get_text_range_format(Vte.Format.TEXT, row, col, row,
                                        t.get_column_count())[0] or ""
        if after.strip() or not _narrow(before) or len(before) > col:
            return None
        padded = before + " " * (col - len(before))      # VTE recorta los espacios finales
        if padded.startswith(prompt.text):
            return padded[len(prompt.text):]
        anchor = prompt.anchor
        if anchor is not None and anchor[1] == row and anchor[0] <= col \
                and padded[:anchor[0]].rstrip().endswith(prompt.text.rstrip()):
            return padded[anchor[0]:]      # prompt precedido de salida sin salto de línea
        return self._wrapped_line(col, row)

    def _wrapped_line(self, col, row):
        """Línea lógica que el ajuste visual reparte en varias filas, o None.

        VTE devuelve el rango ancla→cursor sin saltos de línea cuando las filas solo
        están ajustadas; un salto real (prompt secundario de una orden multilínea)
        aparece como «\\n» y entonces no se sugiere nada, como antes.
        """
        t, prompt = self.terminal, self.view.prompt
        anchor = prompt.anchor
        if anchor is None or row <= anchor[1]:
            return None
        acol, arow = anchor
        head = (t.get_text_range_format(Vte.Format.TEXT, arow, 0, arow, acol)[0] or "") \
            if acol else ""
        head = head.split("\n")[0].rstrip()
        expected = prompt.text.rstrip()
        # El prompt sigue justo antes del ancla (si el propio prompt ocupa varias filas,
        # en la fila del ancla solo está su final).
        if not head or not (head.endswith(expected) or expected.endswith(head)):
            return None
        text = t.get_text_range_format(Vte.Format.TEXT, arow, acol, row, col)[0] or ""
        rest = t.get_text_range_format(Vte.Format.TEXT, row, col, row + 1,
                                       t.get_column_count())[0] or ""
        if "\n" in text or rest.strip() or not _narrow(text):
            return None                    # orden multilínea, texto tras el cursor, anchos
        return text

    def _compute(self):
        self._idle = 0
        s = self.settings()
        if not s["enabled"] or not self.terminal.is_focus():
            self.clear()
            return GLib.SOURCE_REMOVE
        if self.view.readiness() not in (readiness.State.READY, readiness.State.EDITING):
            self.clear()
            return GLib.SOURCE_REMOVE
        line = self.current_line()
        if line is None or not line.strip() or line == self._dismissed:
            self.clear()
            return GLib.SOURCE_REMOVE
        self._dismissed = None
        if line != self.line:
            self.selected = -1
            self._menu_hidden = False
        self.line = line
        prompt = self.view.prompt
        self.suggestions = self.engine.suggest(
            line, self.view.current_directory(), prompt.aliases, prompt.functions,
            use_history=s["history"], use_commands=s["commands"], use_files=s["files"],
            limit=s["max_items"])
        if self.selected >= len(self.suggestions.items):
            self.selected = -1
        self._anchor = self.terminal.get_cursor_position()
        self.terminal.queue_draw()
        return GLib.SOURCE_REMOVE

    # -- aceptar -------------------------------------------------------------------
    def _insert(self, text: str) -> bool:
        if not text or "\n" in text:
            return False
        if self.view.readiness() not in (readiness.State.READY, readiness.State.EDITING):
            self.clear()
            return False
        self.view.paste_command(text)          # pegado protegido: nunca ejecuta
        self.clear()
        return True

    def accept_inline(self, word_only: bool = False) -> bool:
        text = self.suggestions.inline
        if word_only:
            stripped = text.lstrip(" ")
            cut = stripped.find(" ")
            text = text[:len(text) - len(stripped) + cut + 1] if cut >= 0 else text
        return self._insert(text)

    def accept_selected(self) -> bool:
        if not 0 <= self.selected < len(self.suggestions.items):
            return False
        return self._insert(self.suggestions.items[self.selected].insert)

    # -- teclado ---------------------------------------------------------------------
    def _on_key(self, _terminal, event) -> bool:
        if not self.suggestions:
            return False
        key = event.keyval
        mods = event.state & _MODS
        menu = self.menu_visible()
        if menu and self.selected >= 0:
            if mods:
                self._leave_menu()
                return False
            if key in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
                self.selected = (self.selected + 1) % len(self.suggestions.items)
            elif key in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
                self.selected -= 1          # por encima de la primera: se sale del menú
            elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Right):
                return self.accept_selected()
            elif key == Gdk.KEY_Escape:
                self._leave_menu(hide=True)
            else:
                self._leave_menu()
                return False                # cualquier otra tecla, al shell
            self.terminal.queue_draw()
            return True
        if menu and not mods and key in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self.selected = 0
            self.terminal.queue_draw()
            return True
        if menu and not mods and key == Gdk.KEY_Escape:
            self._leave_menu(hide=True)
            return True
        if self.inline_visible():
            if not mods and key in (Gdk.KEY_Right, Gdk.KEY_End, Gdk.KEY_KP_Right):
                return self.accept_inline()
            if mods == Gdk.ModifierType.CONTROL_MASK and key in (Gdk.KEY_Right, Gdk.KEY_KP_Right):
                return self.accept_inline(word_only=True)
            if key == Gdk.KEY_Escape:          # Esc llega a readline; solo se oculta
                self._dismissed = self.line
                self.clear()
        return False

    def _leave_menu(self, hide: bool = False) -> None:
        self.selected = -1
        if hide:
            self._menu_hidden = True
            if not self.inline_visible():
                self._dismissed = self.line
        self.terminal.queue_draw()

    # -- dibujo ------------------------------------------------------------------------
    def _geometry(self):
        t = self.terminal
        if self._anchor is None or t.get_cursor_position() != self._anchor:
            return None
        col, row = self._anchor
        top = int(round(t.get_vadjustment().get_value()))
        visible_row = row - top
        if not 0 <= visible_row < t.get_row_count():
            return None
        pad = t.get_style_context().get_padding(t.get_state_flags())
        cw, ch = t.get_char_width(), t.get_char_height()
        return col, visible_row, pad.left + col * cw, pad.top + visible_row * ch, cw, ch

    def _layout(self, text: str):
        layout = self.terminal.create_pango_layout(text)
        desc = self.terminal.get_font().copy()
        desc.set_size(int(desc.get_size() * self.terminal.get_font_scale()))
        layout.set_font_description(desc)
        return layout

    def _colors(self):
        style = getattr(self.view, "style", None)
        if style is None:
            return (0.85, 0.85, 0.85), (0.13, 0.13, 0.15)
        fg, bg = style.foreground, style.background
        return (fg.red, fg.green, fg.blue), (bg.red, bg.green, bg.blue)

    def _on_draw(self, terminal, cr) -> bool:
        if not self.suggestions:
            return False
        geom = self._geometry()
        if geom is None:
            return False
        col, vrow, x, y, cw, ch = geom
        fg, bg = self._colors()
        columns = terminal.get_column_count()
        if self.inline_visible():
            room = max(0, columns - col)
            text = self.suggestions.inline[:room]
            if text:
                layout = self._layout(text)
                ghost = getattr(self.view.style, "suggestion", None)
                if ghost is not None:            # color del esquema (0.3.0-beta.5)
                    cr.set_source_rgb(ghost.red, ghost.green, ghost.blue)
                else:
                    cr.set_source_rgba(*fg, 0.42)
                cr.move_to(x, y)
                PangoCairo.show_layout(cr, layout)
        if self.menu_visible():
            self._draw_menu(cr, col, vrow, x, y, cw, ch, fg, bg)
        return False

    def _draw_menu(self, cr, col, vrow, x, y, cw, ch, fg, bg) -> None:
        t = self.terminal
        items = self.suggestions.items
        tag_width = max(len(_kind_tag(i.kind)) for i in items)
        text_width = min(MENU_MAX_COLUMNS, max(len(i.display) for i in items))
        hint = _("↓ choose · Enter/→ insert · Esc close") if self.selected < 0 \
            else _("Enter/→ insert without running · Esc close")
        width_cols = max(text_width + tag_width + 4, len(hint) + 2)
        width = width_cols * cw
        rows = len(items) + 1
        height = rows * ch + 6
        area_w, area_h = t.get_allocated_width(), t.get_allocated_height()
        left = min(x, max(0, area_w - width - 4))
        top = y + ch + 2
        if top + height > area_h and y - height - 2 >= 0:
            top = y - height - 2
        mix = lambda a, b, k: tuple(a[i] * (1 - k) + b[i] * k for i in range(3))  # noqa: E731
        cr.save()
        cr.rectangle(left, top, width, height)
        cr.set_source_rgb(*mix(bg, fg, 0.10))
        cr.fill_preserve()
        cr.set_source_rgba(*fg, 0.35)
        cr.set_line_width(1)
        cr.stroke()
        for index, item in enumerate(items):
            row_y = top + 3 + index * ch
            if index == self.selected:
                cr.rectangle(left + 1, row_y, width - 2, ch)
                cr.set_source_rgb(*mix(bg, fg, 0.28))
                cr.fill()
            label = item.display if len(item.display) <= text_width \
                else item.display[:text_width - 1] + "…"
            cr.set_source_rgba(*fg, 1.0 if index == self.selected else 0.88)
            cr.move_to(left + cw, row_y)
            PangoCairo.show_layout(cr, self._layout(label))
            tag = _kind_tag(item.kind)
            cr.set_source_rgba(*fg, 0.45)
            cr.move_to(left + width - (len(tag) + 1) * cw, row_y)
            PangoCairo.show_layout(cr, self._layout(tag))
        cr.set_source_rgba(*fg, 0.45)
        cr.move_to(left + cw, top + 3 + len(items) * ch)
        PangoCairo.show_layout(cr, self._layout(hint))
        cr.restore()

