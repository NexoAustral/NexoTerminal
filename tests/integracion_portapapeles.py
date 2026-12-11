# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.5 — copiar y pegar con el portapapeles X11 real.

Lo lanza ``test_portapapeles.py`` dentro de un servidor X **privado** (Xephyr)
que crea y destruye ella misma, con un gestor de portapapeles de prueba
(``apoyo_portapapeles.py gestor``). Teclas y clics se inyectan con XTest solo
en ese servidor: se niega a ejecutarse si NEXO_XEPHYR_PRIVADO no coincide con
DISPLAY. Firefox y xed, si están instalados, se abren ahí con un perfil y una
configuración temporales (Firefox, además, sin red).

Fases (NEXO_PORTA_FASE), con la misma configuración temporal (NEXO_PORTA_DIR):

- ``1`` (unittest, ``ClipboardTest``): misma pestaña, entre pestañas, pestaña
  nueva, entre ventanas, cerrar la pestaña y la ventana de origen, minimizar,
  CLIPBOARD frente a PRIMARY, pegado multilínea directo y sin Intro, fidelidad
  del texto, botones de la barra lateral, atajos y otras aplicaciones;
- ``salida`` (programa): NexoTerminal normal (``app.run``) copia un texto y se
  cierra: GTK lo entrega al gestor del sistema;
- ``2`` (unittest, ``AfterRestartTest``): el texto sigue disponible para otras
  aplicaciones y un NexoTerminal nuevo lo pega.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
import urllib.parse
from pathlib import Path

if not os.environ.get("DISPLAY") or os.environ.get("NEXO_XEPHYR_PRIVADO") != os.environ["DISPLAY"]:
    sys.exit("integracion_portapapeles: solo dentro del Xephyr privado de test_portapapeles.py")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
_TMP = Path(os.environ.get("NEXO_PORTA_DIR") or tempfile.mkdtemp(prefix="nexoterminal-porta-"))
PHASE = os.environ.get("NEXO_PORTA_FASE", "1")
for _name, _sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                    ("XDG_RUNTIME_DIR", "run")):
    os.environ[_name] = str(_TMP / _sub)
    os.makedirs(os.environ[_name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(_TMP / "bash_history")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402
from Xlib import X, XK  # noqa: E402
from Xlib import display as xdisplay  # noqa: E402
from Xlib.ext import xtest  # noqa: E402
from Xlib.protocol import event as xevent  # noqa: E402

from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

WORK = _TMP / "proyecto"
WORK.mkdir(exist_ok=True)
HELPER = str(HERE / "apoyo_portapapeles.py")
# Texto de fidelidad: varias líneas, órdenes, enlace, Unicode y tabulaciones.
RICH = ("echo «uno» ñandú € 日本 🙂\n"
        "https://nexoaustral.tech/ruta?q=ñ&x=1#frag\n"
        "\tsangría\tcolumna\n"
        "ls -la | grep 'a b'\n")
FINAL = "PERSISTE tras cerrar ñ\tfin"


def pump(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.002)


def wait_until(check, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        pump(0.05)
    return check()


def external(*args, timeout=15):
    """Ejecuta el ayudante en otro proceso sin bloquear el bucle de GTK
    (NexoTerminal tiene que poder responder a la petición de la selección)."""
    proc = subprocess.Popen([sys.executable, HELPER, *args], stdout=subprocess.PIPE, text=True)
    end = time.monotonic() + timeout
    while proc.poll() is None and time.monotonic() < end:
        pump(0.03)
    if proc.poll() is None:
        proc.kill()
        proc.communicate()
        return "<bloqueado>"
    return proc.communicate()[0]


def read_selection(selection="CLIPBOARD"):
    return json.loads(external("leer", selection))


def lines(view):
    rows = (view.terminal.get_text_format(Vte.Format.TEXT) or "").rstrip("\n").split("\n")
    while rows and not rows[-1].strip():
        rows.pop()
    return rows


def columns(text):
    """Ancho en celdas (tabuladores a 8 columnas; CJK, dos celdas)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text.expandtabs())


def visible_dialogs():
    return [w for w in Gtk.Window.list_toplevels()
            if isinstance(w, Gtk.Dialog) and w.get_visible()]


# ------------------------------------------------------- entrada X (privada)
class Input:
    def __init__(self):
        self.xd = xdisplay.Display()

    def close(self):
        self.xd.close()

    def move(self, x, y):
        xtest.fake_input(self.xd, X.MotionNotify, x=int(x), y=int(y))
        self.xd.sync()

    def button(self, number, press):
        xtest.fake_input(self.xd, X.ButtonPress if press else X.ButtonRelease, number)
        self.xd.sync()

    def click(self, x, y, number=1):
        self.move(x, y)
        pump(0.15)
        self.button(number, True)
        pump(0.08)
        self.button(number, False)
        pump(0.4)

    def drag(self, x0, y0, x1, y1):
        self.move(x0, y0)
        pump(0.15)
        self.button(1, True)
        pump(0.1)
        steps = 8
        for i in range(1, steps + 1):
            self.move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            pump(0.03)
        self.button(1, False)
        pump(0.4)

    def keys(self, *names):
        codes = [self.xd.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
        for code in codes:
            xtest.fake_input(self.xd, X.KeyPress, code)
            self.xd.sync()
            pump(0.03)
        for code in reversed(codes):
            xtest.fake_input(self.xd, X.KeyRelease, code)
            self.xd.sync()
            pump(0.03)
        pump(0.4)

    def activate(self, xid):
        """Pide al gestor de ventanas que active la ventana (como un clic en
        la barra de tareas) y le da el foco."""
        root = self.xd.screen().root
        win = self.xd.create_resource_object("window", xid)
        ev = xevent.ClientMessage(window=win,
                                  client_type=self.xd.intern_atom("_NET_ACTIVE_WINDOW"),
                                  data=(32, [2, X.CurrentTime, 0, 0, 0]))
        root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        win.raise_window()
        self.xd.sync()
        pump(0.4)
        win.set_input_focus(X.RevertToParent, X.CurrentTime)
        self.xd.sync()
        pump(0.4)

    def find_window(self, wm_class, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            root = self.xd.screen().root
            ids = root.get_full_property(self.xd.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
            for xid in (ids.value if ids else []):
                win = self.xd.create_resource_object("window", xid)
                try:
                    cls = win.get_wm_class() or ()
                except Exception:
                    continue
                if wm_class in cls:
                    return xid
            pump(0.3)
        return None

    def title(self, xid):
        win = self.xd.create_resource_object("window", xid)
        prop = win.get_full_property(self.xd.intern_atom("_NET_WM_NAME"), X.AnyPropertyType)
        value = prop.value if prop else b""
        return value.decode(errors="replace") if isinstance(value, bytes) else str(value)


def screen_point(widget, x, y):
    top = widget.get_toplevel()
    tx, ty = widget.translate_coordinates(top, int(x), int(y))
    _ok, ox, oy = top.get_window().get_origin()
    return ox + tx, oy + ty


def widget_center(widget):
    alloc = widget.get_allocation()
    return screen_point(widget, alloc.width / 2, alloc.height / 2)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls.input = Input()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.win = cls.app.open_window(str(WORK))
        cls.win.present()
        pump(2.5)

    @classmethod
    def tearDownClass(cls):
        for window in list(cls.app.get_windows()):
            if hasattr(window, "do_delete_event"):
                window.do_delete_event(None)
        pump(1.5)
        cls.app.release()
        cls.input.close()

    # -- utilidades ----------------------------------------------------------
    def view(self, win=None):
        return (win or self.win).tabs.current()

    def ready(self, view, timeout=10):
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, timeout),
                        f"estado {view.readiness()}")

    def focus(self, win, view=None):
        self.input.activate(win.get_window().get_xid())
        win.present()
        if view is not None:
            nb = win.tabs.notebook
            nb.set_current_page(nb.page_num(view))
            pump(0.2)
            view.focus_terminal()
        pump(0.3)

    def discard_line(self, view):
        view.terminal.feed_child(b"\x03")          # Ctrl+C en el prompt: descarta la línea
        self.ready(view)

    def show(self, view, text):
        """Imprime ``text`` en una fila propia tras limpiar; devuelve su fila."""
        self.ready(view)
        # Una sola orden: sin carrera entre «clear» y la impresión.
        view.run_command(f"clear && printf '%s\\n' {shlex.quote(text)}")
        self.assertTrue(wait_until(lambda: text in lines(view), 5), lines(view))
        self.ready(view)
        return lines(view).index(text)

    def cell(self, view, row, col):
        t = view.terminal
        cw, ch = t.get_char_width(), t.get_char_height()
        pad = t.get_style_context().get_padding(t.get_state_flags())
        return screen_point(t, pad.left + (col + 0.5) * cw, pad.top + (row + 0.5) * ch)

    def mouse_select(self, view, row, length):
        """Selecciona con el ratón (arrastre real) ``length`` columnas de una fila."""
        x0, y0 = self.cell(view, row, 0)
        x1, y1 = self.cell(view, row, length - 1)
        cw = view.terminal.get_char_width()
        self.input.drag(x0 - cw * 0.4, y0, x1 + cw * 0.45, y1)

    def copy_text(self, view, text):
        """Muestra ``text``, lo selecciona con el ratón y pulsa Ctrl+Mayús+C."""
        row = self.show(view, text)
        self.focus(view.get_toplevel(), view)
        self.mouse_select(view, row, columns(text))
        self.assertEqual(view.terminal.get_text_selected(Vte.Format.TEXT), text)
        self.input.keys("Control_L", "Shift_L", "c")
        self.assertTrue(wait_until(lambda: read_selection() == text, 5), read_selection())

    def paste_with_keys(self, view):
        self.focus(view.get_toplevel(), view)
        self.input.keys("Control_L", "Shift_L", "v")

    def assert_pasted(self, view, text):
        """El texto quedó en la línea de órdenes, sin ejecutarse."""
        self.assertTrue(wait_until(lambda: lines(view)[-1].endswith(text), 5), lines(view)[-3:])
        pump(0.3)
        self.assertIs(view.readiness(), State.EDITING)        # no se pulsó Intro
        self.discard_line(view)

    def paste_into_cat(self, view, expected, name):
        """Pega con Ctrl+Mayús+V en ``cat > archivo`` y compara byte a byte."""
        out = _TMP / name
        self.ready(view)
        view.run_command(f"cat > '{out}'")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM, 5))
        self.paste_with_keys(view)
        pump(0.6)
        self.assertEqual(visible_dialogs(), [])
        view.terminal.feed_child(b"\x04" if expected.endswith("\n") else b"\x04\x04")
        self.ready(view)
        self.assertEqual(out.read_text(encoding="utf-8"), expected)


@unittest.skipUnless(PHASE == "1", "fase 1")
class ClipboardTest(Base):
    def test_01_same_tab_with_shortcuts(self):
        view = self.view()
        self.copy_text(view, "copia-misma-pestaña-ñ")
        self.paste_with_keys(view)
        self.assert_pasted(view, "copia-misma-pestaña-ñ")

    def test_02_between_tabs_and_new_tab(self):
        source = self.view()
        self.copy_text(source, "entre-pestañas-€")
        other = self.win.new_tab(str(WORK))
        pump(1.5)
        self.ready(other)
        self.paste_with_keys(other)
        self.assert_pasted(other, "entre-pestañas-€")
        self.paste_with_keys(source)                         # vuelta a la de origen
        self.assert_pasted(source, "entre-pestañas-€")
        self.win.close_tab(other)
        pump(0.8)

    def test_03_between_windows(self):
        self.copy_text(self.view(), "entre-ventanas-日本")
        second = self.app.open_window(str(WORK))
        second.present()
        pump(2.5)
        try:
            self.ready(self.view(second))
            self.paste_with_keys(self.view(second))
            self.assert_pasted(self.view(second), "entre-ventanas-日本")
        finally:
            second.do_delete_event(None)
            pump(1)

    def test_04_source_tab_closed(self):
        source = self.win.new_tab(str(WORK))
        pump(1.5)
        self.copy_text(source, "pestaña-cerrada-ñ")
        ref = __import__("weakref").ref(source.terminal)
        self.win.close_tab(source)
        del source
        pump(1.5)
        __import__("gc").collect()
        pump(0.5)
        self.assertIsNone(ref(), "el VTE de origen se liberó")
        self.assertEqual(read_selection(), "pestaña-cerrada-ñ")      # otras aplicaciones
        self.paste_with_keys(self.view())
        self.assert_pasted(self.view(), "pestaña-cerrada-ñ")

    def test_05_source_window_closed(self):
        source_win = self.app.open_window(str(WORK))
        source_win.present()
        pump(2.5)
        self.copy_text(self.view(source_win), "ventana-cerrada-€")
        source_win.do_delete_event(None)
        pump(2)
        self.assertNotIn(source_win, self.app.get_windows())
        self.assertEqual(read_selection(), "ventana-cerrada-€")
        self.paste_with_keys(self.view())
        self.assert_pasted(self.view(), "ventana-cerrada-€")
        third = self.app.open_window(str(WORK))                 # ventana nueva
        third.present()
        pump(2.5)
        try:
            self.paste_with_keys(self.view(third))
            self.assert_pasted(self.view(third), "ventana-cerrada-€")
        finally:
            third.do_delete_event(None)
            pump(1)

    def test_06_minimize_and_restore(self):
        view = self.view()
        self.copy_text(view, "minimizar-restaurar")
        self.win.iconify()
        pump(1)
        self.assertEqual(read_selection(), "minimizar-restaurar")
        self.win.deiconify()
        self.win.present()
        pump(1)
        self.paste_with_keys(view)
        self.assert_pasted(view, "minimizar-restaurar")

    def test_07_selection_does_not_replace_clipboard(self):
        """CLIPBOARD (copia explícita) y PRIMARY (selección) son independientes."""
        view = self.view()
        self.assertFalse(self.app.prefs.get("clipboard.copy_on_select"))
        self.copy_text(view, "copiado-a-proposito")
        row = self.show(view, "solo-seleccionado")
        self.focus(self.win, view)
        self.mouse_select(view, row, columns("solo-seleccionado"))
        self.assertTrue(wait_until(lambda: read_selection("PRIMARY") == "solo-seleccionado", 5))
        self.assertEqual(read_selection(), "copiado-a-proposito")
        self.paste_with_keys(view)                                  # Ctrl+Mayús+V: CLIPBOARD
        self.assert_pasted(view, "copiado-a-proposito")
        x, y = self.cell(view, len(lines(view)) - 1, 30)
        self.input.click(x, y, number=2)                           # botón central: PRIMARY
        self.assert_pasted(view, "solo-seleccionado")

    def test_08_multiline_pastes_directly_without_enter(self):
        view = self.view()
        self.ready(view)
        view.run_command("clear")
        self.ready(view)
        for text in ("echo PRIMERA\necho SEGUNDA", "echo CON-SALTO-FINAL\n"):
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            self.paste_with_keys(view)
            pump(1)
            self.assertEqual(visible_dialogs(), [])                 # sin confirmación
            self.assertIs(view.readiness(), State.EDITING, lines(view)[-3:])
            shown = "\n".join(lines(view))
            for word in ("PRIMERA", "SEGUNDA", "CON-SALTO-FINAL"):
                if word in text:
                    self.assertEqual(shown.count(word), 1, shown)   # escrito, no ejecutado
            self.discard_line(view)
        self.assertNotIn("PRIMERA", (_TMP / "bash_history").read_text()
                         if (_TMP / "bash_history").exists() else "")

    def test_09_text_arrives_unchanged(self):
        """Multilínea, órdenes, enlace, Unicode y tabulaciones, byte a byte."""
        view = self.view()
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(RICH, -1)
        self.paste_into_cat(view, RICH, "pegado.txt")
        # En el prompt, con pegado entre corchetes: el tabulador no completa nada
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("printf '%s' 'X\tY' | od -An -c", -1)
        self.paste_with_keys(view)
        pump(0.6)
        view.terminal.feed_child(b"\r")                            # Intro del usuario
        self.assertTrue(wait_until(lambda: any("X  \\t   Y" in l for l in lines(view)), 5),
                        lines(view)[-3:])
        self.ready(view)

    def test_10_sidebar_buttons(self):
        view = self.view()
        buttons = self.win.sidebar.buttons
        row = self.show(view, "boton-copiar-ñ")
        self.focus(self.win, view)
        self.mouse_select(view, row, columns("boton-copiar-ñ"))
        self.input.click(*widget_center(buttons["win.copy"]))
        self.assertTrue(wait_until(lambda: read_selection() == "boton-copiar-ñ", 5))
        self.input.click(*widget_center(buttons["win.paste"]))
        self.assert_pasted(view, "boton-copiar-ñ")
        self.assertEqual(visible_dialogs(), [])

    def test_11_from_and_to_an_external_x_application(self):
        view = self.view()
        holder = subprocess.Popen([sys.executable, HELPER, "poner", "externo → nexo ñ\tx"],
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "listo")
            self.assertEqual(read_selection(), "externo → nexo ñ\tx")
            self.paste_into_cat(view, "externo → nexo ñ\tx", "desde-externo.txt")
        finally:
            self.copy_text(view, "nexo-a-externo")                  # le quita el portapapeles
            holder.communicate(timeout=10)
        self.assertEqual(read_selection(), "nexo-a-externo")

    # -- aplicaciones reales (aisladas) ------------------------------------
    def run_isolated(self, argv, env_extra, wm_class):
        env = dict(os.environ, **env_extra)
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        # La salida del programa se guarda para diagnosticar si no aparece la ventana.
        log_path = _TMP / f"{wm_class}.log"
        log = open(log_path, "wb")
        self.addCleanup(log.close)
        proc = subprocess.Popen(argv, env=env, start_new_session=True,
                                stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop_group, proc)
        xid = self.input.find_window(wm_class, timeout=40)
        if xid is None:
            log.flush()
            tail = log_path.read_text(errors="replace")[-2000:]
            self.fail(f"no apareció la ventana de {wm_class} (código de salida: {proc.poll()}; "
                      f"DISPLAY={env.get('DISPLAY')}, XAUTHORITY={env.get('XAUTHORITY')})\n"
                      f"orden: {' '.join(argv)}\nsalida:\n{tail}")
        pump(2)
        return xid

    @staticmethod
    def stop_group(proc):
        try:
            os.killpg(proc.pid, signal.SIGTERM)          # solo el grupo que creó la prueba
            proc.wait(15)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    @unittest.skipUnless(shutil.which("firefox") and shutil.which("unshare"),
                         "Firefox no instalado")
    def test_12_firefox_both_ways(self):
        base = _TMP / "firefox"
        profile = base / "perfil"
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "user.js").write_text("\n".join(
            f'user_pref("{k}", {v});' for k, v in (
                ("browser.shell.checkDefaultBrowser", "false"),
                ("datareporting.policy.dataSubmissionEnabled", "false"),
                ("browser.aboutwelcome.enabled", "false"),
                ("app.update.enabled", "false"),
                ("browser.sessionstore.resume_from_crash", "false"))) + "\n")
        page = base / "pagina.html"
        page.write_text(
            '<!DOCTYPE html><meta charset="utf-8"><title>inicio</title>'
            '<textarea id="t">Firefox → NexoTerminal ñ</textarea><script>'
            'const t=document.getElementById("t");'
            'function show(){document.title="V:"+encodeURIComponent(t.value)}'
            't.addEventListener("input",show);'
            'addEventListener("load",()=>{t.focus();t.select();show()});</script>',
            encoding="utf-8")
        # Sin red (espacio de nombres propio) y con perfil temporal. Ubuntu 24.04 restringe
        # por defecto los espacios de nombres de usuario sin privilegios (AppArmor): sin
        # ellos la prueba no puede aislar Firefox y debe fallar con la causa, no omitirse.
        check = subprocess.run(["unshare", "-rn", "true"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, "unshare -rn no está disponible (¿espacios de "
                         "nombres de usuario restringidos? kernel.apparmor_restrict_"
                         f"unprivileged_userns): {check.stderr.strip()}")
        argv = ["unshare", "-rn", "firefox", "--no-remote", "--new-instance",
                "--profile", str(profile), page.as_uri()]
        xid = self.run_isolated(argv, {"MOZ_ENABLE_WAYLAND": "0"}, "firefox")
        self.assertTrue(wait_until(lambda: self.input.title(xid).startswith("V:"), 20))
        value = lambda: urllib.parse.unquote(self.input.title(xid)[2:].rsplit(" — ", 1)[0])
        # NexoTerminal → Firefox
        view = self.view()
        self.copy_text(view, "nexo-a-firefox ñ €")
        self.input.activate(xid)
        self.input.keys("Control_L", "a")
        self.input.keys("Control_L", "v")
        self.assertTrue(wait_until(lambda: value() == "nexo-a-firefox ñ €", 8), value())
        # Firefox → NexoTerminal (Firefox es ahora la aplicación activa)
        self.input.keys("Control_L", "a")
        self.input.keys("Control_L", "c")
        self.assertTrue(wait_until(lambda: read_selection() == "nexo-a-firefox ñ €", 5))
        self.input.keys("End")
        self.input.keys("space")                                    # cambia el texto
        self.input.keys("Control_L", "a")
        self.input.keys("Control_L", "c")
        self.assertTrue(wait_until(lambda: read_selection() == "nexo-a-firefox ñ € ", 5))
        self.paste_into_cat(view, "nexo-a-firefox ñ € ", "desde-firefox.txt")

    @unittest.skipUnless(shutil.which("xed") and shutil.which("dbus-run-session"),
                         "xed no instalado")
    def test_13_text_editor_both_ways(self):
        base = _TMP / "xed"
        for sub in ("config", "data", "cache", "run"):
            (base / sub).mkdir(parents=True, exist_ok=True)
        (base / "run").chmod(0o700)
        note = base / "nota.txt"
        note.write_text("texto del editor\tñ\nsegunda línea\n", encoding="utf-8")
        env = {"GSETTINGS_BACKEND": "memory", "NO_AT_BRIDGE": "1",
               "XDG_CONFIG_HOME": str(base / "config"), "XDG_DATA_HOME": str(base / "data"),
               "XDG_CACHE_HOME": str(base / "cache"), "XDG_RUNTIME_DIR": str(base / "run")}
        xid = self.run_isolated(["dbus-run-session", "--", "xed", str(note)], env, "xed")
        # Editor → NexoTerminal
        self.input.activate(xid)
        self.input.keys("Control_L", "a")
        self.input.keys("Control_L", "c")
        self.assertTrue(wait_until(
            lambda: read_selection() == "texto del editor\tñ\nsegunda línea", 5),
            read_selection())
        view = self.view()
        self.paste_into_cat(view, "texto del editor\tñ\nsegunda línea", "desde-editor.txt")
        # NexoTerminal → editor (y se guarda para comprobar el contenido)
        self.copy_text(view, "nexo-al-editor ñ")
        self.input.activate(xid)
        self.input.keys("Control_L", "a")
        self.input.keys("Control_L", "v")
        self.input.keys("Control_L", "s")
        self.assertTrue(wait_until(
            lambda: note.read_text(encoding="utf-8").rstrip("\n") == "nexo-al-editor ñ", 8),
            note.read_text(encoding="utf-8"))
        self.assertEqual(read_selection(), "nexo-al-editor ñ")      # sigue tras cambiar de app


@unittest.skipUnless(PHASE == "2", "fase 2")
class AfterRestartTest(Base):
    def test_content_survives_restart(self):
        # Ya no queda ningún NexoTerminal del primer arranque: lo sirve el gestor.
        self.assertEqual(read_selection(), FINAL)
        self.paste_into_cat(self.view(), FINAL, "tras-reiniciar.txt")


def exit_phase():
    """NexoTerminal normal: copia FINAL desde una pestaña, cierra esa pestaña y
    después la ventana; el programa termina como al cerrarlo el usuario."""
    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    inp = Input()

    def start():
        win = app.get_windows()[0]
        view = win.tabs.current()
        other = win.new_tab(str(WORK))

        def copy():
            nb = win.tabs.notebook
            nb.set_current_page(nb.page_num(view))
            view.run_command(f"clear; printf '%s\\n' '{FINAL}'")
            GLib.timeout_add(1500, select)
            return False

        def select():
            row = lines(view).index(FINAL)
            t = view.terminal
            cw, ch = t.get_char_width(), t.get_char_height()
            pad = t.get_style_context().get_padding(t.get_state_flags())
            y = pad.top + (row + 0.5) * ch
            inp.activate(win.get_window().get_xid())
            view.focus_terminal()
            end_col = columns(FINAL) - 1
            inp.drag(*screen_point(t, pad.left + 0.1 * cw, y),
                     *screen_point(t, pad.left + (end_col + 0.95) * cw, y))
            inp.keys("Control_L", "Shift_L", "c")
            print("copiado:", json.dumps(view.terminal.get_text_selected(Vte.Format.TEXT)),
                  flush=True)
            win.close_tab(view)                     # primero la pestaña de origen
            GLib.timeout_add(1500, lambda: win.do_delete_event(None) and False)
            return False

        GLib.timeout_add(1500, copy)
        return False

    GLib.timeout_add(2500, start)
    code = app.run([sys.argv[0], "--working-directory", str(WORK)])
    inp.close()
    return code


if __name__ == "__main__":
    if PHASE == "salida":
        sys.exit(exit_phase())
    unittest.main()
