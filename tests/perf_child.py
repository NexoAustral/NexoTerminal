# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Proceso auxiliar de medición: abre NexoTerminal y, opcionalmente, ejecuta
un comando en la pestaña (como si el usuario lo escribiera). Termina con SIGTERM."""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from gi.repository import GLib  # noqa: E402

from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402

command = sys.argv[1] if len(sys.argv) > 1 else ""
sanitize_environment()
app = NexoTerminalApplication(unique=False)


def report():
    win = app.get_windows()[0]
    term = win.tabs.current().terminal
    print(f"GRID {term.get_column_count()}x{term.get_row_count()}", flush=True)
    if command:
        term.feed_child((command + "\n").encode())
    return False


def stop(*_):
    for win in app.get_windows():
        win.do_delete_event(None)
    return False


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
GLib.timeout_add(1500, report)
app.run([sys.argv[0], "-d", os.path.expanduser("~")])
