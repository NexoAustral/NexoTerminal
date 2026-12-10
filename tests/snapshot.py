# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Captura ventanas de NexoTerminal a PNG (revisión visual manual).

Uso:
  python3 tests/snapshot.py SALIDA.png [--tabs N] [--search]
        [--popover projects|launchers|settings]
        [--window prefs[:página]|history|editor]
        [--pref clave=valor_json ...] [--type TEXTO] [--menu] [--new-menu]

Usa una configuración temporal (no lee ni modifica la del usuario) y un
historial de ejemplo (no muestra comandos reales).
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

_tmp = tempfile.mkdtemp(prefix="nexoterminal-captura-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_tmp, "config")
os.environ["XDG_STATE_HOME"] = os.path.join(_tmp, "state")
_hist = os.path.join(_tmp, "bash_history")
with open(_hist, "w", encoding="utf-8") as fh:
    fh.write("\n".join([
        "ls -la", "cd /proyectos/nexoterminal", "git status", "git log --oneline -5",
        "python3 -m unittest discover -s tests -p 'test_*.py' -v", "free -h",
        "export API_TOKEN=abc123secreto", "sudo apt update", "claude",
        "grep -rn \"TODO\" src/", "du -sh ~/Descargas", "htop",
    ]) + "\n")
os.environ["HISTFILE"] = _hist

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402

# Carpeta de ejemplo: /proyectos si existe en este equipo; si no, la personal.
DEMO_DIR = os.environ.get("NEXO_DEMO_DIR") or (
    "/proyectos" if os.path.isdir("/proyectos") else os.path.expanduser("~"))


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main():
    out = sys.argv[1]
    tabs = int(arg("--tabs", "1"))
    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    state = {"target": None}

    def capture():
        win = app.get_windows()[0]
        target = state["target"] or win
        gdkwin = target.get_window()
        w, h = gdkwin.get_width(), gdkwin.get_height()
        if "--new-menu" in sys.argv:
            # Gtk.Menu es una ventana emergente aparte: se captura la zona de la
            # ventana en la pantalla (servidor X anidado, solo NexoTerminal).
            frame = gdkwin.get_frame_extents()
            pb = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(),
                                            frame.x, frame.y, frame.width, frame.height)
        else:
            pb = Gdk.pixbuf_get_from_window(gdkwin, 0, 0, w, h)
        pb.savev(out, "png", [], [])
        print("saved", out, w, h)
        if state["target"] is not None and state["target"] is not win:
            state["target"].destroy()
        win.do_delete_event(None)
        return False

    def setup():
        win = app.get_windows()[0]
        i = 0
        while i < len(sys.argv):
            if sys.argv[i] == "--pref":
                key, value = sys.argv[i + 1].split("=", 1)
                app.prefs.set(key, json.loads(value))
                i += 1
            i += 1
        if any(a.startswith("prompt.") for a in sys.argv):
            # El prompt se aplica a las pestañas nuevas: la inicial (con el
            # prompt real del usuario) se sustituye antes de capturar.
            first = win.tabs.current()
            win.new_tab(DEMO_DIR)
            win.close_tab(first)
        for _ in range(tabs - 1):
            win.new_tab(DEMO_DIR)
        view = win.tabs.current()
        view.terminal.feed_child(f"ls {DEMO_DIR} | head -8\n".encode())  # solo capturas
        if "--search" in sys.argv:
            win.open_search()
            win.search.entry.set_text("nexo")
        if "--new-menu" in sys.argv:            # selector «Nueva pestaña / ventana»
            chooser = win.tabs.new_session.get_children()[-1]
            GLib.timeout_add(600, lambda: (chooser.set_active(True), False)[1])
        popover = arg("--popover")
        if popover:
            name = {"add": "launchers"}.get(popover, popover)
            win.sidebar.buttons[name].set_active(True)
        window = arg("--window")
        if window:
            kind, _, page = window.partition(":")
            if kind == "prefs":
                state["target"] = app.show_preferences(win, page or None)
            elif kind == "history":
                win.show_history()
                state["target"] = win._history_window
            elif kind == "editor":
                from nexoterminal.launcher_editor import LauncherEditor
                item = app.launchers.items()[2]
                state["target"] = LauncherEditor(win, item)
                state["target"].show()
        typed = arg("--type")
        if typed:
            def type_text():
                view.terminal.grab_focus()
                view.terminal.feed_child(typed.encode())
                if "--menu" in sys.argv:
                    GLib.timeout_add(400, lambda: (setattr(view.suggestions, "selected", 0),
                                                   view.terminal.queue_draw(), False)[2])
                return False
            GLib.timeout_add(700, type_text)
            GLib.timeout_add(2300, capture)
        else:
            GLib.timeout_add(1500, capture)
        return False

    app.connect("activate", lambda *_: None)
    GLib.timeout_add(900, setup)
    app.run([sys.argv[0], "-d", DEMO_DIR])


main()
