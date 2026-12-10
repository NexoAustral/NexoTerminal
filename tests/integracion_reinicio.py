# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.7 — aviso de idioma pendiente y botón «Restart now» de extremo a extremo.

Lo lanza ``test_i18n.py`` dentro de un servidor X privado (Xephyr). Ejecuta el
``main()`` real de NexoTerminal (proceso independiente, ``--separate``) con una
configuración temporal (``NEXO_REINICIO_DIR``):

1. Primera ejecución (instalación nueva → inglés):
   - el aviso y el botón están ocultos; elegir Español los muestra; volver a
     English los oculta; la elección se guarda sola;
   - con un programa en marcha (``sleep``) el botón pide confirmación; si se
     cancela no se cierra nada y el programa sigue;
   - al aceptar se cierran las ventanas (SIGHUP) y ``main()`` vuelve a lanzar
     NexoTerminal con ``exec``.
2. Segunda ejecución (el mismo PID tras ``exec``): interfaz en español, los
   procesos anteriores ya no existen (ni huérfanos ni zombis), el entorno
   regional del proceso y de la terminal nueva es el original, y el aviso
   está oculto; elegir English lo muestra en español.

El resultado se escribe en ``NEXO_REINICIO_DIR/resultado.json``. Nunca se usa
el escritorio del usuario ni su configuración.
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

TMP = Path(os.environ["NEXO_REINICIO_DIR"])
SHOTS = os.environ.get("NEXO_I18N_SHOTS", "")
MARK = TMP / "primera.json"
RESULT = TMP / "resultado.json"
LOCALE_VARS = ("LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES")
for name, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                  ("XDG_RUNTIME_DIR", "run"), ("XDG_CACHE_HOME", "cache")):
    os.environ[name] = str(TMP / sub)
    os.makedirs(os.environ[name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(TMP / "bash_history")
os.environ.pop("NEXOTERMINAL_LANGUAGE", None)
# Entorno regional antes de que NexoTerminal fije el idioma de la interfaz.
ORIGINAL = {name: os.environ.get(name) for name in LOCALE_VARS}

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from nexoterminal import application, dialogs, i18n  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

WORK = TMP / "proyecto"
WORK.mkdir(exist_ok=True)
checks = []


def check(name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})


def pump(seconds):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.01)


def wait_until(predicate, timeout=10.0):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def alive(pid):
    """Existe y no es un zombi."""
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def shot(widget, name):
    if not SHOTS:
        return
    pump(0.4)
    gdkwin = widget.get_window()
    pb = Gdk.pixbuf_get_from_window(gdkwin, 0, 0, gdkwin.get_width(), gdkwin.get_height())
    Path(SHOTS).mkdir(parents=True, exist_ok=True)
    pb.savev(str(Path(SHOTS) / f"{name}.png"), "png", [], [])


def terminal_locale(view, tag):
    out = TMP / f"locale-{tag}.txt"
    fmt = "|".join("%s" for _v in LOCALE_VARS)
    args = " ".join(f'"${{{v}-unset}}"' for v in LOCALE_VARS)
    view.run_command(f"printf '{fmt}\\n' {args} > {out}")
    wait_until(lambda: out.exists() and out.read_text().endswith("\n"), 10)
    return dict(zip(LOCALE_VARS, out.read_text().rstrip("\n").split("|")))


def expected_locale():
    return {k: (v if v is not None else "unset") for k, v in ORIGINAL.items()}


def ready_window(app):
    windows = [w for w in app.get_windows() if hasattr(w, "tabs")]
    if not windows:
        return None
    view = windows[0].tabs.current()
    return windows[0] if view is not None and view.readiness() is State.READY else None


def interface_prefs(app, win):
    prefs = app.show_preferences(win, "interface")
    prefs.resize(760, 560)
    pump(0.5)
    return prefs


def first_run(app, win):
    prefs = interface_prefs(app, win)
    combo = prefs._combos["interface.language"]
    bar, button = prefs._language_bar, prefs._language_restart
    check("1: sin cambio pendiente, aviso oculto", not bar.get_visible())
    combo.set_active_id("es")
    pump(0.3)
    check("1: elegir Español muestra el aviso", bar.get_mapped())
    check("1: texto del aviso", prefs._language_warning.get_text()
          == "Restart required to apply the selected language.",
          prefs._language_warning.get_text())
    check("1: botón Restart now visible", button.get_mapped())
    check("1: elección guardada sola", app.prefs.get("interface.language") == "es")
    shot(prefs, "en-aviso-reinicio")
    combo.set_active_id("en")
    pump(0.3)
    check("1: volver al idioma activo oculta el aviso", not bar.get_visible())
    combo.set_active_id("es")
    pump(0.3)

    # Programa en marcha: el botón pide confirmación; cancelar no cierra nada.
    view = win.tabs.current()
    pidfile = TMP / "sleep.pid"
    view.run_command(f"sh -c 'echo $$ > {pidfile}; exec sleep 600'")
    wait_until(lambda: pidfile.exists() and pidfile.read_text().strip()
               and view.session.is_busy(), 10)
    sleep_pid = int(pidfile.read_text())
    shell_pid = view.session.pid
    asked = []
    dialogs.confirm = lambda *args, **_k: asked.append(args) or False
    button.clicked()
    pump(0.5)
    check("1: con procesos activos se pide confirmación", len(asked) == 1, asked)
    check("1: la confirmación nombra el programa", asked and "sleep" in asked[0][2],
          asked and asked[0][2])
    check("1: cancelar no reinicia", not app.restart_requested)
    check("1: cancelar no cierra la ventana", win.get_visible() and not win._closing)
    check("1: cancelar no interrumpe el programa", alive(sleep_pid))
    check("1: Preferencias sigue abierta", app._prefs_window is prefs)

    MARK.write_text(json.dumps({"pid": os.getpid(), "sleep_pid": sleep_pid,
                                "shell_pid": shell_pid, "checks": checks}))
    dialogs.confirm = lambda *args, **_k: asked.append(args) or True
    button.clicked()
    check("1: aceptar inicia el reinicio", app.restart_requested)
    MARK.write_text(json.dumps({"pid": os.getpid(), "sleep_pid": sleep_pid,
                                "shell_pid": shell_pid, "checks": checks}))


def second_run(app, win):
    first = json.loads(MARK.read_text())
    checks.extend(first["checks"])
    check("2: mismo proceso tras exec", os.getpid() == first["pid"])
    check("2: interfaz en español", app.language == "es", app.language)
    check("2: barra de estado en español", win.statusbar.tabs.get_text() == "1 pestaña",
          win.statusbar.tabs.get_text())
    check("2: el programa anterior terminó", not alive(first["sleep_pid"]))
    check("2: el shell anterior terminó", not alive(first["shell_pid"]))
    check("2: LANGUAGE original conservado para los hijos",
          i18n._ORIGINAL_LANGUAGE == ORIGINAL["LANGUAGE"],
          (i18n._ORIGINAL_LANGUAGE, ORIGINAL["LANGUAGE"]))
    locale = terminal_locale(win.tabs.current(), "segunda")
    check("2: la terminal nueva tiene el entorno regional original",
          locale == expected_locale(), (locale, expected_locale()))
    fds = len(os.listdir("/proc/self/fd"))
    check("2: sin descriptores heredados del proceso anterior", fds < 64, fds)
    prefs = interface_prefs(app, win)
    combo = prefs._combos["interface.language"]
    bar = prefs._language_bar
    check("2: tras reiniciar, aviso oculto", not bar.get_visible())
    combo.set_active_id("en")
    pump(0.3)
    check("2: aviso en español", prefs._language_warning.get_text()
          == "Es necesario reiniciar para aplicar el idioma seleccionado.",
          prefs._language_warning.get_text())
    check("2: botón Reiniciar ahora", prefs._language_restart.get_mapped())
    shot(prefs, "es-aviso-reinicio")
    combo.set_active_id("es")
    pump(0.3)
    check("2: volver al idioma activo oculta el aviso", not bar.get_visible())
    prefs.destroy()
    for window in list(app.get_windows()):
        if hasattr(window, "close_confirmed"):
            window.close_confirmed()


def on_ready():
    app = Gio.Application.get_default()
    win = ready_window(app) if app is not None else None
    if win is None:
        return True                               # todavía arrancando
    try:
        if MARK.exists():
            second_run(app, win)
            RESULT.write_text(json.dumps(checks, ensure_ascii=False))
        else:
            first_run(app, win)
    except Exception:                             # se informa y se cierra todo
        check("excepción", False, traceback.format_exc())
        RESULT.write_text(json.dumps(checks, ensure_ascii=False))
        app.restart_requested = False
        for window in list(app.get_windows()):
            if hasattr(window, "close_confirmed"):
                window.close_confirmed()
            else:
                window.destroy()
    return False


if __name__ == "__main__":
    GLib.timeout_add(200, on_ready)
    sys.exit(application.main(["nexoterminal", "--separate", "-d", str(WORK)]))
