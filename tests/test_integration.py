# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Pruebas de integración con VTE, PTY y Bash reales.

Requieren una sesión gráfica (DISPLAY). Abren una ventana de NexoTerminal
durante unos segundos. Ejecutar:  python3 -m unittest tests/test_integration.py -v
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402

from nexoterminal import procinfo, window as window_module  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.terminal_view import ClearResult  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
HOME = os.path.expanduser("~")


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
    t = view.terminal
    if hasattr(t, "get_text_format"):
        return t.get_text_format(Vte.Format.TEXT) or ""
    return t.get_text(None)[0] or ""


def scrollback_rows(view) -> float:
    adj = view.terminal.get_vadjustment()
    return adj.get_upper() - adj.get_page_size()


def children_of(pid: int) -> list:
    out = subprocess.run(["ps", "-o", "pid=,stat=,comm=", "--ppid", str(pid)],
                         capture_output=True, text=True).stdout
    rows = [line.split(None, 2) for line in out.splitlines() if line.strip()]
    return [r for r in rows if r[2] != "ps"]      # ps se lista a sí mismo


def pids_matching(pattern: str) -> list:
    out = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout
    return [int(p) for p in out.split()]


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Etapa 2: configuración aislada en un directorio temporal para no leer
        # ni escribir la configuración real del usuario (~/.config/nexoterminal).
        import tempfile
        cls._xdg = tempfile.mkdtemp(prefix="nexoterminal-pruebas-")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(cls._xdg, "config")
        os.environ["XDG_STATE_HOME"] = os.path.join(cls._xdg, "state")
        sanitize_environment()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        # Sin diálogos durante las pruebas: se acepta siempre la confirmación.
        cls.confirmations = []
        window_module.dialogs.confirm = lambda *a: cls.confirmations.append(a[1]) or True
        cls.win = cls.app.open_window("/proyectos" if os.path.isdir("/proyectos") else HOME)
        assert wait_until(lambda: cls.win.tabs.current().session.pid > 0)
        assert wait_until(lambda: "$" in screen(cls.win.tabs.current()))

    @classmethod
    def tearDownClass(cls):
        if cls.win.get_realized() or cls.win.get_visible():
            cls.win.do_delete_event(None)
        wait_until(lambda: not children_of(os.getpid()), 6)
        cls.app.release()

    # -- utilidades ----------------------------------------------------
    def run_cmd(self, view, command: str, expect: str, timeout: float = 8.0):
        view.terminal.feed_child((command + "\n").encode())
        self.assertTrue(wait_until(lambda: expect in screen(view), timeout),
                        f"no apareció {expect!r}:\n{screen(view)}")

    def wait_idle(self, view):
        self.assertTrue(wait_until(lambda: not view.session.is_busy()))
        pump(0.2)

    # -- pruebas ---------------------------------------------------------
    def test_01_real_bash_on_pty(self):
        view = self.win.tabs.current()
        pid = view.session.pid
        self.assertEqual(procinfo.process_name(pid), "bash")
        tty = os.readlink(f"/proc/{pid}/fd/0")
        self.assertTrue(tty.startswith("/dev/pts/"), tty)
        self.run_cmd(view, "echo NEXO_$((6*7)) $TERM", "NEXO_42 xterm-256color")
        # .bashrc del usuario leído (shell interactivo con su prompt coloreado)
        self.run_cmd(view, "case $- in *i*) echo INTERACTIVO;; esac", "INTERACTIVO")

    def test_02_utf8_and_ansi(self):
        view = self.win.tabs.current()
        self.run_cmd(view, r"printf '\e[31mROJO\e[0m ñandú ✓ 漢字\n'", "ROJO ñandú ✓ 漢字")

    def test_03_logical_directory(self):
        view = self.win.tabs.current()
        if os.path.islink("/proyectos"):
            self.wait_idle(view)
            self.assertEqual(view.current_directory(), "/proyectos")
            self.assertIn("/proyectos", self.win.header.get_title())

    def test_04_per_tab_directory(self):
        first = self.win.tabs.current()
        self.run_cmd(first, "cd /tmp && echo EN_TMP", "EN_TMP")
        self.wait_idle(first)
        second = self.win.new_tab()
        self.assertTrue(wait_until(lambda: second.session.pid > 0))
        self.assertTrue(wait_until(lambda: second.current_directory() == "/tmp"))
        self.run_cmd(second, "cd / && echo EN_RAIZ", "EN_RAIZ")
        self.wait_idle(second)
        self.assertEqual(second.current_directory(), "/")
        self.assertEqual(first.current_directory(), "/tmp")
        self.assertEqual(self.win.tabs.count(), 2)
        self.assertTrue(self.win.tabs.tabs_visible())
        self.win.close_tab(second)
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == 1))
        self.assertFalse(self.win.tabs.tabs_visible())

    def test_05_busy_detection_and_safe_clear(self):
        view = self.win.tabs.current()
        self.wait_idle(view)
        view.terminal.feed_child(b"sleep 30\n")
        self.assertTrue(wait_until(view.session.is_busy))
        self.assertEqual(view.session.foreground_name(), "sleep")
        sleeper = view.session.foreground_pgrp()
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        pump(0.3)
        self.assertTrue(procinfo.is_alive(sleeper), "limpiar no debe interrumpir el proceso")
        self.assertIn("sleep 30", screen(view))          # pantalla intacta
        self.assertIs(view.clear_scrollback(), ClearResult.SCROLLBACK_ONLY)
        self.assertEqual(scrollback_rows(view), 0)
        self.assertIn("sleep 30", screen(view))
        self.assertTrue(procinfo.is_alive(sleeper))
        view.terminal.feed_child(b"\x03")                 # Ctrl+C (lo hace la prueba)
        self.wait_idle(view)

    def test_06_clear_screen_wipes_scrollback_keeps_typed_line(self):
        view = self.win.tabs.current()
        self.run_cmd(view, "seq 1 200 | sed 's/^/LINEA_/'; echo MARCA_FIN", "MARCA_FIN")
        self.wait_idle(view)
        self.assertGreater(scrollback_rows(view), 0)
        view.insert_text("echo texto_parcial")
        self.assertTrue(wait_until(lambda: "texto_parcial" in screen(view)))
        self.assertIs(view.clear_screen(), ClearResult.CLEARED)
        self.assertTrue(wait_until(lambda: "MARCA_FIN" not in screen(view)))
        self.assertIn("echo texto_parcial", screen(view))  # la línea escrita se conserva
        self.assertNotIn("\ntexto_parcial", screen(view))   # y no se ejecutó
        # Etapa 3.1 (requisito nuevo): también se vacía el historial de
        # desplazamiento, como «clear». Antes se conservaba.
        self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0))
        view.terminal.feed_child(b"\x15")                   # Ctrl+U: borra la línea

    def test_07_clear_scrollback_idle(self):
        view = self.win.tabs.current()
        self.run_cmd(view, "seq 1 200; echo OTRA_MARCA", "OTRA_MARCA")
        self.wait_idle(view)
        # Etapa 3.1: «Eliminar historial de desplazamiento» ya no limpia la
        # pantalla (eso lo hace «Limpiar pantalla»): solo vacía el historial.
        self.assertIs(view.clear_scrollback(), ClearResult.CLEARED)
        self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0))
        self.assertIn("OTRA_MARCA", screen(view))

    def test_08_search(self):
        view = self.win.tabs.current()
        self.run_cmd(view, "echo AGUJA_EN_PAJAR", "AGUJA_EN_PAJAR")
        self.assertIsNone(view.set_search("aguja_en", False, False))
        self.assertTrue(view.find_previous())
        self.assertIsNone(view.set_search("aguja_en", True, False))
        self.assertFalse(view.find_previous())
        self.assertIsNone(view.set_search(r"AG.JA_EN_P\w+", True, True))
        self.assertTrue(view.find_previous())
        self.assertIsNotNone(view.set_search("(", False, True))   # expresión no válida
        self.assertIsNone(view.set_search("(", False, False))     # literal válido
        view.clear_search()
        # A través de la interfaz
        self.win.open_search()
        self.win.search.entry.set_text("AGUJA")
        self.assertTrue(wait_until(lambda: view.terminal.get_has_selection()))
        self.win.search.close()
        self.assertFalse(self.win.search.is_open)

    def test_09_copy_and_paste(self):
        view = self.win.tabs.current()
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        previous = clipboard.wait_for_text()
        try:
            self.run_cmd(view, "echo COPIAME_123", "COPIAME_123")
            view.terminal.unselect_all()
            self.assertFalse(view.copy())                      # sin selección
            view.terminal.select_all()
            self.assertTrue(view.copy())
            self.assertTrue(wait_until(lambda: "COPIAME_123" in (clipboard.wait_for_text() or "")))
            view.terminal.unselect_all()
            clipboard.set_text("echo PEGADO_OK", -1)
            clipboard.store()
            pump(0.2)
            view.paste()
            self.assertTrue(wait_until(lambda: "echo PEGADO_OK" in screen(view)))
            pump(0.3)
            self.assertNotIn("\nPEGADO_OK", screen(view))      # pegar no ejecuta
            view.terminal.feed_child(b"\x15")
        finally:
            if previous is not None:
                clipboard.set_text(previous, -1)
                clipboard.store()

    def test_10_insert_quick_access_without_executing(self):
        view = self.win.tabs.current()
        self.wait_idle(view)
        self.assertTrue(self.win.insert_into_current("cd -- /proyectos"))
        self.assertTrue(wait_until(lambda: "cd -- /proyectos" in screen(view)))
        pump(0.3)
        self.assertNotEqual(procinfo.process_cwd(view.session.pid),
                            os.path.realpath("/proyectos") if os.getcwd() != "/proyectos" else "")
        view.terminal.feed_child(b"\x15")
        # Con un proceso activo se pide confirmación antes de enviar nada
        view.terminal.feed_child(b"sleep 20\n")
        self.assertTrue(wait_until(view.session.is_busy))
        before = len(self.confirmations)
        self.win.insert_into_current("x")
        self.assertEqual(len(self.confirmations), before + 1)
        view.terminal.feed_child(b"\x03")
        self.wait_idle(view)

    def test_11_close_tab_leaves_no_orphans_or_zombies(self):
        view = self.win.new_tab(HOME)
        self.assertTrue(wait_until(lambda: view.session.pid > 0))
        self.assertTrue(wait_until(lambda: "$" in screen(view)))
        view.terminal.feed_child(b"sleep 1001 & sleep 1002\n")
        self.assertTrue(wait_until(lambda: pids_matching("^sleep 1001$") and pids_matching("^sleep 1002$")))
        self.assertTrue(wait_until(view.session.is_busy))
        shell = view.session.pid
        before = len(self.confirmations)
        self.win.close_tab(view)
        self.assertEqual(len(self.confirmations), before + 1)   # se pidió confirmación
        self.assertTrue(wait_until(lambda: not pids_matching("^sleep 100[12]$"), 6),
                        "quedaron procesos huérfanos")
        self.assertTrue(wait_until(lambda: not procinfo.is_alive(shell)))
        self.assertTrue(wait_until(lambda: view not in self.win._pending_close))
        zombies = [c for c in children_of(os.getpid()) if c[1].startswith("Z")]
        self.assertEqual(zombies, [])

    def test_12_repeated_open_close_is_stable(self):
        def fds():
            return len(os.listdir("/proc/self/fd"))

        def rss_kb():
            with open("/proc/self/status") as fh:
                return int(next(line for line in fh if line.startswith("VmRSS")).split()[1])

        for _ in range(3):   # calentamiento (cachés de fuentes, iconos…)
            v = self.win.new_tab(HOME)
            wait_until(lambda: "$" in screen(v))
            self.win.close_tab(v)
            wait_until(lambda: not self.win._pending_close)
        fds_before, rss_before = fds(), rss_kb()
        for _ in range(25):
            v = self.win.new_tab(HOME)
            self.assertTrue(wait_until(lambda: "$" in screen(v)))
            self.win.close_tab(v)
        self.assertTrue(wait_until(lambda: not self.win._pending_close, 10))
        pump(0.5)
        self.assertEqual(self.win.tabs.count(), 1)
        self.assertLessEqual(fds(), fds_before + 2, "fuga de descriptores")
        growth = rss_kb() - rss_before
        print(f"\n    25 pestañas abiertas/cerradas: RSS {rss_before} → {rss_kb()} kB "
              f"(Δ {growth} kB), fds {fds_before} → {fds()}")
        self.assertLess(growth, 15000, "crecimiento de memoria excesivo")
        self.assertEqual([c for c in children_of(os.getpid()) if c[1].startswith("Z")], [])
        self.assertEqual(len(children_of(os.getpid())), 1)   # solo el shell de la pestaña viva

    def test_13_interactive_application(self):
        view = self.win.tabs.current()
        self.wait_idle(view)
        view.terminal.feed_child(b"vi -u NONE -N /tmp/nexoterminal-prueba-vi.txt\n")
        self.assertTrue(wait_until(lambda: view.session.foreground_name() == "vi"
                                   or view.session.foreground_name().startswith("vim")))
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        view.terminal.feed_child(b"\x1b:q!\r")
        self.wait_idle(view)
        self.run_cmd(view, "echo VI_CERRADO", "VI_CERRADO")

    def test_14_shortcuts_installed(self):
        self.assertEqual(self.app.get_accels_for_action("win.copy"), ["<Primary><Shift>c"])
        self.assertEqual(self.app.get_accels_for_action("win.switch-tab(2)"), ["<Alt>2"])
        for name in ("new-tab", "close-tab", "copy", "paste", "find", "clear",
                     "clear-scrollback", "toggle-sidebar", "zoom-in", "fullscreen"):
            self.assertIsNotNone(self.win.lookup_action(name), name)

    def test_15_sidebar_toggle_and_zoom(self):
        self.win.activate_action("toggle-sidebar", None)
        self.assertFalse(self.win.sidebar.get_reveal_child())
        self.win.activate_action("toggle-sidebar", None)
        self.assertTrue(self.win.sidebar.get_reveal_child())
        view = self.win.tabs.current()
        self.win.activate_action("zoom-in", None)
        self.assertAlmostEqual(view.terminal.get_font_scale(), 1.1)
        self.win.activate_action("zoom-reset", None)
        self.assertAlmostEqual(view.terminal.get_font_scale(), 1.0)

    def test_16_exit_closes_tab(self):
        view = self.win.new_tab(HOME)
        self.assertTrue(wait_until(lambda: "$" in screen(view)))
        view.terminal.feed_child(b"exit\n")
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == 1))

    def test_17_claude_code_git_and_env(self):
        view = self.win.tabs.current()
        self.wait_idle(view)
        self.run_cmd(view, "echo COLORTERM=$COLORTERM VTE=${VTE_VERSION:+si}", "COLORTERM=truecolor VTE=si")
        self.run_cmd(view, "git --version", "git version")
        if any(os.access(os.path.join(d, "claude"), os.X_OK)
               for d in os.environ.get("PATH", "").split(":") + [HOME + "/.local/bin"]):
            self.run_cmd(view, "PATH=$PATH:$HOME/.local/bin claude --version", "Claude Code", 20)
        self.wait_idle(view)

    def test_99_close_window_terminates_shells(self):
        shells = [v.session.pid for v in self.win.tabs.views()]
        self.win.do_delete_event(None)
        self.assertTrue(wait_until(lambda: not any(procinfo.is_alive(p) for p in shells)))
        self.assertTrue(wait_until(lambda: not children_of(os.getpid())))


if __name__ == "__main__":
    unittest.main()
