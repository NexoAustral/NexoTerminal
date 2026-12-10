# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.5 — selectores de Preferencias con clics reales del servidor X.

Lo lanza test_beta5.py dentro de un servidor X **privado** (Xephyr) que ella
misma crea y destruye: los clics se inyectan con XTest solo en ese servidor.
Se niega a ejecutarse si NEXO_XEPHYR_PRIVADO no coincide con DISPLAY: nunca
mueve el puntero ni pulsa nada en el escritorio del usuario.

Causa reproducida (GTK 3): la lista se abre al pulsar con el elemento activo
bajo el puntero; si el puntero se mueve 1 px antes de soltar (ratones de
1000 Hz), al soltar GTK activa ese elemento y la lista se cierra. Para cada
selector visible de cinco páginas se comprueba, con vibración de 1 px:
abre y sigue abierta al soltar · un clic en otra opción la elige · Escape y
clic fuera cierran sin cambiar · pulsar-arrastrar-soltar elige · teclado.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

if not os.environ.get("DISPLAY") or os.environ.get("NEXO_XEPHYR_PRIVADO") != os.environ["DISPLAY"]:
    sys.exit("integracion_desplegables: solo dentro del Xephyr privado de test_beta5.py")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_TMP = Path(tempfile.mkdtemp(prefix="nexoterminal-desp-"))
for _name, _sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                    ("XDG_RUNTIME_DIR", "run")):
    os.environ[_name] = str(_TMP / _sub)
    os.makedirs(os.environ[_name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(_TMP / "bash_history")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402
from Xlib import X, XK  # noqa: E402
from Xlib import display as xdisplay  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402

PAGES = ("appearance", "terminal", "interface", "completion", "prompt")


def pump(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.002)


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


class RealClickTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls.xd = xdisplay.Display()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.win = cls.app.open_window(str(_TMP))
        cls.win.present()
        pump(2)
        cls.prefs = cls.app.show_preferences(cls.win)
        pump(1.5)

    @classmethod
    def tearDownClass(cls):
        cls.prefs.destroy()
        pump(0.3)
        for window in list(cls.app.get_windows()):
            if hasattr(window, "do_delete_event"):
                window.do_delete_event(None)
        pump(1)
        cls.app.release()
        cls.xd.close()

    # -- entrada X real (solo en el Xephyr privado) -------------------------
    def move(self, x, y):
        xtest.fake_input(self.xd, X.MotionNotify, x=int(x), y=int(y))
        self.xd.sync()

    def click(self, x, y, jitter=True, hold=0.09):
        """Clic con vibración de 1 px mientras el botón está pulsado."""
        self.move(x, y)
        pump(0.15)
        xtest.fake_input(self.xd, X.ButtonPress, 1)
        self.xd.sync()
        start = time.monotonic()
        ctx = GLib.MainContext.default()
        while time.monotonic() - start < hold:
            if jitter:
                self.move(x + int((time.monotonic() - start) * 1000) % 2, y)
            time.sleep(0.001)
            while ctx.iteration(False):
                pass
        xtest.fake_input(self.xd, X.ButtonRelease, 1)
        self.xd.sync()
        pump(0.6)

    def drag_select(self, combo, x, y, index):
        self.move(x, y)
        pump(0.1)
        xtest.fake_input(self.xd, X.ButtonPress, 1)
        self.xd.sync()
        # La lista se abre al pulsar; bajo carga puede tardar más de 0,35 s
        # (p. ej. tras cambiar de esquema, que recolorea todas las pestañas).
        end = time.monotonic() + 2
        pump(0.35)
        while not combo.props.popup_shown and time.monotonic() < end:
            pump(0.05)
        self.assertTrue(combo.props.popup_shown, "la lista no se abrió al pulsar")
        if combo.props.popup_shown:
            ix, iy = self.item_xy(combo, index)
            for i in range(1, 11):
                self.move(x + (ix - x) * i // 10, y + (iy - y) * i // 10)
                pump(0.02)
        xtest.fake_input(self.xd, X.ButtonRelease, 1)
        self.xd.sync()
        pump(0.6)

    def key(self, name, modifier=None):
        codes = [self.xd.keysym_to_keycode(XK.string_to_keysym(n)) for n in (modifier, name) if n]
        for code in codes:
            xtest.fake_input(self.xd, X.KeyPress, code)
        for code in reversed(codes):
            xtest.fake_input(self.xd, X.KeyRelease, code)
        self.xd.sync()
        pump(0.4)

    @staticmethod
    def arrow_xy(combo):
        _ok, ox, oy = combo.get_window().get_origin()
        a = combo.get_allocation()
        return ox + a.x + a.width - 20, oy + a.y + a.height // 2

    @staticmethod
    def item_xy(combo, index):
        menu = Gtk.Menu.get_for_attach_widget(combo)[0]
        item = [i for i in menu.get_children() if i.get_visible()][index]
        _ok, ox, oy = item.get_window().get_origin()
        a = item.get_allocation()
        return ox + a.x + a.width // 2, oy + a.y + a.height // 2

    def combos(self, page):
        self.prefs.stack.set_visible_child_name(page)
        pump(0.4)
        return [w for w in walk(self.prefs.stack.get_visible_child())
                if isinstance(w, Gtk.ComboBox) and w.get_mapped() and w.get_sensitive()]

    # -- pruebas ------------------------------------------------------------
    def test_click_keeps_list_open_and_selects(self):
        checked = 0
        for page in PAGES:
            for index in range(len(self.combos(page))):
                combo = self.combos(page)[index]          # la página puede cambiar
                entry = combo.get_child() if combo.get_has_entry() else None
                value = (lambda: entry.get_text()) if entry else combo.get_active
                with self.subTest(page=page, selector=index):
                    combo.grab_focus()
                    pump(0.2)
                    x, y = self.arrow_xy(combo)
                    before = value()
                    count = len(combo.get_model())
                    other = (max(combo.get_active(), 0) + 1) % count
                    self.click(x, y)
                    self.assertTrue(combo.props.popup_shown, "se cerró al soltar")
                    self.click(*self.item_xy(combo, other))
                    self.assertFalse(combo.props.popup_shown)
                    self.assertNotEqual(value(), before, "no eligió la opción")
                    chosen = value()
                    self.click(x, y)
                    self.key("Escape")
                    self.assertFalse(combo.props.popup_shown, "Escape no la cerró")
                    self.click(x, y)
                    _ok, wx, wy = self.prefs.get_window().get_origin()
                    self.click(wx + 40, wy + self.prefs.get_allocated_height() - 20, jitter=False)
                    self.assertFalse(combo.props.popup_shown, "el clic fuera no la cerró")
                    self.assertEqual(value(), chosen, "Escape o clic fuera cambiaron el valor")
                    self.drag_select(combo, x, y, (other + 1) % count)
                    self.assertFalse(combo.props.popup_shown)
                    self.assertNotEqual(value(), chosen, "arrastrar y soltar no eligió")
                    combo.grab_focus()
                    pump(0.2)
                    if entry is not None:
                        self.key("Down", "Alt_L")          # selector con campo de texto
                    else:
                        self.key("space")
                    self.assertTrue(combo.props.popup_shown, "el teclado no la abrió")
                    self.key("Down")
                    self.key("Return")
                    self.assertFalse(combo.props.popup_shown)
                    checked += 1
                    if combo.props.popup_shown:
                        combo.popdown()
                        pump(0.2)
        self.assertGreaterEqual(checked, 12)


if __name__ == "__main__":
    unittest.main()
