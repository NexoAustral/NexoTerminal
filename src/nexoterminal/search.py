# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Barra de búsqueda flotante sobre la salida del terminal."""

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from .keybindings import tooltip  # noqa: E402
from .widgets import icon_button  # noqa: E402
from .i18n import _  # noqa: E402


class SearchBar(Gtk.Revealer):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "next": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "previous": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "closed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                         transition_duration=120,
                         halign=Gtk.Align.END, valign=Gtk.Align.START)
        box = Gtk.Box(spacing=2)
        box.get_style_context().add_class("nexo-floating")
        box.get_style_context().add_class("nexo-searchbar")

        self.entry = Gtk.SearchEntry(width_chars=24, placeholder_text=_("Search the output"))
        self.entry.connect("search-changed", lambda *_: self.emit("changed"))
        self.entry.connect("key-press-event", self._on_key)
        self.entry.connect("stop-search", lambda *_: self.close())

        self.case_toggle = self._text_toggle("Aa", _("Match case"))
        self.regex_toggle = self._text_toggle(".*", _("Regular expression"))

        prev_btn = icon_button("go-up", tooltip(_("Previous"), "win.find-previous"), size=16, small=True)
        next_btn = icon_button("go-down", tooltip(_("Next"), "win.find-next"), size=16, small=True)
        close_btn = icon_button("close", _("Close search  (Esc)"), size=16, small=True)
        prev_btn.connect("clicked", lambda *_: self.emit("previous"))
        next_btn.connect("clicked", lambda *_: self.emit("next"))
        close_btn.connect("clicked", lambda *_: self.close())

        for widget in (self.entry, self.case_toggle, self.regex_toggle, prev_btn, next_btn, close_btn):
            box.pack_start(widget, False, False, 0)
        self.add(box)

    def _text_toggle(self, text, tip):
        toggle = Gtk.ToggleButton(label=text)
        toggle.get_style_context().add_class("nexo-text-toggle")
        toggle.set_can_focus(False)
        toggle.set_tooltip_text(tip)
        toggle.connect("toggled", lambda *_: self.emit("changed"))
        return toggle

    # -- estado ---------------------------------------------------------
    @property
    def pattern(self) -> str:
        return self.entry.get_text()

    @property
    def case_sensitive(self) -> bool:
        return self.case_toggle.get_active()

    @property
    def use_regex(self) -> bool:
        return self.regex_toggle.get_active()

    @property
    def is_open(self) -> bool:
        return self.get_reveal_child()

    def open(self) -> None:
        self.set_reveal_child(True)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def close(self) -> None:
        if self.get_reveal_child():
            self.set_reveal_child(False)
            self.emit("closed")

    def set_result(self, found: bool = True, error: str = None) -> None:
        style = self.entry.get_style_context()
        if error or not found:
            style.add_class("nexo-no-match")
        else:
            style.remove_class("nexo-no-match")
        self.entry.set_tooltip_text(_("Invalid expression: {error}").format(error=error) if error else None)

    def _on_key(self, _entry, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            # Intro busca hacia arriba (salida más reciente primero), Mayús+Intro hacia abajo
            self.emit("next" if event.state & Gdk.ModifierType.SHIFT_MASK else "previous")
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False
