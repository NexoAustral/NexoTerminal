# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Ayudas de prueba del portapapeles X11 (solo para tests; usa python3-xlib).

Se ejecutan como procesos aparte, igual que lo haría otra aplicación, y solo
dentro del Xephyr privado de ``test_portapapeles.py``:

    python3 apoyo_portapapeles.py leer [CLIPBOARD|PRIMARY]
        Pide la selección como UTF8_STRING y la imprime en JSON.
    python3 apoyo_portapapeles.py poner TEXTO
        «Copia» TEXTO en CLIPBOARD como una aplicación externa sin GTK y lo
        sirve hasta que otra aplicación copie algo (o 120 s).
    python3 apoyo_portapapeles.py gestor REGISTRO
        Gestor de portapapeles mínimo con el protocolo freedesktop
        CLIPBOARD_MANAGER/SAVE_TARGETS (el que atiende csd-clipboard en
        Cinnamon): guarda el texto cuando una aplicación que sale se lo pide y
        lo sirve cuando el portapapeles queda sin dueño.

Estos procesos sondean con pausas cortas: son herramientas de prueba, no parte
de NexoTerminal (que no tiene bucles de sondeo).
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import sys
import time

from Xlib import X, Xatom, display
from Xlib.protocol import event


def _guard():
    disp = os.environ.get("DISPLAY")
    if not disp or os.environ.get("NEXO_XEPHYR_PRIVADO") != disp:
        sys.exit("apoyo_portapapeles: solo dentro del Xephyr privado de las pruebas")


def _notify(d, req, prop):
    ev = event.SelectionNotify(time=req.time, requestor=req.requestor,
                               selection=req.selection, target=req.target, property=prop)
    req.requestor.send_event(ev)
    d.flush()


def _serve(d, req, text, utf8, targets, string):
    if req.target == targets:
        req.requestor.change_property(req.property, Xatom.ATOM, 32, [targets, utf8, string])
    elif req.target in (utf8, string):
        req.requestor.change_property(req.property, req.target, 8, text)
    else:
        _notify(d, req, X.NONE)
        return
    _notify(d, req, req.property)


def leer(selection="CLIPBOARD", timeout=5.0):
    d = display.Display()
    w = d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
    prop = d.intern_atom("NEXO_PRUEBA")
    w.convert_selection(d.intern_atom(selection), d.intern_atom("UTF8_STRING"), prop,
                        X.CurrentTime)
    d.flush()
    end = time.time() + timeout
    while time.time() < end:
        while d.pending_events():
            e = d.next_event()
            if e.type == X.SelectionNotify:
                if e.property == X.NONE:
                    return None
                data = w.get_full_property(prop, X.AnyPropertyType, sizehint=10 ** 7)
                value = data.value if data else b""
                return value.decode() if isinstance(value, bytes) else str(value)
        time.sleep(0.01)
    return "<sin respuesta>"


def poner(text):
    d = display.Display()
    a = d.intern_atom
    clip, utf8, targets, string = a("CLIPBOARD"), a("UTF8_STRING"), a("TARGETS"), Xatom.STRING
    w = d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
    w.set_selection_owner(clip, X.CurrentTime)
    d.sync()
    print("listo", flush=True)
    data = text.encode()
    end = time.time() + 120
    while time.time() < end:
        while d.pending_events():
            e = d.next_event()
            if e.type == X.SelectionRequest:
                _serve(d, e, data, utf8, targets, string)
            elif e.type == X.SelectionClear:
                return
        time.sleep(0.01)


def gestor(log_path):
    d = display.Display()
    a = d.intern_atom
    mgr, clip, save = a("CLIPBOARD_MANAGER"), a("CLIPBOARD"), a("SAVE_TARGETS")
    utf8, targets, prop = a("UTF8_STRING"), a("TARGETS"), a("NEXO_GESTOR")
    w = d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
    w.set_selection_owner(mgr, X.CurrentTime)
    d.sync()
    log = open(log_path, "a", encoding="utf-8")

    def say(text):
        log.write(text + "\n")
        log.flush()

    say("listo")
    saved, pending, owning = None, None, False
    while True:
        if not d.pending_events():
            if saved is not None and not owning and d.get_selection_owner(clip) == X.NONE:
                w.set_selection_owner(clip, X.CurrentTime)
                d.sync()
                owning = True
                say("sirve CLIPBOARD")
            time.sleep(0.02)
            continue
        e = d.next_event()
        if e.type == X.SelectionRequest and e.selection == mgr and e.target == save:
            say("SAVE_TARGETS")
            pending = e
            w.convert_selection(clip, utf8, prop, e.time)
            d.flush()
        elif e.type == X.SelectionNotify and pending is not None:
            if e.property != X.NONE:
                data = w.get_full_property(prop, X.AnyPropertyType, sizehint=10 ** 7)
                saved = data.value if data else b""
                say("guardado " + json.dumps(saved.decode(errors="replace")))
            _notify(d, pending, pending.property)
            pending = None
        elif e.type == X.SelectionRequest and e.selection == clip and saved is not None:
            _serve(d, e, saved, utf8, targets, Xatom.STRING)
        elif e.type == X.SelectionClear and e.atom == clip:
            owning, saved = False, None
            say("olvidado: otra aplicación copió")


if __name__ == "__main__":
    _guard()
    command, args = sys.argv[1], sys.argv[2:]
    if command == "leer":
        print(json.dumps(leer(*args)))
    elif command == "poner":
        poner(args[0])
    elif command == "gestor":
        gestor(args[0])
    else:
        sys.exit(f"orden desconocida: {command}")
