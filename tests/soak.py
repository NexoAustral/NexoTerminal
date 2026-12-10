# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Prueba de sesión prolongada (manual): python3 tests/soak.py [MINUTOS]

Durante MINUTOS (5 por defecto) repite en ciclos:
- ejecutar órdenes;
- escribir para provocar sugerencias;
- abrir y cerrar pestañas;
- abrir y cerrar Preferencias e Historial.

Informa de la evolución de la memoria RSS, los descriptores abiertos, los procesos hijos
y las ventanas. Usa una configuración, un estado y un historial temporales.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import gc
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_TMP = Path(tempfile.mkdtemp(prefix="nexoterminal-soak-"))
os.environ["XDG_CONFIG_HOME"] = str(_TMP / "config")
os.environ["XDG_STATE_HOME"] = str(_TMP / "state")
os.environ["XDG_RUNTIME_DIR"] = str(_TMP / "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
os.environ["HISTFILE"] = str(_TMP / "hist")
Path(os.environ["HISTFILE"]).write_text("git status\nls -la\ngit log --oneline\n")

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import GLib  # noqa: E402

from nexoterminal import dialogs  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402


def pump(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.005)


def wait(pred, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        pump(0.02)
        if pred():
            return True
    return False


def sample():
    with open("/proc/self/status") as fh:
        rss = int(next(line for line in fh if line.startswith("VmRSS")).split()[1])
    fds = len(os.listdir("/proc/self/fd"))
    kids = sum(1 for p in os.listdir("/proc") if p.isdigit() and _ppid(p) == os.getpid())
    return rss, fds, kids


def _ppid(pid):
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return int(fh.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return -1


def main():
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 5
    sanitize_environment()
    dialogs.confirm = dialogs.ask = lambda *_a, **_k: True
    app = NexoTerminalApplication(unique=False)
    app.register(None)
    app.hold()
    win = app.open_window(str(_TMP))
    view = win.tabs.current()
    wait(lambda: view.readiness() is State.READY, 10)
    pump(2)
    start = sample()
    print(f"inicio: RSS {start[0]} kB, fds {start[1]}, hijos {start[2]}")
    cycles = 0
    end = time.monotonic() + minutes * 60
    while time.monotonic() < end:
        view = win.tabs.current()
        wait(lambda: view.readiness() is State.READY)
        win.run_in_current(f"echo ciclo {cycles}; ls -la > /dev/null")
        wait(lambda: view.readiness() is State.READY)
        view.terminal.feed_child(b"git st")
        pump(0.15)
        view.terminal.feed_child(b"\x15")
        tab = win.new_tab(str(_TMP))
        wait(lambda: tab.readiness() is State.READY)
        win.close_tab(tab)
        if cycles % 5 == 0:
            app.show_preferences(win, "prompt")
            pump(0.2)
            if app._prefs_window is not None:
                app._prefs_window.destroy()
            win.show_history()
            pump(0.2)
            if win._history_window is not None:
                win._history_window.destroy()
        pump(0.3)
        cycles += 1
        if cycles % 50 == 0:
            gc.collect()
            rss, fds, kids = sample()
            print(f"  ciclo {cycles}: RSS {rss} kB, fds {fds}, hijos {kids}, "
                  f"ventanas {len(app.get_windows())}", flush=True)
    gc.collect()
    pump(2)
    final = sample()
    print(f"fin tras {cycles} ciclos ({minutes:g} min): RSS {final[0]} kB "
          f"(Δ {final[0] - start[0]} kB), fds {start[1]} → {final[1]}, "
          f"hijos {start[2]} → {final[2]}, ventanas {len(app.get_windows())}")
    win.do_delete_event(None)
    pump(1)


main()
