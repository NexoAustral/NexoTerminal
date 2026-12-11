# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Cliente Wayland externo para las pruebas de portapapeles (integracion_wayland.py).

    python3 apoyo_wayland.py leer          → imprime JSON con CLIPBOARD y PRIMARY
    python3 apoyo_wayland.py poner TEXTO   → al recibir una tecla, ocupa CLIPBOARD

En Wayland un cliente solo recibe la selección con el foco del teclado y solo puede
ocuparla en respuesta a una acción del usuario (número de serie de un evento de
entrada); por eso abre una ventana pequeña y espera el foco o una tecla real.
Termina solo (tiempo máximo) y no guarda nada.
"""

import json
import os
import sys

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402


def main():
    mode = sys.argv[1]
    display = Gdk.Display.get_default()
    backend = GObject.type_name(display.__gtype__)
    win = Gtk.Window(title=f"apoyo-wayland-{mode}")
    win.set_default_size(200, 80)
    win.add(Gtk.Label(label=mode))
    done = {"ok": False}

    def finish(result):
        if not done["ok"]:
            done["ok"] = True
            result["backend"] = backend
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if mode == "leer":
                Gtk.main_quit()

    def read_now(*_a):
        GLib.timeout_add(300, lambda: (finish({
            "clipboard": Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text(),
            "primary": Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY).wait_for_text()}), False)[1])
        return False

    def on_key(*_a):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(sys.argv[2], -1)
        finish({"puesto": sys.argv[2]})
        # Sigue siendo el dueño del portapapeles, pero deja el foco a la otra ventana.
        GLib.timeout_add(300, lambda: (win.hide(), False)[1])
        return True

    if mode == "leer":
        win.connect("focus-in-event", read_now)
    else:
        win.connect("key-press-event", on_key)
        print(json.dumps({"listo": True, "backend": backend}), flush=True)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    GLib.timeout_add_seconds(int(os.environ.get("APOYO_TIEMPO", "20")), Gtk.main_quit)
    Gtk.main()
    if not done["ok"]:
        print(json.dumps({"error": "sin foco ni tecla", "backend": backend}), flush=True)


if __name__ == "__main__":
    main()
