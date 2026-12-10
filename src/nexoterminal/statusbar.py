# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Barra de estado inferior: mensajes breves a la izquierda, datos discretos a la derecha.

- Los mensajes se ocultan con un único temporizador de un disparo; un mensaje
  nuevo cancela el anterior. Sin sondeo.
- Solo se informa de lo que realmente ha ocurrido («Comando enviado a la
  terminal», nunca «comando completado»).
- Nunca se muestran contraseñas, el contenido del portapapeles ni comandos:
  los mensajes son textos fijos de este módulo (más, como mucho, un detalle
  breve que no procede del usuario, p. ej. el motivo de un bloqueo).
- La zona derecha (shell, codificación, pestañas, sesión ocupada) se
  actualiza en respuesta a señales.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .i18n import N_, _, ngettext  # noqa: E402

READY = N_("Ready")
COPIED = N_("Text copied")
PASTED = N_("Text pasted")
INSERTED = N_("Command inserted")
SENT = N_("Command sent to the terminal")
CLEARED = N_("Screen cleared")
SCROLLBACK_CLEARED = N_("Scrollback cleared")
TAB_OPENED = N_("New tab opened")
TAB_CLOSED = N_("Tab closed")
PREFS_SAVED = N_("Preferences saved")
LAUNCHER_CREATED = N_("Quick launcher created")
FAVORITE_ADDED = N_("Favorite folder added")
EXPORTED = N_("Settings exported")
IMPORTED = N_("Settings imported")
PATH_UNAVAILABLE = N_("Path not available")
SESSION_BUSY = N_("Session busy")
BLOCKED = N_("Action blocked for safety")
CANCELLED = N_("Cancelled")
OUTPUT_SAVED = N_("Output saved")
TAB_RENAMED = N_("Tab renamed")
CLEAR_UNAVAILABLE = N_("Clear screen is only available at the shell prompt")
WINDOW_OPENED = N_("New window opened")

MESSAGES = (READY, COPIED, PASTED, INSERTED, SENT, CLEARED, SCROLLBACK_CLEARED, TAB_OPENED,
            TAB_CLOSED, PREFS_SAVED, LAUNCHER_CREATED, FAVORITE_ADDED, EXPORTED, IMPORTED,
            PATH_UNAVAILABLE, SESSION_BUSY, BLOCKED, CANCELLED, OUTPUT_SAVED, TAB_RENAMED,
            CLEAR_UNAVAILABLE, WINDOW_OPENED)
WARNINGS = (PATH_UNAVAILABLE, SESSION_BUSY, BLOCKED, CLEAR_UNAVAILABLE)
MAX_DETAIL = 90


class StatusBar(Gtk.Box):
    def __init__(self, duration: int = 3):
        super().__init__(spacing=12)
        self.get_style_context().add_class("nexo-statusbar")
        self.duration = duration
        self._timer = 0
        self.message = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.message.get_style_context().add_class("nexo-status-message")
        self.busy = Gtk.Label(label=_("Running"), no_show_all=True)
        self.busy.get_style_context().add_class("nexo-status-busy")
        self.busy.set_tooltip_text(_("The current tab is running a command"))
        self.shell = Gtk.Label()
        self.encoding = Gtk.Label(label="UTF-8")
        self.tabs = Gtk.Label()
        self.pack_start(self.message, True, True, 0)
        for widget in (self.busy, self.shell, self.encoding, self.tabs):
            widget.get_style_context().add_class("nexo-status-info")
            self.pack_start(widget, False, False, 0)
        for widget in (self.message, self.shell, self.encoding, self.tabs):
            widget.show()                 # «busy» solo aparece cuando corresponde
        self.connect("destroy", lambda *_: self._cancel())

    # -- mensajes ------------------------------------------------------------
    def show_message(self, text: str, detail: str = "") -> None:
        if text not in MESSAGES:
            raise ValueError(f"unknown status message: {text!r}")   # error de programación
        detail = (detail or "").replace("\n", " ").strip()
        if len(detail) > MAX_DETAIL:
            detail = detail[:MAX_DETAIL - 1] + "…"
        shown = _(text)
        self.message.set_text(f"{shown}: {detail}" if detail else shown)
        context = self.message.get_style_context()
        if text in WARNINGS:
            context.add_class("warning")
        else:
            context.remove_class("warning")
        self._cancel()
        self._timer = GLib.timeout_add_seconds(max(1, self.duration), self._expire)

    def _expire(self):
        self._timer = 0
        self.message.set_text("")
        return GLib.SOURCE_REMOVE

    def _cancel(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    @property
    def text(self) -> str:
        return self.message.get_text()

    @property
    def timer_active(self) -> bool:
        return bool(self._timer)

    # -- información ----------------------------------------------------------
    def set_info(self, shell: str, tabs: int, busy) -> None:
        """``busy``: True/False si se sabe con certeza; None si no (se oculta)."""
        self.shell.set_text(shell)
        self.tabs.set_text(ngettext("{n} tab", "{n} tabs", tabs).format(n=tabs))
        self.busy.set_visible(bool(busy))
