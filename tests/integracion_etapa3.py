# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3 — validación funcional con VTE, PTY y Bash reales.

Se ejecuta en un proceso propio (lo lanza test_etapa3.py). Configuración,
estado, canal e historial temporales. No usa la red ni servidores externos:
ssh solo se comprueba con ``ssh -V`` y sudo solo hasta su petición de
contraseña (se cancela con Ctrl+C; nunca se escribe una contraseña).
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = Path(tempfile.mkdtemp(prefix="nexoterminal-e3i-"))
os.environ["XDG_CONFIG_HOME"] = str(_TMP / "config")
os.environ["XDG_STATE_HOME"] = str(_TMP / "state")
os.environ["XDG_RUNTIME_DIR"] = str(_TMP / "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
os.environ["HISTFILE"] = str(_TMP / "bash_history")
Path(os.environ["HISTFILE"]).write_text("git status\nls -la\n")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Vte  # noqa: E402

from nexoterminal import dialogs  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402
from nexoterminal.terminal_view import ClearResult  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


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


def htop_diagnostics(view):
    """Estado del PTY y de sus procesos cuando un programa no termina (solo lectura)."""
    import termios
    lines = []
    try:
        fd = view.terminal.get_pty().get_fd()
        tty = os.ttyname(fd) if os.isatty(fd) else None
    except OSError:
        fd, tty = None, None
    shell = view.session.pid
    lines.append(f"shell {shell}, primer plano {view.session.foreground_pgrp()}, "
                 f"estado {view.readiness()}, tty {tty}")
    if fd is not None:
        lflag = termios.tcgetattr(fd)[3]
        lines.append("lflag: " + " ".join(n for n in ("ICANON", "ECHO", "ISIG", "IEXTEN")
                                          if lflag & getattr(termios, n)))
    ps = subprocess.run(["ps", "-o", "pid,ppid,pgid,tpgid,stat,wchan:24,etime,args", "-s",
                         str(shell)], capture_output=True, text=True)
    lines.append(ps.stdout.strip() or ps.stderr.strip())
    for line in ps.stdout.splitlines()[1:]:
        pid = line.split()[0]
        if "htop" in line:
            try:
                status = open(f"/proc/{pid}/status").read().splitlines()
                lines.append("htop " + " | ".join(x for x in status if x.startswith(
                    ("State", "SigBlk", "SigIgn", "SigCgt"))))
            except OSError as exc:
                lines.append(f"htop {pid}: {exc}")
    version = subprocess.run(["htop", "--version"], capture_output=True, text=True)
    lines.append("versión: " + (version.stdout or version.stderr).strip().splitlines()[0])
    return "\n".join(lines)


def key(keyval, state=0):
    return SimpleNamespace(keyval=keyval, state=Gdk.ModifierType(state))


def children(pid):
    out = subprocess.run(["ps", "-o", "pid=,stat=,comm=", "--ppid", str(pid)],
                         capture_output=True, text=True).stdout
    return [line.split(None, 2) for line in out.splitlines() if line.strip()]


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa3ValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls._orig = {n: getattr(dialogs, n) for n in ("confirm", "ask", "error", "info")}
        dialogs.confirm = dialogs.ask = lambda *_a, **_k: True
        dialogs.error = dialogs.info = lambda *_a, **_k: None
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.work = _TMP / "trabajo con espacios ñ"
        cls.work.mkdir()
        cls.win = cls.app.open_window(str(cls.work))
        cls.win.present()
        assert wait_until(lambda: cls.win.tabs.current().prompt.at_prompt, 10)

    @classmethod
    def tearDownClass(cls):
        for name, func in cls._orig.items():
            setattr(dialogs, name, func)
        for window in list(cls.app.get_windows()):
            window.do_delete_event(None)
        pump(1.0)
        cls.app.release()

    def setUp(self):
        # Estado limpio aunque la prueba anterior fallara a medias.
        for view in self.win.tabs.views():
            state = view.readiness()
            if state is State.EDITING:
                view.terminal.feed_child(b"\x15")
            elif state is not State.READY:
                view.terminal.feed_child(b"\x03")
                wait_until(lambda: view.readiness() is not State.PROGRAM, 3)
                view.terminal.feed_child(b"\x15")
        pump(0.2)

    def view(self):
        return self.win.tabs.current()

    def ready(self, view=None, timeout=10):
        view = view or self.view()
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, timeout),
                        f"estado {view.readiness()}")

    def typed(self, text, view=None):
        """Simula lo que el usuario teclea (llega al PTY como el teclado)."""
        (view or self.view()).terminal.feed_child(text.encode())

    def run_and_wait(self, command, marker, timeout=10):
        self.ready()
        self.assertTrue(self.win.run_in_current(command))
        self.assertTrue(wait_until(lambda: marker in screen(self.view()), timeout),
                        screen(self.view())[-400:])
        self.ready(timeout=timeout)

    def assert_no_suggestions_in_program(self, view, type_probe=True):
        """Sin sugerencias ni teclas interceptadas dentro de un programa. Con
        ``type_probe`` se teclea además «git » (solo donde no altera el programa)."""
        sg = view.suggestions
        if type_probe:
            self.typed("git ", view)
            pump(0.5)
        self.assertFalse(sg.suggestions, "sugerencias dentro de un programa")
        for keyval in (Gdk.KEY_Right, Gdk.KEY_Down, Gdk.KEY_Tab, Gdk.KEY_Escape, Gdk.KEY_Return):
            self.assertFalse(sg._on_key(view.terminal, key(keyval)), "tecla interceptada")

    # ----------------------------------------------------------- Bash y Tab
    def test_01_native_tab_completion(self):
        # Con salto final: el prompt siguiente empieza en la columna 0 (readline no sabe
        # de texto previo en su fila y, con la línea ajustada, situaría mal el cursor).
        (self.work / "archivo_unico_tab.txt").write_text("x\n")
        self.ready()
        self.typed("cat archivo_uni\t")
        self.assertTrue(wait_until(
            lambda: (self.view().suggestions.current_line() or "").startswith(
                "cat archivo_unico_tab.txt")), "Tab de Bash no completó")
        self.typed("\n")
        self.ready()
        self.typed("ech\t")
        self.assertTrue(wait_until(lambda: (self.view().suggestions.current_line() or "")
                                   .startswith("echo ")))
        self.typed("\x15")
        self.ready()
        # Orden más ancha que el terminal (ajuste visual en varias filas, como con un
        # prompt largo): el completado de Bash y la línea lógica siguen funcionando.
        view = self.view()
        prefix = "cat " + "./" * (view.terminal.get_column_count() // 2 + 5)
        self.typed(prefix + "archivo_uni\t", view)
        self.assertTrue(wait_until(lambda: (view.suggestions.current_line() or "") ==
                                   prefix + "archivo_unico_tab.txt "),
                        repr(view.suggestions.current_line()))
        self.assertGreater(view.terminal.get_cursor_position()[1], view.prompt.anchor[1])
        self.typed("\x15", view)
        self.ready(view)
        # Una orden realmente multilínea (prompt secundario) no es una línea lógica.
        self.typed("echo uno \\\n dos", view)
        self.assertTrue(wait_until(lambda: view.readiness() is State.EDITING))
        self.assertIsNone(view.suggestions.current_line())
        self.typed("\x03", view)
        self.ready(view)

    def test_02_git(self):
        if not shutil.which("git"):
            self.skipTest("git no está instalado")
        self.run_and_wait("git init -q repo-prueba && git -C repo-prueba status --short "
                          "&& echo GIT_LISTO", "GIT_LISTO")
        self.assertTrue((self.work / "repo-prueba" / ".git").is_dir())

    def test_03_ssh_version_only(self):
        if not shutil.which("ssh"):
            self.skipTest("ssh no está instalado")
        self.run_and_wait("ssh -V 2>&1; echo SSH_LISTO", "SSH_LISTO")
        self.assertIn("OpenSSH", screen(self.view()))

    def test_04_sudo_password_prompt_is_protected(self):
        if not shutil.which("sudo"):
            self.skipTest("sudo no está instalado")
        view = self.view()
        self.ready()
        # -k: pide la contraseña sin usar ni borrar la autorización en caché.
        # El indicador se escribe partido ('CONTRASENA_''SUDO'): la línea tecleada
        # que repite el terminal no lo contiene, solo la petición real de sudo.
        self.typed("sudo -k -p 'CONTRASENA_''SUDO: ' true\n", view)
        if not wait_until(lambda: "CONTRASENA_SUDO" in screen(view), 6):
            self.typed("\x03", view)
            self.ready(view)
            # En CI (sudo sin contraseña por defecto) el flujo de trabajo configura una
            # petición real para «true»; allí no pedirla es un fallo, no una omisión.
            if os.environ.get("NEXO_REQUIERE_PETICION_SUDO") == "1":
                self.fail("sudo no pidió contraseña y la CI exige una petición real")
            self.skipTest("sudo no pidió contraseña (NOPASSWD o política del sistema)")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PASSWORD),
                        f"estado {view.readiness()}")
        self.assertFalse(self.win.insert_into_current("texto que no debe llegar"))
        # Rechazar «ejecutar en una pestaña nueva»: si se aceptara, la pestaña nueva
        # pasaría a ser la actual y las teclas siguientes ya no irían a sudo.
        dialogs.ask = lambda *_a, **_k: False
        try:
            self.assertFalse(self.win.run_in_current("echo no"))
        finally:
            dialogs.ask = lambda *_a, **_k: True
        self.assertIs(self.view(), view)
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        self.assertIs(view.readiness(), State.PASSWORD)
        self.assert_no_suggestions_in_program(view)
        self.typed("\x03", view)                    # cancelar sin contraseña
        # Ctrl+C termina sudo (y Bash descarta el resto de la línea): vuelve el prompt.
        self.ready(view, 10)
        self.assertFalse(view.busy_known())

    def test_05_nano(self):
        if not shutil.which("nano"):
            self.skipTest("nano no está instalado")
        view = self.view()
        self.ready()
        self.typed("nano --ignorercfiles nota_nano.txt\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM))
        self.assertTrue(wait_until(lambda: "nota_nano.txt" in screen(view)))
        self.assert_no_suggestions_in_program(view)
        self.typed("\x18")                          # Ctrl+X
        self.assertTrue(wait_until(lambda: "?" in screen(view).splitlines()[-3:].__str__()
                                   or view.readiness() is State.READY, 4))
        if view.readiness() is not State.READY:
            self.typed("n")                         # no guardar
        self.ready()
        self.assertFalse((self.work / "nota_nano.txt").exists())

    def test_06_vi(self):
        vi = shutil.which("vim") or shutil.which("vi")
        if not vi:
            self.skipTest("vi no está instalado")
        view = self.view()
        self.ready()
        self.typed(f"{os.path.basename(vi)} -u NONE nota_vi.txt\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM))
        pump(0.5)
        self.assert_no_suggestions_in_program(view)
        self.typed("\x1b:q!\r")
        self.ready()
        self.assertFalse((self.work / "nota_vi.txt").exists())

    def test_07_htop(self):
        if not shutil.which("htop"):
            self.skipTest("htop no está instalado (no se instala nada en esta etapa)")
        view = self.view()
        self.ready(view)
        self.typed("htop\n", view)
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM))
        # Las teclas solo se envían con la interfaz de htop ya dibujada: en una máquina
        # lenta (CI), una tecla que llega mientras htop configura el terminal puede
        # perderse y htop no se cerraría.
        self.assertTrue(wait_until(lambda: "Tasks:" in screen(view) and "Quit" in screen(view),
                                   15), screen(view)[-400:])
        drawn = screen(view)
        # Sin teclear «git »: en htop esas letras son órdenes (t = árbol, espacio =
        # marcar) y cambiarían su estado. Las comprobaciones sintéticas se conservan.
        self.assert_no_suggestions_in_program(view, type_probe=False)
        after_keys = screen(view)
        self.typed("q", view)
        if wait_until(lambda: view.readiness() is State.READY, 10):
            return
        # Diagnóstico para la CI (la prueba sigue fallando): qué hay en primer plano,
        # en qué estado está htop, si recibió las teclas y si responde a F10.
        report = [htop_diagnostics(view),
                  f"pantalla cambió antes de «q»: {after_keys != drawn}",
                  f"pantalla tras «q»:\n{screen(view)[-1200:]}"]
        self.typed("\x1b[21~", view)                     # F10: la otra tecla de salida
        report.append(f"sale con F10: {wait_until(lambda: view.readiness() is State.READY, 5)}")
        self.fail("htop no terminó con «q»\n" + "\n".join(report))

    # -------------------------------------------------- procesos y pestañas
    def test_08_long_running_process(self):
        view = self.view()
        self.ready()
        self.typed("for i in $(seq 1 60); do echo LINEA_$i; sleep 0.03; done\n")
        self.assertTrue(wait_until(lambda: view.busy_known() is True, 3))
        self.assertIn(view.readiness(), (State.SHELL_BUSY, State.PROGRAM))
        dialogs.ask = lambda *_a, **_k: False       # no aceptar «ejecutar en pestaña nueva»
        try:
            self.assertFalse(self.win.run_in_current("echo no"))
        finally:
            dialogs.ask = lambda *_a, **_k: True
        self.assertIs(self.view(), view)
        self.assertTrue(wait_until(lambda: "LINEA_60" in screen(view), 10))
        self.ready(view)
        self.assertFalse(view.busy_known())

    def test_09_multiple_tabs_and_close_active_sessions(self):
        before = self.win.tabs.count()
        views = [self.win.new_tab(str(self.work)) for _ in range(5)]
        for v in views:
            self.assertTrue(wait_until(lambda v=v: v.readiness() is State.READY, 10))
        self.assertEqual(self.win.tabs.count(), before + 5)
        self.assertIn(f"{before + 5} pestañas", self.win.statusbar.tabs.get_text())
        busy = views[0]
        busy.terminal.feed_child(b"sleep 300\n")
        self.assertTrue(wait_until(lambda: busy.readiness() is State.PROGRAM))
        pids = [v.session.pid for v in views]
        sleeper = [c for c in children(busy.session.pid) if c[2] == "sleep"]
        self.assertTrue(sleeper)
        for v in views:
            self.win.close_tab(v)                  # el diálogo de confirmación acepta
        self.assertTrue(wait_until(
            lambda: all(not os.path.exists(f"/proc/{p}") for p in pids), 10), "shells vivos")
        self.assertFalse(os.path.exists(f"/proc/{sleeper[0][0]}"), "sleep huérfano")
        me = children(os.getpid())
        self.assertFalse([c for c in me if c[1].startswith("Z")], f"zombis: {me}")
        self.assertEqual(self.win.tabs.count(), before)

    def test_10_resize(self):
        view = self.view()
        self.ready()
        self.win.unmaximize()
        self.win.resize(700, 420)
        pump(0.8)
        cols1 = view.terminal.get_column_count()
        self.win.resize(1100, 600)
        self.assertTrue(wait_until(lambda: view.terminal.get_column_count() > cols1, 5))
        cols2, rows2 = view.terminal.get_column_count(), view.terminal.get_row_count()
        self.run_and_wait("echo TAMANO_$(stty size | tr ' ' x)", "TAMANO_")
        self.assertIn(f"TAMANO_{rows2}x{cols2}", screen(view))

    def test_11_unicode_symlinks_and_spaces(self):
        target = self.work / "destino real"
        target.mkdir(exist_ok=True)
        link = self.work / "enlace → ñ"
        if not link.exists():
            link.symlink_to(target)
        self.run_and_wait("cd -- 'enlace → ñ' && echo 'ñandú 漢字 😀 Ω' && pwd", "ñandú 漢字 😀 Ω")
        view = self.view()
        self.assertTrue(wait_until(lambda: view.current_directory() == str(link)),
                        view.current_directory())
        # Con caracteres anchos en la línea no se ofrecen sugerencias (no se lee con certeza).
        self.typed("echo 漢字")
        pump(0.5)
        self.assertIsNone(view.suggestions.current_line())
        self.typed("\x15")
        self.run_and_wait(f"cd -- '{self.work}'", "")

    # ------------------------------------------------------------- auditoría
    def test_12_clear_never_reaches_a_shell_read(self):
        """Ctrl+L no debe entrar en una lectura del propio shell (p. ej. read -s)."""
        view = self.view()
        self.ready()
        self.typed("read -rs CLAVE; printf 'LEIDO[%q]\\n' \"$CLAVE\"\n")
        self.assertTrue(wait_until(lambda: view.readiness() is State.PASSWORD))
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        self.assertIs(view.clear_scrollback(), ClearResult.SCROLLBACK_ONLY)
        self.win.clear_screen()
        self.typed("abc\n")
        self.assertTrue(wait_until(lambda: "LEIDO[abc]" in screen(view)), screen(view)[-200:])
        self.ready()

    def test_13_insert_text_uses_protected_paste(self):
        view = self.view()
        self.ready()
        calls = []
        original = view.paste_command
        view.paste_command = lambda text: (calls.append(text), original(text))
        try:
            view.insert_text("echo INSERTADO_PEGADO")
        finally:
            del view.paste_command
        self.assertEqual(calls, ["echo INSERTADO_PEGADO"])
        pump(0.5)
        self.assertIs(view.readiness(), State.EDITING)        # no se ejecutó
        self.typed("\x15")
        self.ready()

    def test_14_repeated_suggestions_do_not_grow(self):
        view = self.view()
        self.ready()
        with open("/proc/self/status") as fh:
            rss0 = int(next(l for l in fh if l.startswith("VmRSS")).split()[1])
        for _ in range(40):
            self.typed("git st")
            wait_until(lambda: view.suggestions.inline_visible(), 2)
            self.typed("\x15")
            pump(0.03)
        with open("/proc/self/status") as fh:
            rss1 = int(next(l for l in fh if l.startswith("VmRSS")).split()[1])
        self.assertLess(rss1 - rss0, 4096, f"RSS creció {rss1 - rss0} kB")
        self.ready()


if __name__ == "__main__":
    unittest.main()
