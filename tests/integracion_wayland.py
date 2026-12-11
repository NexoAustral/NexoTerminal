# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""NexoTerminal con el backend Wayland nativo de GTK (no XWayland).

Lo lanza ``test_wayland.py`` dentro de un compositor Wayland real y aislado (muffin
``--wayland --nested --no-x11`` en un Xephyr privado, o weston sin pantalla en la CI),
sin ``DISPLAY``: si GTK no pudiera usar Wayland, no arrancaría. Las teclas son reales:
se inyectan con XTest en el Xephyr (``NEXO_XEPHYR_ENTRADA``) y el compositor las
entrega a sus clientes Wayland; sin esa variable, las pruebas de teclado se omiten.

Fase ``app`` (``NEXO_WAYLAND_FASE``): backend, entorno del terminal, órdenes,
fuente privada de CMD clásico, transparencia, menús y desplegables, ventana nueva,
geometría, reinicio, atajos y portapapeles/selección primaria con otro cliente.
Fase ``persistencia``: copia un texto y se cierra; ``test_wayland.py`` comprueba
después si el texto sigue disponible (depende del compositor).
El resultado va a ``NEXO_WAYLAND_DIR/resultado-FASE.json``.
"""

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
PHASE = os.environ["NEXO_WAYLAND_FASE"]
TMP = Path(os.environ["NEXO_WAYLAND_DIR"]) / PHASE
TMP.mkdir(parents=True, exist_ok=True)
for name, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                  ("XDG_CACHE_HOME", "cache")):
    os.environ[name] = str(TMP / sub)
    os.makedirs(os.environ[name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(TMP / "bash_history")
os.environ.pop("NEXOTERMINAL_LANGUAGE", None)
INPUT_DISPLAY = os.environ.get("NEXO_XEPHYR_ENTRADA")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, GObject, Gtk, Vte  # noqa: E402

from nexoterminal import appearance, geometry  # noqa: E402
from nexoterminal.application import (NexoTerminalApplication, relaunch_command,  # noqa: E402
                                      sanitize_environment)
from nexoterminal.readiness import State  # noqa: E402

checks = []


def check(name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})


def pump(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.01)


def wait_until(predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        pump(0.05)
        if predicate():
            return True
    return False


def screen(view):
    return view.terminal.get_text_format(Vte.Format.TEXT) or ""


class Keys:
    """Teclas reales: XTest en el Xephyr; el compositor anidado las pasa a Wayland."""

    def __init__(self, display_name):
        from Xlib import XK, display as xdisplay
        from Xlib.ext import xtest
        self.XK, self.xtest = XK, xtest
        self.d = xdisplay.Display(display_name)
        root = self.d.screen().root
        geo = root.get_geometry()
        xtest.fake_input(self.d, 6, x=geo.width // 2, y=geo.height // 2)   # MotionNotify
        self.d.sync()

    def press(self, *names):
        codes = [self.d.keysym_to_keycode(self.XK.string_to_keysym(n)) for n in names]
        for code in codes:
            self.xtest.fake_input(self.d, 2, code)                          # KeyPress
            self.d.sync()
        for code in reversed(codes):
            self.xtest.fake_input(self.d, 3, code)                          # KeyRelease
            self.d.sync()
        pump(0.3)


def helper(*args, timeout=25):
    return subprocess.Popen([sys.executable, str(HERE / "apoyo_wayland.py"), *args],
                            stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, APOYO_TIEMPO=str(timeout)))


def read_json(proc, timeout=20):
    """Siguiente línea JSON del cliente auxiliar, sin bloquear el bucle de GTK."""
    import select
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        ready, _, _ = select.select([proc.stdout], [], [], 0.05)
        if ready:
            line = proc.stdout.readline()
            if not line:
                return {"error": f"el cliente terminó (código {proc.poll()})"}
            if line.strip():
                return json.loads(line)
        pump(0.05)
    return {"error": "sin respuesta del cliente"}


def run_app():
    sanitize_environment()
    check("sin DISPLAY (no XWayland)", "DISPLAY" not in os.environ, os.environ.get("DISPLAY"))
    check("GDK_BACKEND no impuesto", "GDK_BACKEND" not in os.environ)
    # Posición guardada «de X11»: en Wayland no se lee ni se pierde.
    geometry.save(Path(os.environ["XDG_STATE_HOME"]) / "nexoterminal" / "window.json",
                  geometry.Geometry(900, 560, 123, 45, False))
    app = NexoTerminalApplication(unique=False)
    app.register(None)
    app.hold()
    display = Gdk.Display.get_default()
    check("backend Wayland nativo", appearance.is_wayland(display),
          GObject.type_name(display.__gtype__))
    work = TMP / "trabajo ñ"
    work.mkdir(exist_ok=True)
    win = app.open_window(str(work))
    win.present()
    check("ventana visible", wait_until(win.get_mapped, 10))
    view = win.tabs.current()
    check("prompt listo", wait_until(lambda: view.readiness() is State.READY, 15),
          view.readiness())

    # Entorno del terminal: el de Wayland, sin DISPLAY ni GDK_BACKEND añadidos.
    view.run_command("env | grep -E '^(WAYLAND_DISPLAY|DISPLAY|GDK_BACKEND)=' | sort; "
                     "echo FIN_$((40+2))")
    wait_until(lambda: "FIN_42" in screen(view), 10)
    text = screen(view)
    check("terminal: WAYLAND_DISPLAY heredado", "WAYLAND_DISPLAY=" in text, text[-300:])
    check("terminal: sin DISPLAY ni GDK_BACKEND",
          "\nDISPLAY=" not in text and "GDK_BACKEND=" not in text, text[-300:])
    wait_until(lambda: view.readiness() is State.READY, 10)

    # Fuente privada de CMD clásico (fontconfig de la aplicación) y vuelta atrás.
    prefs = app.prefs
    previous = view.terminal.get_font().to_string()
    prefs.set("appearance.font_profile", "cmd")
    pump(0.5)
    check("CMD clásico: PxPlus IBM EGA 8x14",
          view.terminal.get_font().get_family() == "PxPlus IBM EGA 8x14",
          view.terminal.get_font().to_string())
    prefs.set("appearance.font_profile", "standard")
    pump(0.5)
    check("fuente anterior restaurada", view.terminal.get_font().to_string() == previous)

    # Transparencia: Wayland siempre compone; la ventana usa un visual RGBA.
    check("transparencia disponible", appearance.translucency_available())
    prefs.set("appearance.opacity", 85)
    pump(0.5)
    check("opacidad aplicada", win.get_visual() == win.get_screen().get_rgba_visual())
    prefs.set("appearance.opacity", 100)

    # Menús emergentes y desplegables.
    win.open_popover("settings")
    check("menú Configuración (popover)", wait_until(
        lambda: win.settings_popover is not None and win.settings_popover.get_mapped(), 5))
    win.settings_popover.popdown()
    pump(0.3)
    prefs_win = app.show_preferences(win, "appearance")
    check("Preferencias visible", wait_until(prefs_win.get_mapped, 5))
    combos = [w for w in _descendants(prefs_win) if isinstance(w, Gtk.ComboBox)
              and w.get_mapped()]
    if combos:
        combos[0].popup()
        check("desplegable abierto", wait_until(lambda: combos[0].props.popup_shown, 5))
        combos[0].popdown()
    else:
        check("desplegable abierto", False, "sin selectores visibles")
    prefs_win.destroy()
    pump(0.3)

    # Ventana nueva independiente.
    before = len(app.get_windows())
    win.activate_action("new-window", None)
    check("ventana nueva", wait_until(lambda: len(app.get_windows()) == before + 1, 10))
    other = [w for w in app.get_windows() if w is not win and hasattr(w, "tabs")]
    if other:
        check("ventana nueva visible", wait_until(other[-1].get_mapped, 10))
        other[-1].do_delete_event(None)
        pump(1)

    # Geometría: tamaño restaurado; posición de X11 conservada (no se escribe 0,0).
    win.present()
    pump(0.5)
    width, height = win.get_size()
    check("tamaño restaurado", (width, height) == (900, 560), (width, height))
    win.resize(910, 570)
    pump(0.8)
    g = win._geometry
    check("posición guardada intacta en Wayland", (g.x, g.y) == (123, 45), (g.x, g.y))

    # Reinicio: la orden conserva el entorno Wayland sin forzar X11.
    _exe, _argv, env = relaunch_command()
    check("reinicio con WAYLAND_DISPLAY", "WAYLAND_DISPLAY" in env)
    check("reinicio sin GDK_BACKEND ni DISPLAY", "GDK_BACKEND" not in env and "DISPLAY" not in env)

    if not INPUT_DISPLAY:
        check("teclado real (omitido: sin XTest)", True, "solo con Xephyr")
    else:
        _keyboard_checks(app, win)
    win.do_delete_event(None)
    pump(1)
    app.release()


def _keyboard_checks(app, win):
    keys = Keys(INPUT_DISPLAY)
    win.present()
    focused = wait_until(lambda: win.is_active(), 10)
    check("foco del teclado", focused)
    view = win.tabs.current()
    wait_until(lambda: view.readiness() is State.READY, 10)

    # Atajo: Ctrl+Mayús+T abre una pestaña.
    tabs = win.tabs.count()
    keys.press("Control_L", "Shift_L", "t")
    check("atajo Ctrl+Mayús+T", wait_until(lambda: win.tabs.count() == tabs + 1, 5),
          win.tabs.count())
    view = win.tabs.current()
    wait_until(lambda: view.readiness() is State.READY, 10)

    # Teclear de verdad en el terminal.
    for ch in "echo tecladook":
        keys.press("space" if ch == " " else ch)
    keys.press("Return")
    check("texto tecleado llega a Bash", wait_until(
        lambda: screen(view).count("tecladook") >= 2, 5), screen(view)[-200:])
    wait_until(lambda: view.readiness() is State.READY, 10)

    # NexoTerminal → otro cliente: selección (PRIMARY) y Ctrl+Mayús+C (CLIPBOARD).
    view.run_command("echo WAYLAND_COPIA_ñ")
    wait_until(lambda: screen(view).count("WAYLAND_COPIA_ñ") >= 2, 5)
    view.terminal.select_all()
    pump(0.3)
    keys.press("Control_L", "Shift_L", "c")
    own = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
    check("Ctrl+Mayús+C copia", "WAYLAND_COPIA_ñ" in own, own[-80:])
    reader = helper("leer")
    got = read_json(reader)
    reader.wait(10)
    check("otro cliente Wayland lee CLIPBOARD", "WAYLAND_COPIA_ñ" in (got.get("clipboard") or ""),
          got)
    check("otro cliente Wayland lee PRIMARY", "WAYLAND_COPIA_ñ" in (got.get("primary") or ""),
          got)
    check("cliente externo también en Wayland", got.get("backend", "").startswith("GdkWayland"),
          got.get("backend"))

    # Otro cliente → NexoTerminal con Ctrl+Mayús+V.
    owner = helper("poner", "DESDE_OTRO_CLIENTE_€")
    ready = read_json(owner)
    pump(1.5)
    keys.press("x")                                   # acción del usuario en el otro cliente
    put = read_json(owner)
    check("otro cliente ocupa CLIPBOARD", put.get("puesto") == "DESDE_OTRO_CLIENTE_€",
          (ready, put))
    # En Wayland un cliente no puede quitarle el foco a otro (present() sin acción del
    # usuario no basta): el otro cliente oculta su ventana y el compositor lo devuelve.
    check("foco de vuelta en NexoTerminal", wait_until(lambda: win.is_active(), 10))
    wait_until(lambda: view.readiness() is State.READY, 5)
    keys.press("Control_L", "Shift_L", "v")
    check("Ctrl+Mayús+V pega el texto del otro cliente", wait_until(
        lambda: "DESDE_OTRO_CLIENTE_€" in screen(view), 5), screen(view)[-200:])
    view.terminal.feed_child(b"\x15")                 # Ctrl+U: borra la línea sin ejecutarla
    owner.terminate()
    owner.wait(10)


def _descendants(widget):
    found = [widget]
    if isinstance(widget, Gtk.Container):
        children = []
        widget.forall(lambda c, *_: children.append(c), None)
        for child in children:
            found.extend(_descendants(child))
    return found


def run_persistence():
    """Copia un texto con una acción real del usuario y cierra NexoTerminal."""
    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    app.register(None)
    app.hold()
    win = app.open_window(str(TMP))
    win.present()
    view = win.tabs.current()
    wait_until(lambda: view.readiness() is State.READY, 15)
    view.run_command("echo PERSISTE_WAYLAND_42")
    wait_until(lambda: screen(view).count("PERSISTE_WAYLAND_42") >= 2, 5)
    keys = Keys(INPUT_DISPLAY) if INPUT_DISPLAY else None
    wait_until(lambda: win.is_active(), 10)
    view.terminal.select_all()
    pump(0.3)
    if keys:
        keys.press("Control_L", "Shift_L", "c")
    else:
        win.copy()
    copied = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
    check("copiado antes de cerrar", "PERSISTE_WAYLAND_42" in copied, copied[-80:])
    win.do_delete_event(None)
    pump(1)
    app.release()


try:
    run_app() if PHASE == "app" else run_persistence()
except Exception:  # noqa: BLE001
    check("sin excepciones", False, traceback.format_exc())
(Path(os.environ["NEXO_WAYLAND_DIR"]) / f"resultado-{PHASE}.json").write_text(
    json.dumps(checks, ensure_ascii=False, indent=1))
