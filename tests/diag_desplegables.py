# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Diagnóstico manual de los selectores desplegables (Etapa 3.1).

Abre la ventana de Preferencias real de NexoTerminal, con una configuración
temporal (no lee ni modifica la del usuario), y al lado una ventana GTK
mínima con un selector de referencia. Registra, con la hora del servidor X,
las pulsaciones del ratón, la apertura y el cierre de cada lista, los cambios
de foco y las pérdidas de captura del puntero.

Uso (en el escritorio real, a mano; nada se automatiza):
  python3 tests/diag_desplegables.py [ARCHIVO_DE_REGISTRO]

Haga clic en varios selectores de las dos ventanas y cierre Preferencias.
El registro (por omisión, nexoterminal-diag-desplegables.txt en la carpeta
temporal) no contiene datos personales: solo eventos y nombres de widgets.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

_tmp = tempfile.mkdtemp(prefix="nexoterminal-diag-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_tmp, "config")
os.environ["XDG_STATE_HOME"] = os.path.join(_tmp, "state")
os.environ["HISTFILE"] = os.path.join(_tmp, "bash_history")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(),
                                                         "nexoterminal-diag-desplegables.txt")
_lines = []
_t0 = time.monotonic()


def log(text: str) -> None:
    line = f"{time.monotonic() - _t0:8.3f}  {text}"
    _lines.append(line)
    print(line, flush=True)


def describe(widget) -> str:
    name = type(widget).__name__
    if isinstance(widget, Gtk.ComboBox):
        model, active = widget.get_model(), widget.get_active()
        if model is not None and active >= 0 and model.get_n_columns() > 0:
            value = model[active][0]
            name += f"[{value}]" if isinstance(value, str) else ""
    return name


def watch_window(window, label: str) -> None:
    window.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
    window.connect("button-press-event", lambda _w, e: log(
        f"{label}: pulsación botón={e.button} tipo={e.type.value_nick} t={e.time}") or False)
    window.connect("button-release-event", lambda _w, e: log(
        f"{label}: liberación botón={e.button} t={e.time}") or False)
    window.connect("focus-in-event", lambda *_: log(f"{label}: recibe el foco") or False)
    window.connect("focus-out-event", lambda *_: log(f"{label}: pierde el foco") or False)
    window.connect("grab-broken-event", lambda *_: log(f"{label}: captura interrumpida") or False)


def watch_combos(widget) -> None:
    if isinstance(widget, Gtk.ComboBox) and not getattr(widget, "_diag", False):
        widget._diag = True
        widget.connect("notify::popup-shown", lambda w, _p: log(
            f"  {describe(w)}: lista {'ABIERTA' if w.props.popup_shown else 'cerrada'}"))
        widget.connect("changed", lambda w: log(f"  {describe(w)}: valor cambiado"))
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            watch_combos(child)


def reference_window() -> Gtk.Window:
    window = Gtk.Window(title="Referencia GTK (diagnóstico)")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
    box.pack_start(Gtk.Label(label="Selector GTK sin NexoTerminal, para comparar:"),
                   False, False, 0)
    combo = Gtk.ComboBoxText()
    for text in ("Uno", "Dos", "Tres"):
        combo.append_text(text)
    combo.set_active(0)
    box.pack_start(combo, False, False, 0)
    window.add(box)
    watch_window(window, "Referencia")
    watch_combos(window)
    window.show_all()
    return window


def main() -> int:
    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    settings = Gtk.Settings.get_default()

    def setup():
        win = app.get_windows()[0]
        log(f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
            f"  escala={win.get_scale_factor()}"
            f"  tema={settings.props.gtk_theme_name}"
            f"  animaciones={settings.props.gtk_enable_animations}"
            f"  sesión={os.environ.get('XDG_SESSION_TYPE', '?')}"
            f"  escritorio={os.environ.get('XDG_CURRENT_DESKTOP', '?')}")
        watch_window(win, "Principal")
        prefs = app.show_preferences(win)
        watch_window(prefs, "Preferencias")
        watch_combos(prefs)
        prefs.stack.connect("notify::visible-child", lambda s, _p: watch_combos(s))
        prefs.connect("destroy", lambda *_: finish(win))
        reference_window()
        log("Listo: haga clic en los selectores; cierre Preferencias para terminar.")
        return False

    def finish(win):
        with open(OUT, "w", encoding="utf-8") as fh:
            fh.write("\n".join(_lines) + "\n")
        print(f"Registro guardado en {OUT}", flush=True)
        GLib.idle_add(lambda: (win.destroy(), app.quit(), False)[2])

    app.connect("activate", lambda *_: None)
    GLib.timeout_add(600, setup)
    return app.run([sys.argv[0], "-d", tempfile.gettempdir()])


if __name__ == "__main__":
    sys.exit(main())
