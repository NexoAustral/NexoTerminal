# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 2 — pruebas de integración con VTE, PTY y Bash reales.

Se ejecutan en un proceso propio (lo lanza test_etapa2_integration.py):
GLib no permite registrar dos GApplication en el mismo proceso y la
batería de integración de la Etapa 1 ya registra la suya.

Requieren una sesión gráfica. Usan una configuración y un historial
temporales: no leen ni modifican los del usuario. Los diálogos se sustituyen
por respuestas programadas y se registra cada pregunta.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import gc
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import weakref
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte  # noqa: E402

from nexoterminal import dialogs, exchange, procinfo  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.config import Config  # noqa: E402
from nexoterminal.launchers import Launcher, LauncherStore  # noqa: E402
from nexoterminal.preferences import Preferences  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
HOME = os.path.expanduser("~")
SAMPLE_HISTORY = ["ls -la", "git status", "export API_TOKEN=secreto123", "echo DESDE_HISTORIAL"]


def pump(seconds: float = 0.05) -> None:
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.005)


def wait_until(predicate, timeout: float = 8.0) -> bool:
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def screen(view) -> str:
    return view.terminal.get_text_format(Vte.Format.TEXT) or ""


def children_of(pid: int) -> list:
    out = subprocess.run(["ps", "-o", "pid=,stat=,comm=", "--ppid", str(pid)],
                         capture_output=True, text=True).stdout
    rows = [line.split(None, 2) for line in out.splitlines() if line.strip()]
    return [r for r in rows if r[2] != "ps"]


def rss_kb() -> int:
    with open("/proc/self/status") as fh:
        return int(next(line for line in fh if line.startswith("VmRSS")).split()[1])


class Dialogs:
    """Sustituye los diálogos modales por respuestas programadas."""

    NAMES = ("confirm", "ask", "confirm_command", "error", "info")

    def __init__(self):
        self.calls = []
        self.answer = True
        self._original = {name: getattr(dialogs, name) for name in self.NAMES}
        for name in self.NAMES:
            setattr(dialogs, name, self._make(name))

    def _make(self, name):
        def fake(_parent, *args):
            self.calls.append((name,) + tuple(str(a) for a in args))
            return self.answer if name in ("confirm", "ask", "confirm_command") else None
        return fake

    def kinds(self):
        return [c[0] for c in self.calls]

    def restore(self):
        for name, func in self._original.items():
            setattr(dialogs, name, func)


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa2IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="nexoterminal-e2-")
        cls._env = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME",
                                                    "HISTFILE")}
        os.environ["XDG_CONFIG_HOME"] = os.path.join(cls.tmp, "config")
        os.environ["XDG_STATE_HOME"] = os.path.join(cls.tmp, "state")
        cls.histfile = os.path.join(cls.tmp, "bash_history")
        with open(cls.histfile, "w", encoding="utf-8") as fh:
            fh.write("\n".join(SAMPLE_HISTORY) + "\n")
        os.environ["HISTFILE"] = cls.histfile     # los shells de prueba tampoco tocan el real
        cls.config_dir = os.path.join(cls.tmp, "config", "nexoterminal")
        sanitize_environment()
        cls.dialogs = Dialogs()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.win = cls.app.open_window(HOME)
        assert wait_until(lambda: cls.win.tabs.current().session.pid > 0)
        assert wait_until(lambda: cls.win.tabs.current().readiness() is State.READY)

    @classmethod
    def tearDownClass(cls):
        for window in list(cls.app.get_windows()):
            if hasattr(window, "tabs") and (window.get_realized() or window.get_visible()):
                window.do_delete_event(None)
        wait_until(lambda: not children_of(os.getpid()), 6)
        cls.app.release()
        cls.dialogs.restore()
        for key, value in cls._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.dialogs.calls.clear()
        self.dialogs.answer = True
        # Cada prueba parte de una sola pestaña lista.
        for view in self.win.tabs.views()[1:]:
            self.win.close_tab(view)
        wait_until(lambda: self.win.tabs.count() == 1 and not self.win._pending_close)
        self.view = self.win.tabs.current()
        self.interrupt(self.view)
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.READY),
                        f"la pestaña no quedó lista: {self.view.readiness()}")
        self.dialogs.calls.clear()

    # -- utilidades ----------------------------------------------------------
    def interrupt(self, view):
        """Ctrl+C y espera al prompt nuevo: el TTY descarta la entrada pendiente
        al recibir SIGINT, así que no se escribe nada hasta que aparezca."""
        row = view.terminal.get_cursor_position()[1]
        view.terminal.feed_child(b"\x03")
        wait_until(lambda: view.terminal.get_cursor_position()[1] > row
                   and view.readiness() is State.READY, 5)

    def type(self, view, text):
        view.terminal.feed_child(text.encode())

    def run_cmd(self, view, command, expect, timeout=8.0):
        self.type(view, command + "\n")
        self.assertTrue(wait_until(lambda: expect in screen(view), timeout),
                        f"no apareció {expect!r}:\n{screen(view)[-600:]}")

    def add_launcher(self, **kw):
        return self.app.launchers.add(Launcher(**kw))

    def clear_line(self, view):
        self.type(view, "\x15")
        wait_until(lambda: view.readiness() is State.READY, 3)

    # -- pruebas -----------------------------------------------------------------
    def test_01_no_writes_and_no_execution_at_startup(self):
        # La configuración no existe hasta que el usuario cambia algo.
        self.assertFalse(os.path.exists(os.path.join(self.config_dir, "preferences.json")))
        self.assertFalse(os.path.exists(os.path.join(self.config_dir, "launchers.json")))
        # Un acceso que ejecuta, guardado en disco, no se ejecuta al abrir otra ventana.
        item = self.add_launcher(name="Marca", command="echo AUTO_EJECUTADO_NO", mode="run")
        second = self.app.open_window(HOME)
        view = second.tabs.current()
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY))
        pump(0.5)
        self.assertNotIn("AUTO_EJECUTADO_NO", screen(view))
        self.assertNotIn("AUTO_EJECUTADO_NO", screen(self.view))
        second.do_delete_event(None)
        self.assertTrue(wait_until(lambda: second not in self.app.get_windows()))
        self.app.launchers.remove(item.id)

    def test_02_create_edit_delete_launcher_and_insert_without_executing(self):
        item = self.add_launcher(name="Insertar", command="echo NO_SE_EJECUTA_$((40+2))")
        stored = json.loads(Path(os.path.join(self.config_dir, "launchers.json")).read_text())
        self.assertIn(item.id, [x["id"] for x in stored["launchers"]])
        self.win.activate_launcher(item.id)
        self.assertTrue(wait_until(lambda: "echo NO_SE_EJECUTA_$((40+2))" in screen(self.view)))
        pump(0.4)
        self.assertNotIn("NO_SE_EJECUTA_42", screen(self.view))       # no se ejecutó
        self.assertIs(self.view.readiness(), State.EDITING)
        self.assertEqual(self.dialogs.calls, [])
        self.clear_line(self.view)
        edited = self.app.launchers.get(item.id)
        edited.command = "echo EDITADO"
        self.app.launchers.update(edited)
        self.assertEqual(self.app.launchers.get(item.id).command, "echo EDITADO")
        self.app.launchers.remove(item.id)
        self.assertIsNone(self.app.launchers.get(item.id))
        stored = json.loads(Path(os.path.join(self.config_dir, "launchers.json")).read_text())
        self.assertNotIn(item.id, [x["id"] for x in stored["launchers"]])

    def test_03_special_characters_reach_the_shell_intact(self):
        command = ("printf '[%s]\\n' \"a b\" 'c\"d' '$HOME' \"ñandú €\" $'t\\tb' "
                   "\"$(echo sub)\" && echo FIN_ESPECIALES")
        item = self.add_launcher(name="Especiales", command=command, mode="new-tab-run")
        before = self.win.tabs.count()
        self.win.activate_launcher(item.id)
        self.assertEqual(self.win.tabs.count(), before + 1)
        view = self.win.tabs.current()
        self.assertTrue(wait_until(lambda: "FIN_ESPECIALES\n" in screen(view), 10),
                        screen(view)[-600:])
        out = screen(view)
        for expected in ("[a b]", '[c"d]', "[$HOME]", "[ñandú €]", "[t\tb]", "[sub]"):
            self.assertIn(expected, out)
        self.app.launchers.remove(item.id)

    def test_04_run_in_current_only_when_ready(self):
        item = self.add_launcher(name="Aquí", command="echo EJECUTADO_$((6*7))", mode="run",
                                 confirm=True)
        self.dialogs.answer = False                         # el usuario cancela
        self.win.activate_launcher(item.id)
        self.assertEqual(self.dialogs.kinds(), ["confirm_command"])
        pump(0.3)
        self.assertNotIn("EJECUTADO_42", screen(self.view))
        self.dialogs.answer = True
        self.win.activate_launcher(item.id)
        self.assertTrue(wait_until(lambda: "EJECUTADO_42" in screen(self.view)))
        self.app.launchers.remove(item.id)

    def test_05_typed_text_and_secondary_prompt_block_execution(self):
        item = self.add_launcher(name="Bloqueado", command="echo NUNCA_$((1+1))", mode="run")
        self.dialogs.answer = False                         # no aceptar la pestaña nueva
        self.type(self.view, "echo parcial")
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.EDITING))
        tabs = self.win.tabs.count()
        self.win.activate_launcher(item.id)
        self.assertEqual(self.dialogs.kinds(), ["ask"])     # se ofreció la alternativa
        pump(0.3)
        self.assertNotIn("NUNCA", screen(self.view))
        self.assertEqual(self.win.tabs.count(), tabs)
        self.type(self.view, "\x15")
        self.type(self.view, 'echo "comilla sin cerrar\n')     # prompt secundario ">"
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.EDITING))
        self.win.activate_launcher(item.id)
        pump(0.3)
        self.assertNotIn("NUNCA", screen(self.view))
        self.interrupt(self.view)
        self.assertIs(self.view.readiness(), State.READY)
        self.app.launchers.remove(item.id)

    def test_06_password_prompt_never_receives_text(self):
        self.type(self.view, 'read -s -p "Clave: " SECRETO\n')
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.PASSWORD),
                        f"{self.view.readiness()} {screen(self.view).rstrip()[-900:]}")
        self.dialogs.answer = False                         # rechazar la pestaña nueva
        self.assertFalse(self.win.insert_into_current("comando_inyectado"))
        self.assertFalse(self.win.run_in_current("comando_inyectado"))
        self.assertEqual(self.dialogs.kinds(), ["ask"])     # insertar ni se ofrece
        self.type(self.view, "x\n")
        self.run_cmd(self.view, 'echo "[$SECRETO]"', "[x]")
        self.assertNotIn("comando_inyectado", screen(self.view))

    def test_07_shell_function_reading_input_is_protected(self):
        self.type(self.view, 'f(){ read v; echo "[leido:$v]"; }; f\n')
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.SHELL_BUSY),
                        f"{self.view.readiness()} {self.view.cursor_line()} {screen(self.view)[-300:]!r}")
        self.dialogs.answer = False
        self.assertFalse(self.win.insert_into_current("echo INYECTADO"))
        self.assertEqual(self.dialogs.kinds(), ["confirm"])
        self.assertFalse(self.win.run_in_current("echo INYECTADO"))
        self.type(self.view, "y\n")
        self.assertTrue(wait_until(lambda: "[leido:y]" in screen(self.view)))
        self.assertNotIn("INYECTADO", screen(self.view))

    def test_08_interactive_program_is_protected(self):
        self.type(self.view, "vi -u NONE -N\n")
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.PROGRAM))
        self.dialogs.answer = False
        tabs = self.win.tabs.count()
        self.assertFalse(self.win.run_in_current("echo DENTRO_DE_VI"))
        self.assertFalse(self.win.insert_into_current("iTEXTO"))
        self.assertEqual(self.dialogs.kinds(), ["ask", "confirm"])
        self.assertEqual(self.win.tabs.count(), tabs)
        self.type(self.view, "\x1b:q!\r")
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.READY))
        self.assertNotIn("DENTRO_DE_VI", screen(self.view))

    def test_09_busy_session_falls_back_to_new_tab(self):
        self.type(self.view, "sleep 30\n")
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.PROGRAM))
        sleeper = self.view.session.foreground_pgrp()
        self.dialogs.answer = True                          # aceptar la pestaña nueva
        self.win.run_in_current("echo EN_PESTAÑA_NUEVA")
        self.assertEqual(self.win.tabs.count(), 2)
        new = self.win.tabs.current()
        self.assertTrue(wait_until(lambda: "EN_PESTAÑA_NUEVA\n" in screen(new), 10))
        self.assertTrue(procinfo.is_alive(sleeper))          # el proceso no se tocó
        self.assertNotIn("EN_PESTAÑA_NUEVA\n", screen(self.view))
        self.interrupt(self.view)

    def test_10_directories_logical_missing_and_navigation(self):
        if os.path.islink("/proyectos"):
            view = self.win.new_tab("/proyectos")
            self.assertTrue(wait_until(lambda: view.readiness() is State.READY))
            self.assertEqual(view.current_directory(), "/proyectos")
            self.win.close_tab(view)
        missing = os.path.join(self.tmp, "no-existe")
        item = self.add_launcher(name="Falta", command="ls", mode="new-tab-dir",
                                 directory=missing)
        tabs = self.win.tabs.count()
        self.win.activate_launcher(item.id)
        self.assertEqual(self.dialogs.kinds(), ["error"])
        self.assertEqual(self.win.tabs.count(), tabs)
        self.assertFalse(os.path.exists(missing))           # no se creó
        view = self.win.new_tab(missing)                     # abrir un favorito ausente
        self.assertEqual(self.win.toast._label.get_text().split(":")[0], missing)
        self.assertTrue(wait_until(lambda: view.current_directory() == HOME))
        self.win.close_tab(view)
        # Navegar desde la sesión actual (ejecuta cd solo con el shell listo)
        self.assertTrue(wait_until(lambda: self.view.readiness() is State.READY))
        self.assertTrue(self.win.navigate_to("/tmp"))
        self.assertTrue(wait_until(lambda: self.view.current_directory() == "/tmp"))
        self.app.launchers.remove(item.id)

    def test_11_new_tab_directory_mode_inserts_only(self):
        item = self.add_launcher(name="Dir", command="echo SOLO_INSERTADO_$((2+3))",
                                 mode="new-tab-dir", directory="/tmp")
        self.win.activate_launcher(item.id)
        view = self.win.tabs.current()
        self.assertIsNot(view, self.view)
        self.assertTrue(wait_until(lambda: "SOLO_INSERTADO_$((2+3))" in screen(view)))
        pump(0.4)
        self.assertNotIn("SOLO_INSERTADO_5", screen(view))
        self.assertEqual(view.current_directory(), "/tmp")
        self.app.launchers.remove(item.id)

    def test_12_tools_reorder_hide_and_pinned_launchers(self):
        prefs = self.app.prefs
        prefs.set("sidebar.tools", [{"id": "find", "visible": True},
                                    {"id": "new-tab", "visible": True},
                                    {"id": "copy", "visible": False}])
        box = self.win.sidebar.get_child()
        buttons = self.win.sidebar.buttons
        order = [w for w in box.get_children() if w in buttons.values()]
        self.assertIs(order[0], buttons["win.find"])
        self.assertIs(order[1], buttons["win.new-tab"])
        self.assertNotIn("win.copy", buttons)
        pinned = [self.add_launcher(name=f"Fijado {i}", command="ls", pinned=True)
                  for i in range(25)]
        self.assertIn(f"launcher:{pinned[0].id}", self.win.sidebar.buttons)
        pump(0.3)
        # 25 accesos fijados no agrandan la barra: se desplazan dentro de ella.
        self.assertLessEqual(self.win.sidebar.get_allocated_height(),
                             self.win.get_allocated_height())
        for item in pinned:
            self.app.launchers.remove(item.id)
        prefs.reset(["sidebar.tools"])
        self.assertIn("win.copy", self.win.sidebar.buttons)

    def test_13_visual_changes_apply_immediately(self):
        prefs, t = self.app.prefs, self.view.terminal
        prefs.set("appearance.font_size", 17)
        self.assertEqual(t.get_font().get_size(), 17 * Pango.SCALE)
        prefs.set("appearance.cursor_shape", "ibeam")
        self.assertEqual(t.get_cursor_shape(), Vte.CursorShape.IBEAM)
        prefs.set("appearance.cursor_blink", "off")
        self.assertEqual(t.get_cursor_blink_mode(), Vte.CursorBlinkMode.OFF)
        prefs.set("terminal.scrollback_lines", 2500)
        self.assertEqual(t.get_scrollback_lines(), 2500)
        # 0.3.0-beta.5: esquema de colores, independiente del tema de la interfaz.
        prefs.set("appearance.color_scheme", "cmd")
        self.assertEqual(self.app.style.background.to_string(), "rgb(0,0,0)")
        self.assertEqual(self.app.style.palette[1].to_string(), "rgb(170,0,0)")
        prefs.set("appearance.theme", "light")
        self.assertEqual(self.app.theme.name, "light")
        self.assertEqual(self.app.style.background.to_string(), "rgb(0,0,0)")  # no cambia
        prefs.set("appearance.color_scheme", "nexo-light")
        self.assertEqual(self.app.style.background.to_string(), "rgb(246,246,247)")
        prefs.set("sidebar.position", "right")
        self.assertIs(self.win._main.get_children()[-1], self.win.sidebar)
        self.assertTrue(self.win.sidebar.get_child().get_style_context().has_class("right"))
        prefs.set("sidebar.icon_size", 24)
        self.assertTrue(self.win.sidebar.get_child().get_style_context().has_class("icons-24"))
        prefs.set("tabs.always_show", True)
        self.assertTrue(self.win.tabs.tabs_visible())
        if self.win.get_screen().is_composited():
            prefs.set("appearance.opacity", 80)
            self.assertTrue(self.win.get_style_context().has_class("nexo-translucent"))
        prefs.set("sidebar.visible", False)
        self.assertFalse(self.win.sidebar.get_reveal_child())

        # Restaurar valores predeterminados (la confirmación la pide el diálogo).
        self.app.restore_defaults(prefs=True)
        self.assertEqual(prefs.overrides(), {})
        self.assertEqual(self.app.theme.name, "dark")
        self.assertEqual(t.get_cursor_shape(), Vte.CursorShape.BLOCK)
        self.assertEqual(t.get_scrollback_lines(), 10000)
        self.assertIs(self.win._main.get_children()[0], self.win.sidebar)
        self.assertFalse(self.win.tabs.tabs_visible())
        self.assertFalse(self.win.get_style_context().has_class("nexo-translucent"))
        self.assertTrue(self.win.sidebar.get_reveal_child())
        prefs.flush()
        stored = json.loads(Path(os.path.join(self.config_dir, "preferences.json")).read_text())
        self.assertEqual(stored["preferences"], {})

    def test_14_shortcut_override_and_conflicts(self):
        prefs = self.app.prefs
        prefs.set("shortcuts", {"win.history": ["<Ctrl><Shift>y"]})
        self.assertEqual(self.app.get_accels_for_action("win.history"), ["<Primary><Shift>y"])
        prefs.set("shortcuts", {"win.new-tab": []})
        self.assertEqual(self.app.get_accels_for_action("win.new-tab"), [])
        # La ventana de preferencias rechaza un conflicto y no lo guarda.
        window = self.app.show_preferences(self.win, "shortcuts")
        path = next(i for i, row in enumerate(window.shortcut_store) if row[0] == "win.find")
        key, mods = Gtk.accelerator_parse("<Ctrl><Shift>c")
        window._on_accel_edited(None, str(path), key, mods, 0)
        self.assertIn("Copiar", window.shortcut_message.get_text())
        self.assertNotIn("win.find", prefs.get("shortcuts"))
        key, mods = Gtk.accelerator_parse("<Ctrl><Shift>j")
        window._on_accel_edited(None, str(path), key, mods, 0)
        self.assertEqual(self.app.get_accels_for_action("win.find"), ["<Primary><Shift>j"])
        window.destroy()
        prefs.set("shortcuts", {})
        self.assertEqual(self.app.get_accels_for_action("win.new-tab"),
                         ["<Primary>t", "<Primary><Shift>t"])       # Ctrl+T: Etapa 3.1

    def test_15_persistence_after_reopen(self):
        prefs = self.app.prefs
        prefs.set("appearance.font_size", 12.5)
        prefs.set("tabs.new_tab_position", "end")
        item = self.add_launcher(name="Persistente", command="uptime", icon="activity",
                                 directory="/tmp", mode="run", confirm=True, pinned=True)
        self.app.favorites.add_directory("/tmp", "Temporal")
        prefs.flush()
        # Reabrir: instancias nuevas leyendo los mismos archivos.
        defaults = Config.load_defaults().tree()
        reopened = Preferences(defaults, prefs.file)
        reopened.load()
        self.assertEqual(reopened.get("appearance.font_size"), 12.5)
        self.assertEqual(reopened.get("tabs.new_tab_position"), "end")
        store = LauncherStore(self.app.launchers.file)
        store.load()
        self.assertEqual(store.get(item.id), self.app.launchers.get(item.id))
        # Una ventana nueva respeta lo guardado y, al cerrarse, guarda su geometría.
        second = self.app.open_window(HOME)
        self.assertIn(f"launcher:{item.id}", second.sidebar.buttons)
        self.assertTrue(wait_until(lambda: second.tabs.current().readiness() is State.READY))
        second.resize(700, 450)
        pump(0.5)
        second.do_delete_event(None)
        self.assertTrue(wait_until(lambda: second not in self.app.get_windows()))
        state = json.loads(Path(os.path.join(self.tmp, "state", "nexoterminal", "window.json")).read_text())
        self.assertEqual((state["width"], state["height"]), (700, 450))
        self.app.launchers.remove(item.id)
        self.app.favorites.remove_directory(len(self.app.favorites.directories()) - 1)
        prefs.reset()

    def test_16_corrupt_files_are_recovered_safely(self):
        other = tempfile.mkdtemp(prefix="nexoterminal-dañado-")
        saved = os.environ["XDG_CONFIG_HOME"]
        os.environ["XDG_CONFIG_HOME"] = other
        try:
            folder = os.path.join(other, "nexoterminal")
            os.makedirs(folder)
            for name in ("preferences.json", "launchers.json", "favorites.json"):
                with open(os.path.join(folder, name), "w") as fh:
                    fh.write("{ dañado")
            probe = NexoTerminalApplication(unique=False)
            probe.config = Config.load_defaults()
            probe._load_user_data()
            self.assertEqual(probe.prefs.get("appearance.theme"), "dark")
            self.assertEqual(len(probe.launchers.items()), 7)
            self.assertEqual([d.path for d in probe.favorites.directories()], ["/proyectos", "~"])
            self.assertEqual(len(probe.notices), 3)
            self.assertTrue(all("dañado" in n for n in probe.notices))
            leftovers = sorted(os.listdir(folder))
            self.assertEqual(len(leftovers), 3)
            self.assertTrue(all(".corrupto-" in n for n in leftovers))
        finally:
            os.environ["XDG_CONFIG_HOME"] = saved
            shutil.rmtree(other, ignore_errors=True)

    def test_17_import_export_never_executes(self):
        export = os.path.join(self.tmp, "exportado.json")
        self.app.prefs.set("appearance.theme", "light")
        exchange.export_to_file(export, self.app.prefs, self.app.launchers, self.app.favorites)
        data = json.loads(Path(export).read_text())
        data["launchers"].append({"name": "Importado", "mode": "run",
                                  "command": "echo IMPORTADO_EJECUTADO"})
        data["launchers"].append({"name": "Pestaña", "mode": "new-tab-run",
                                  "command": "echo IMPORTADO_EJECUTADO"})
        with open(export, "w") as fh:
            json.dump(data, fh)
        self.app.prefs.reset()
        tabs = self.win.tabs.count()
        bundle = exchange.read_file(export)
        exchange.apply(bundle, self.app.prefs, self.app.launchers, self.app.favorites)
        pump(0.5)
        self.assertEqual(self.app.prefs.get("appearance.theme"), "light")
        imported = [i for i in self.app.launchers.items() if i.command == "echo IMPORTADO_EJECUTADO"]
        self.assertEqual(len(imported), 2)
        self.assertTrue(all(i.confirm for i in imported))
        self.assertEqual(bundle.forced_confirmation, 2)
        self.assertEqual(self.win.tabs.count(), tabs)
        self.assertNotIn("IMPORTADO_EJECUTADO", screen(self.view))
        self.app.launchers.restore_examples()
        self.app.prefs.reset()

    def test_18_history_window(self):
        # Los shells de las pruebas anteriores añadieron sus órdenes al cerrarse
        # (comportamiento normal de Bash): se parte de nuevo del ejemplo.
        with open(self.histfile, "w", encoding="utf-8") as fh:
            fh.write("\n".join(SAMPLE_HISTORY) + "\n")
        before = (os.stat(self.histfile).st_mtime_ns, Path(self.histfile).read_bytes())
        self.win.show_history()
        window = self.win._history_window
        commands = [row[0] for row in window.store]
        self.assertEqual(commands[:3], ["echo DESDE_HISTORIAL", "git status", "ls -la"])
        self.assertNotIn("export API_TOKEN=secreto123", commands)   # oculto por defecto
        self.assertEqual(window.hidden, 1)
        window.search.set_text("git")
        pump(0.3)
        self.assertEqual([row[0] for row in window._filter], ["git status"])
        window.view.get_selection().select_path(Gtk.TreePath.new_first())
        window._toggle_favorite()
        self.assertEqual(self.app.favorites.commands(), ["git status"])
        window._copy_selected()
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.assertTrue(wait_until(lambda: clip.wait_for_text() == "git status"))
        window.search.set_text("DESDE")
        pump(0.3)
        window.view.get_selection().select_path(Gtk.TreePath.new_first())
        window._insert_selected()                             # inserta y cierra
        self.assertTrue(wait_until(lambda: self.win._history_window is None))
        self.assertTrue(wait_until(lambda: "echo DESDE_HISTORIAL" in screen(self.view)))
        pump(0.4)
        self.assertNotIn("DESDE_HISTORIAL\n", screen(self.view).split("echo DESDE_HISTORIAL")[-1])
        self.clear_line(self.view)
        self.assertEqual((os.stat(self.histfile).st_mtime_ns, Path(self.histfile).read_bytes()),
                         before)                              # historial de Bash intacto
        self.app.favorites.toggle_command("git status")

    def test_19_clipboard_options(self):
        prefs = self.app.prefs
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        prefs.set("clipboard.copy_on_select", True)
        self.run_cmd(self.view, "echo SELECCION_AUTOMATICA", "SELECCION_AUTOMATICA")
        self.view.terminal.select_all()
        self.assertTrue(wait_until(lambda: "SELECCION_AUTOMATICA" in (clip.wait_for_text() or "")))
        self.view.terminal.unselect_all()
        prefs.set("clipboard.copy_on_select", False)
        # 0.3.0-beta.5: pegado directo, sin confirmación, sea cual sea el número
        # de líneas; el pegado entre corchetes de Bash impide que se ejecute.
        clip.set_text("echo LINEA_UNO\necho LINEA_DOS\n", -1)
        pump(0.2)
        self.win.paste()
        self.assertTrue(wait_until(lambda: "LINEA_DOS" in screen(self.view)))
        pump(0.5)
        self.assertNotIn("ask", self.dialogs.kinds())       # ninguna ventana
        self.assertEqual(screen(self.view).count("LINEA_UNO"), 1)   # escrito, no ejecutado
        self.assertEqual(screen(self.view).count("LINEA_DOS"), 1)
        self.view.terminal.feed_child(b"\x03")              # descarta la línea
        pump(0.5)
        clip.set_text("", -1)

    def test_20_windows_and_menus_are_released(self):
        """Abrir y cerrar repetidamente no deja ventanas ni memoria retenida."""
        from nexoterminal.launcher_editor import LauncherEditor
        from nexoterminal.prefs_window import PreferencesWindow
        refs = []

        def cycle():
            prefs = self.app.show_preferences(self.win)
            for page in ("appearance", "terminal", "shortcuts", "interface", "launchers",
                         "favorites"):
                prefs.stack.set_visible_child_name(page)
                pump(0.01)
            refs.append(weakref.ref(prefs))
            prefs.destroy()
            self.win.show_history()
            pump(0.02)
            refs.append(weakref.ref(self.win._history_window))
            self.win._history_window.destroy()
            for name in ("launchers", "projects", "settings"):
                button = self.win.sidebar.buttons[name]
                button.set_active(True)
                pump(0.05)
                refs.append(weakref.ref(button.popover))
                button.set_active(False)
                pump(0.05)
            editor = LauncherEditor(self.win, self.app.launchers.items()[0])
            editor.show()
            pump(0.02)
            refs.append(weakref.ref(editor))
            editor.destroy()
            pump(0.05)

        for _ in range(3):
            cycle()
        gc.collect()
        pump(0.3)
        toplevels = len(Gtk.Window.list_toplevels())
        before = rss_kb()
        for _ in range(20):
            cycle()
        gc.collect()
        pump(0.5)
        growth = rss_kb() - before
        print(f"\n    20 ciclos (preferencias, historial, 3 menús, formulario): "
              f"RSS Δ {growth} kB, ventanas {toplevels} → {len(Gtk.Window.list_toplevels())}")
        self.assertEqual(len(Gtk.Window.list_toplevels()), toplevels)
        self.assertIsNone(self.app._prefs_window)
        self.assertIsNone(self.win._history_window)
        alive = [r() for r in refs if r() is not None]
        self.assertEqual(alive, [], "objetos de ventanas cerradas siguen vivos")
        self.assertLess(growth, 6000, "crecimiento de memoria excesivo")
        self.assertFalse(any(isinstance(w, PreferencesWindow) for w in Gtk.Window.list_toplevels()))

    def test_99_close_releases_shells(self):
        self.win.new_tab(HOME)
        shells = [v.session.pid for v in self.win.tabs.views()]
        self.win.do_delete_event(None)
        self.assertTrue(wait_until(lambda: not any(procinfo.is_alive(p) for p in shells)))
        self.assertTrue(wait_until(lambda: not children_of(os.getpid())),
                        f"procesos hijos restantes: {children_of(os.getpid())}")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "state", "nexoterminal",
                                                    "window.json")))


if __name__ == "__main__":
    unittest.main()
