# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 2.1 — pruebas de integración con VTE, PTY y Bash reales.

Se ejecutan en un proceso propio (las lanza test_etapa21_integration.py) por la
misma razón que las de la Etapa 2: una sola GApplication por proceso.

Configuración, estado, canal y historial temporales: no se leen ni modifican
los del usuario (salvo ~/.bashrc, que Bash lee como siempre y nunca se escribe).
Los diálogos se sustituyen por respuestas programadas.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import gc
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = Path(tempfile.mkdtemp(prefix="nexoterminal-21i-"))
os.environ["XDG_CONFIG_HOME"] = str(_TMP / "config")
os.environ["XDG_STATE_HOME"] = str(_TMP / "state")
os.environ["XDG_RUNTIME_DIR"] = str(_TMP / "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
HIST = _TMP / "bash_history"
HIST.write_text("git status\nls -la\ngit log --oneline\nexport API_TOKEN=abc123\n")
os.environ["HISTFILE"] = str(HIST)

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402

from nexoterminal import appearance, dialogs, shell_integration  # noqa: E402
from nexoterminal import statusbar as status  # noqa: E402
# Los mensajes de estado son originales en inglés; la barra muestra su traducción.
from nexoterminal.i18n import _  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
HOME = os.path.expanduser("~")


def pump(seconds=0.05):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.005)


def wait_until(predicate, timeout=8.0):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def screen(view):
    return view.terminal.get_text_format(Vte.Format.TEXT) or ""


def key(keyval, state=0):
    return SimpleNamespace(keyval=keyval, state=Gdk.ModifierType(state))


class Dialogs:
    NAMES = ("confirm", "ask", "confirm_command", "error", "info", "ask_text",
             "choose_save_file")

    def __init__(self):
        self.calls = []
        self.answers = {"ask_text": None, "choose_save_file": None}
        self.answer = True
        self._original = {name: getattr(dialogs, name) for name in self.NAMES}
        for name in self.NAMES:
            setattr(dialogs, name, self._make(name))

    def _make(self, name):
        def fake(_parent, *args, **_kw):
            self.calls.append((name,) + tuple(str(a) for a in args))
            if name in self.answers:
                return self.answers[name]
            return self.answer if name in ("confirm", "ask", "confirm_command") else None
        return fake

    def restore(self):
        for name, func in self._original.items():
            setattr(dialogs, name, func)


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa21IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls.dialogs = Dialogs()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.work = _TMP / "trabajo"
        cls.work.mkdir()
        cls.win = cls.app.open_window(str(cls.work))
        cls.win.present()
        assert wait_until(lambda: cls.view().prompt.active and cls.view().prompt.at_prompt, 10)

    @classmethod
    def tearDownClass(cls):
        cls.dialogs.restore()
        for window in list(cls.app.get_windows()):
            window.do_delete_event(None)
        pump(1.0)
        cls.app.release()

    def setUp(self):
        # Cada prueba empieza con la línea de órdenes vacía, aunque la anterior fallara.
        for view in self.win.tabs.views():
            if view.readiness() is State.EDITING:
                view.terminal.feed_child(b"\x15")
        pump(0.2)

    @classmethod
    def view(cls):
        return cls.win.tabs.current()

    def ready(self, view=None):
        view = view or self.view()
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, 8),
                        f"estado {view.readiness()}")

    def type(self, text, view=None):
        view = view or self.view()
        view.terminal.grab_focus()
        view.terminal.feed_child(text.encode())

    def clear_line(self, view=None):
        view = view or self.view()
        view.terminal.feed_child(b"\x15")          # Ctrl+U: borra la línea de readline
        self.ready(view)

    # ------------------------------------------------------------ integración
    def test_01_integration_events(self):
        view = self.view()
        self.assertIsNotNone(view.channel)
        self.assertTrue(view.prompt.active)
        self.assertTrue(view.prompt.text.strip())
        self.ready()
        self.type("echo NEXO_INTEGRACION_OK\n")
        self.assertTrue(wait_until(lambda: "echo NEXO_INTEGRACION_OK"
                                   in self.app.completion.history_entries()))
        self.ready()
        self.type("export MI_CLAVE_TOKEN=secreto9\n")
        self.ready()
        pump(0.3)
        self.assertFalse(any("secreto9" in e for e in self.app.completion.history_entries()),
                         "una orden sensible llegó a las sugerencias")
        self.assertEqual(self.win.statusbar.text in ("", _(status.READY)), True)

    def test_02_inline_suggestion_accept_does_not_execute(self):
        view = self.view()
        self.ready()
        marker = self.work / "NO_DEBE_EXISTIR"
        self.app.completion.add_history(f"touch {marker}")
        self.type("touch ")
        sg = view.suggestions
        self.assertTrue(wait_until(lambda: sg.inline_visible(), 4), "sin texto predictivo")
        self.assertTrue(sg._on_key(view.terminal, key(Gdk.KEY_Right)))
        self.assertTrue(wait_until(lambda: str(marker) in screen(view)))
        pump(0.8)
        self.assertFalse(marker.exists(), "la sugerencia se ejecutó")
        self.assertIs(view.readiness(), State.EDITING)
        self.clear_line()

    def test_03_menu_navigation_and_insert(self):
        view = self.view()
        self.ready()
        self.type("git ")
        sg = view.suggestions
        self.assertTrue(wait_until(lambda: sg.menu_visible(), 4))
        self.assertTrue(sg._on_key(view.terminal, key(Gdk.KEY_Down)))
        self.assertEqual(sg.selected, 0)
        self.assertTrue(sg._on_key(view.terminal, key(Gdk.KEY_Down)))
        self.assertEqual(sg.selected, 1)
        chosen = sg.suggestions.items[1].display
        self.assertTrue(sg._on_key(view.terminal, key(Gdk.KEY_Return)))
        self.assertTrue(wait_until(lambda: (view.suggestions.current_line() or "").rstrip()
                                   == chosen, 4), repr(view.suggestions.current_line()))
        pump(0.5)
        self.assertIs(view.readiness(), State.EDITING, "Intro en el menú no debe ejecutar")
        self.clear_line()

    def test_04_keys_pass_through(self):
        view = self.view()
        self.ready()
        self.type("git ")
        sg = view.suggestions
        self.assertTrue(wait_until(lambda: bool(sg.suggestions), 4))
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Tab)), "Tab es de Bash")
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Up)), "↑ es del historial")
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Left)))
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_c, Gdk.ModifierType.CONTROL_MASK)))
        self.clear_line()
        sg.clear()
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Right)))
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Down)))

    def test_05_no_suggestions_in_password_or_programs(self):
        view = self.view()
        sg = view.suggestions
        self.ready()
        self.type("read -rs -p 'Contraseña: ' X\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PASSWORD))
        self.type("git ")
        pump(0.5)
        self.assertFalse(sg.suggestions, "sugerencias durante una contraseña")
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Right)))
        self.type("\n")
        self.ready()
        # Programa interactivo en modo raw (como vim, htop o Claude Code).
        program = ("import sys,termios,tty;fd=sys.stdin.fileno();o=termios.tcgetattr(fd);"
                   "tty.setraw(fd);print('PROGRAMA_RAW\\r');sys.stdin.read(1);"
                   "termios.tcsetattr(fd,termios.TCSADRAIN,o)")
        self.type(f"python3 -c \"{program}\"\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM))
        self.assertTrue(wait_until(lambda: "PROGRAMA_RAW" in screen(view)))
        self.assertTrue(view.busy_known())
        pump(0.4)
        self.assertFalse(sg.suggestions)
        self.assertFalse(sg._insert("ls"), "no se inserta nada en un programa")
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Right)))
        self.assertFalse(sg._on_key(view.terminal, key(Gdk.KEY_Tab)))
        view.terminal.feed_child(b"q")
        self.ready()
        self.assertFalse(view.busy_known())

    def test_06_settings_toggle_inline_and_menu(self):
        view = self.view()
        prefs = self.app.prefs
        self.ready()
        prefs.set("completion.inline", False)
        self.type("git l")
        sg = view.suggestions
        self.assertTrue(wait_until(lambda: sg.menu_visible(), 4))
        self.assertFalse(sg.inline_visible())
        self.clear_line()
        prefs.set("completion.inline", True)
        prefs.set("completion.menu", False)
        self.type("git l")
        self.assertTrue(wait_until(lambda: sg.inline_visible(), 4))
        self.assertFalse(sg.menu_visible())
        self.clear_line()
        prefs.set("completion.menu", True)
        prefs.set("completion.enabled", False)
        self.type("git l")
        pump(0.5)
        self.assertFalse(sg.suggestions)
        self.clear_line()
        prefs.set("completion.enabled", True)

    # ------------------------------------------------------------------ prompt
    def test_07_custom_prompt_and_original(self):
        prefs = self.app.prefs
        prefs.set("prompt.profile", "nexoaustral")
        view = self.win.new_tab(str(self.work))
        self.assertTrue(wait_until(lambda: view.prompt.active and view.prompt.at_prompt, 10))
        self.ready(view)
        self.assertEqual(view.prompt.text, "❯ ")
        self.assertIn("trabajo", screen(view))
        self.type("echo PROMPT_OK\n", view)
        self.assertTrue(wait_until(lambda: "PROMPT_OK\n" in screen(view)))
        self.ready(view)
        self.win.close_tab(view)
        # Personalizado con texto válido; y el original vuelve a ser el de ~/.bashrc.
        prefs.set("prompt.profile", "custom")
        prefs.set("prompt.user_text", "nexo")
        prefs.set("prompt.host_text", "austral")
        prefs.set("prompt.symbol", ">")
        prefs.set("prompt.two_lines", False)
        view = self.win.new_tab(str(self.work))
        self.assertTrue(wait_until(lambda: view.prompt.active and view.prompt.at_prompt, 10))
        self.assertTrue(view.prompt.text.startswith("nexo@austral:"), view.prompt.text)
        self.assertTrue(view.prompt.text.endswith("> "))
        self.ready(view)
        self.win.close_tab(view)
        prefs.set("prompt.profile", "original")
        view = self.win.new_tab(str(self.work))
        self.assertTrue(wait_until(lambda: view.prompt.active and view.prompt.at_prompt, 10))
        self.assertEqual(view.prompt.text, self.view_first_prompt)
        self.win.close_tab(view)

    @property
    def view_first_prompt(self):
        return self.win.tabs.views()[0].prompt.text

    # ------------------------------------------------- perfil tipográfico CMD
    def test_08_cmd_font_profile(self):
        prefs = self.app.prefs
        view = self.view()
        before = view.terminal.get_font().get_family()
        prefs.set("appearance.font_profile", "cmd")
        pump(0.3)
        family = appearance.cmd_font()[0]
        self.assertEqual(view.terminal.get_font().get_family(), family)
        # El aspecto general no cambia: mismo tema y misma barra lateral.
        self.assertEqual(self.app.theme.name, "dark")
        self.assertTrue(self.win.sidebar.get_visible())
        prefs.set("appearance.font_profile", "standard")
        pump(0.3)
        self.assertEqual(view.terminal.get_font().get_family(), before)

    # -------------------------------------------------------- barra de estado
    def test_09_status_messages(self):
        win, view = self.win, self.view()
        bar = win.statusbar
        self.assertTrue(bar.get_visible())
        self.ready()
        win.clear_screen()
        self.assertEqual(bar.text, _(status.CLEARED))
        win.clear_scrollback()
        self.assertEqual(bar.text, _(status.SCROLLBACK_CLEARED))
        self.assertTrue(win.insert_into_current("echo INSERTADO"))
        self.assertEqual(bar.text, _(status.INSERTED))
        self.clear_line()
        self.assertTrue(win.run_in_current("echo ENVIADO"))
        self.assertEqual(bar.text, _(status.SENT))          # «enviado», nunca «terminó»
        self.ready()
        self.type("sleep 30\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM))
        self.dialogs.answer = False
        win.run_in_current("echo BLOQUEADO")
        self.assertIn(bar.text.split(":")[0], (_(status.SESSION_BUSY), _(status.BLOCKED),
                                                _(status.CANCELLED)))
        self.dialogs.answer = True
        view.terminal.feed_child(b"\x03")
        self.ready()
        self.assertIn(f"{win.tabs.count()} pestaña", bar.tabs.get_text())
        self.assertEqual(bar.shell.get_text(), "bash")
        self.app.prefs.set("statusbar.visible", False)
        self.assertFalse(bar.get_visible())
        win.clear_screen()                               # oculta: no se programa nada
        self.app.prefs.set("statusbar.visible", True)

    def test_10_status_never_shows_sensitive_text(self):
        bar = self.win.statusbar
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text("CONTENIDO_PORTAPAPELES", -1)
        self.win.paste()
        self.assertEqual(bar.text, _(status.PASTED))
        self.assertNotIn("CONTENIDO", bar.text)
        self.clear_line()

    # ------------------------------------------------------- pestañas y salida
    def test_11_duplicate_and_rename_tab(self):
        win = self.win
        sub = self.work / "sub dir ñ"
        sub.mkdir(exist_ok=True)
        self.ready()
        self.assertTrue(win.run_in_current(f"cd -- '{sub}'"))
        self.assertTrue(wait_until(lambda: self.view().current_directory() == str(sub)))
        count = win.tabs.count()
        win.duplicate_tab()
        dup = win.tabs.current()
        self.assertEqual(win.tabs.count(), count + 1)
        self.assertTrue(wait_until(lambda: dup.current_directory() == str(sub), 8))
        self.dialogs.answers["ask_text"] = "  Mi pestaña \x1b[31m "
        win.rename_tab(dup)
        self.assertEqual(dup.custom_title, "Mi pestaña [31m")
        self.assertEqual(win.tabs.title(dup), "Mi pestaña [31m")
        self.dialogs.answers["ask_text"] = ""
        win.rename_tab(dup)
        self.assertIsNone(dup.custom_title)
        self.dialogs.answers["ask_text"] = None
        win.close_tab(dup)
        self.ready()
        self.assertTrue(win.run_in_current(f"cd -- '{self.work}'"))
        self.ready()

    def test_12_save_output(self):
        win, view = self.win, self.view()
        self.ready()
        self.type("echo SALIDA_GUARDADA_ñ\n")
        self.assertTrue(wait_until(lambda: "SALIDA_GUARDADA_ñ\n" in screen(view)))
        target = self.work / "salida.txt"
        self.dialogs.answers["choose_save_file"] = None
        win.save_output()
        self.assertFalse(target.exists())                # cancelado: no se escribe nada
        self.assertEqual(win.statusbar.text, _(status.CANCELLED))
        self.dialogs.answers["choose_save_file"] = str(target)
        win.save_output()
        self.assertIn("SALIDA_GUARDADA_ñ", target.read_text(encoding="utf-8"))
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertTrue(win.statusbar.text.startswith(_(status.OUTPUT_SAVED)))
        self.dialogs.answers["choose_save_file"] = None

    def test_13_open_folder_refuses_missing_directory(self):
        view = self.view()
        original = view.current_directory
        view.current_directory = lambda: str(self.work / "no-existe")
        try:
            self.win.open_folder()
        finally:
            view.current_directory = original
        self.assertEqual(self.win.statusbar.text, _(status.PATH_UNAVAILABLE))

    # ------------------------------------------------ directorios especiales
    def test_14_special_directories(self):
        names = ["con espacios", "comillas \"dobles\" y 'simples'", "dólar $HOME `id`",
                 "ñandú 漢字", "punto;coma&y|tubería"]
        real = self.work / "real"
        real.mkdir(exist_ok=True)
        link = self.work / "enlace"
        if not link.exists():
            link.symlink_to(real)
        targets = []
        for name in names:
            path = self.work / name
            path.mkdir(exist_ok=True)
            targets.append(path)
        targets.append(link)
        for path in targets:
            window = self.app.open_window(str(path))
            view = window.tabs.current()
            self.assertTrue(wait_until(lambda: view.prompt.active and view.prompt.at_prompt, 10),
                            str(path))
            pid = view.session.pid
            self.assertEqual(os.path.realpath(os.readlink(f"/proc/{pid}/cwd")),
                             os.path.realpath(path))
            window.do_delete_event(None)
            pump(0.2)
        self.assertFalse(any(p.name in ("id", "PWNED") for p in self.work.iterdir()))

    # --------------------------------------------------------- liberación
    def test_15_release_windows_channels_timers(self):
        runtime = shell_integration.runtime_dir()
        refs = []
        for _i in range(4):
            window = self.app.open_window(str(self.work))
            view = window.tabs.current()
            self.assertTrue(wait_until(lambda: view.prompt.active, 10))
            window.notify(status.READY)
            self.assertTrue(window.statusbar.timer_active)
            refs.append((weakref.ref(window), weakref.ref(view), weakref.ref(view.channel)))
            path, prompt_path = view.channel.path, view.channel.prompt_path
            self.assertTrue(os.path.exists(path))
            self.assertTrue(os.path.exists(prompt_path))
            del view
            window.do_delete_event(None)
            del window
            pump(1.2)
            self.assertFalse(os.path.exists(path), "el canal no se eliminó")
            self.assertFalse(os.path.exists(prompt_path), "la FIFO del prompt no se eliminó")
        gc.collect()
        pump(0.3)
        gc.collect()
        for refset in refs:
            self.assertTrue(all(r() is None for r in refset), "ventana/pestaña/canal retenidos")
        left = [p.name for p in runtime.iterdir()] if runtime.is_dir() else []
        open_channels = sum(1 for v in self.win.tabs.views() if v.channel is not None)
        # Dos FIFO por sesión desde la 0.3.0-beta.5: avisos (Bash → NexoTerminal)
        # y prompt (NexoTerminal → Bash).
        self.assertEqual(len(left), 2 * open_channels)

    # ------------------------------------------------------------ Claude Code
    def test_16_claude_code_compatibility(self):
        """Solo comprobaciones seguras: no se inicia ninguna sesión de Claude Code."""
        claude = shutil.which("claude")
        if claude is None:
            self.skipTest("Claude Code no está instalado")
        proc = subprocess.run([claude, "--version"], capture_output=True, text=True,
                              timeout=30, env=dict(os.environ, HOME=HOME))
        self.assertEqual(proc.returncode, 0)
        view = self.view()
        self.ready()
        self.type("claude --version\n")
        self.assertTrue(wait_until(lambda: proc.stdout.strip().split()[0] in screen(view), 30))
        self.ready()


if __name__ == "__main__":
    unittest.main()
