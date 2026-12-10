# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Capturas reales para la documentación pública, sin datos personales.

    python3 tests/capturas_publicas.py DESTINO

Abre NexoTerminal (código fuente) en un servidor X privado (Xephyr + metacity),
nunca en el escritorio del usuario, con una configuración y un HOME temporales.
El prompt usa una función real de NexoTerminal: perfil «Custom» con los nombres
visibles «user» y «nexoaustral» (Preferencias → Prompt), de modo que
no aparecen el usuario ni el equipo reales. Genera capturas en inglés y español.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def child(dest: Path, lang: str) -> None:
    home = Path(os.environ["HOME"])
    work = home / "projects" / "nexoterminal"
    sys.path.insert(0, str(ROOT / "src"))
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib

    from nexoterminal.application import NexoTerminalApplication, sanitize_environment
    from nexoterminal.readiness import State

    def pump(seconds):
        ctx = GLib.MainContext.default()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while ctx.iteration(False):
                pass
            time.sleep(0.01)

    def wait(predicate, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            pump(0.05)
            if predicate():
                return True
        raise SystemExit("tiempo agotado")

    def shot(widget, name):
        pump(0.6)
        win = widget.get_window()
        pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
        pb.savev(str(dest / f"{name}.png"), "png", [], [])
        print("captura", dest / f"{name}.png")

    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    app.register(None)
    app.hold()
    win = app.open_window(str(work))
    win.set_default_size(980, 620)
    win.present()
    view = win.tabs.current()
    wait(lambda: view.readiness() is State.READY)
    view.run_command("ls --color=auto -p")
    wait(lambda: view.readiness() is State.READY)
    view.run_command("git --version")
    wait(lambda: view.readiness() is State.READY)
    pump(0.8)
    shot(win, f"{lang}-main-window")
    win.open_popover("launchers")
    pump(0.6)
    shot(win, f"{lang}-quick-launchers")
    for button in win.sidebar.buttons.values():
        if getattr(button, "popover", None) is not None:
            button.popover.popdown()
    pump(0.3)
    prefs = app.show_preferences(win, "appearance")
    prefs.resize(760, 560)
    pump(0.6)
    shot(prefs, f"{lang}-preferences-appearance")
    prefs.stack.set_visible_child_name("interface")
    pump(0.4)
    shot(prefs, f"{lang}-preferences-language")
    prefs.destroy()
    pump(0.3)
    # Ventana «Acerca de NexoTerminal» (1.0.0): página principal y créditos.
    from gi.repository import Gtk
    dialog = app.show_about(win)
    pump(0.8)
    shot(dialog, f"{lang}-about")

    def toggles(widget):
        found = [widget] if isinstance(widget, Gtk.ToggleButton) else []
        if isinstance(widget, Gtk.Container):
            children = []
            widget.forall(lambda child, *_: children.append(child), None)
            for child in children:
                found.extend(toggles(child))
        return found

    credits = next(t for t in toggles(dialog)
                   if (t.get_label() or "").replace("_", "") in ("Credits", "Créditos"))
    credits.set_active(True)
    pump(0.6)
    shot(dialog, f"{lang}-about-credits")
    dialog.destroy()
    app.prefs.flush()
    win.do_delete_event(None)
    pump(1.5)
    app.release()


def main(dest: Path) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    read_fd, write_fd = os.pipe()
    xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen", "1280x800",
                               "-nolisten", "tcp", "-noreset"], pass_fds=(write_fd,),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(write_fd)
    wm = None
    try:
        with os.fdopen(read_fd) as pipe:
            display = ":" + pipe.readline().strip()
        base = {k: v for k, v in os.environ.items()
                if k not in ("WAYLAND_DISPLAY", "NEXOTERMINAL_LANGUAGE", "LANGUAGE")}
        base.update(DISPLAY=display, GDK_BACKEND="x11", NEXO_XEPHYR_PRIVADO=display)
        if shutil.which("metacity"):
            wm = subprocess.Popen(["metacity", "--display", display, "--sm-disable"], env=base,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1)
        for lang in ("en", "es"):
            with tempfile.TemporaryDirectory(prefix="nexoterminal-capturas-") as tmp:
                tmp = Path(tmp)
                home = tmp / "home" / "user"
                work = home / "projects" / "nexoterminal"
                for sub in ("docs", "src", "tests"):
                    (work / sub).mkdir(parents=True)
                for name in ("README.md", "LICENSE", "CHANGELOG.md"):
                    (work / name).write_text("")
                (work / "build.sh").write_text("#!/bin/sh\n")
                (work / "build.sh").chmod(0o755)
                # Sin el aviso de /etc/bash.bashrc sobre sudo (HOME nuevo).
                (home / ".sudo_as_admin_successful").write_text("")
                config = tmp / "config" / "nexoterminal"
                config.mkdir(parents=True)
                (config / "preferences.json").write_text(json.dumps({
                    "version": 5,
                    "preferences": {
                        "interface": {"language": lang},
                        "prompt": {"profile": "custom", "user_text": "user",
                                   "host_text": "nexoaustral"},
                    }}))
                env = dict(base, HOME=str(home), XDG_CONFIG_HOME=str(tmp / "config"),
                           XDG_STATE_HOME=str(tmp / "state"),
                           XDG_CACHE_HOME=str(tmp / "cache"),
                           XDG_RUNTIME_DIR=str(tmp / "run"),
                           HISTFILE=str(tmp / "bash_history"),
                           LANG="en_US.UTF-8" if lang == "en" else "es_CL.UTF-8")
                (tmp / "run").mkdir(mode=0o700)
                proc = subprocess.run([sys.executable, __file__, "--child", str(dest), lang],
                                      env=env, cwd=str(work), capture_output=True, text=True,
                                      timeout=180)
                sys.stdout.write(proc.stdout)
                if proc.returncode != 0:
                    sys.stderr.write(proc.stderr)
                    return proc.returncode
        return 0
    finally:
        for process in (wm, xephyr):
            if process is not None:
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 2:
        sys.exit(main(Path(sys.argv[1]).resolve()))
    else:
        sys.exit(__doc__)
