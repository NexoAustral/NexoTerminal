# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""1.0.0 — ventana «Acerca de NexoTerminal» de extremo a extremo.

Lo lanza ``test_about.py`` dentro de un servidor X privado (Xephyr), una vez por
fase (``NEXO_ACERCA_FASE``):

- ``en`` / ``es``: código fuente, interfaz en inglés o en español;
- ``paquete``: el código de un ``.deb`` extraído (``NEXO_ACERCA_SRC``) con una
  configuración nueva (instalación limpia): inglés, nada escrito al iniciar y
  licencias leídas de los archivos del paquete.

Comprueba la entrada del menú Configuración, la acción ``win.about``, el
contenido (icono, nombre, versión, descripción, copyright, sitio web,
créditos con VileR y enlaces, licencias completas, aviso de independencia),
los enlaces (solo se abren al pulsarlos, con el idioma original), el cierre y
que la ventana principal no cambia. El resultado va a
``NEXO_ACERCA_DIR/resultado-FASE.json``. Nunca usa la configuración real.
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHASE = os.environ["NEXO_ACERCA_FASE"]
SRC = os.environ.get("NEXO_ACERCA_SRC") or str(ROOT / "src")
sys.path.insert(0, SRC)

TMP = Path(os.environ["NEXO_ACERCA_DIR"]) / PHASE
TMP.mkdir(parents=True, exist_ok=True)
SHOTS = os.environ.get("NEXO_ACERCA_SHOTS", "")
for name, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                  ("XDG_RUNTIME_DIR", "run"), ("XDG_CACHE_HOME", "cache")):
    os.environ[name] = str(TMP / sub)
    os.makedirs(os.environ[name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(TMP / "bash_history")
os.environ.pop("LANGUAGE", None)
if PHASE == "es":
    os.environ["NEXOTERMINAL_LANGUAGE"] = "es"
else:
    os.environ.pop("NEXOTERMINAL_LANGUAGE", None)
ORIGINAL_LANGUAGE = os.environ.get("LANGUAGE")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from nexoterminal import VERSION, about, i18n  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402

checks = []


def check(name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})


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


def descendants(widget):
    """Todos los widgets, también los internos del diálogo y las páginas ocultas."""
    found = [widget]
    if isinstance(widget, Gtk.Container):
        children = []
        widget.forall(lambda child, *_: children.append(child), None)
        for child in children:
            found.extend(descendants(child))
    return found


def label_texts(widget):
    out = []
    for w in descendants(widget):
        if isinstance(w, Gtk.Label):
            out.append(w.get_label() or "")
    return out


def shot(widget, name):
    if not SHOTS:
        return
    pump(0.5)
    win = widget.get_window()
    pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
    pb.savev(str(Path(SHOTS) / f"{PHASE}-{name}.png"), "png", [], [])


def run():
    lang = "es" if PHASE == "es" else "en"
    sanitize_environment()
    app = NexoTerminalApplication(unique=False)
    app.register(None)
    app.hold()
    check("idioma activo", app.language == lang, app.language)
    win = app.open_window(str(TMP))
    win.present()
    pump(1.5)
    if PHASE == "paquete":
        written = [str(p) for p in Path(os.environ["XDG_CONFIG_HOME"]).rglob("*") if p.is_file()]
        check("instalación limpia: nada escrito al iniciar", not written, written)
        check("licencia del paquete", str(about.GPL_FILES[0]).startswith(str(Path(SRC).parent)),
              about.GPL_FILES[0])

    sidebar_before = sorted(win.sidebar.buttons)
    # Menú Configuración: la entrada nueva, en el idioma de la interfaz.
    win.open_popover("settings")
    pump(0.5)
    popover = win.settings_popover
    entries = {w.get_property("text"): w.get_action_name()
               for w in descendants(popover) if isinstance(w, Gtk.ModelButton)}
    title = i18n._("About NexoTerminal")
    check("entrada en el menú Configuración", entries.get(title) == "win.about", entries)
    check("título traducido", title == ("Acerca de NexoTerminal" if lang == "es"
                                         else "About NexoTerminal"), title)
    shot(win, "menu")
    popover.popdown()
    pump(0.3)

    # Enlaces: se registran en lugar de abrir el navegador.
    opened = []
    real_launch = Gio.AppInfo.launch_default_for_uri

    def fake_launch(uri, context):
        env = context.get_environment() or []
        opened.append((uri, [e for e in env if e.startswith("LANGUAGE=")]))
        return True

    Gio.AppInfo.launch_default_for_uri = fake_launch
    try:
        win.activate_action("about", None)
        check("se abre con la acción win.about",
              wait_until(lambda: app._about_dialog is not None
                         and app._about_dialog.get_mapped()), app._about_dialog)
        dialog = app._about_dialog
        check("diálogo nativo de GTK", isinstance(dialog, Gtk.AboutDialog), type(dialog))
        check("transitorio de la ventana principal", dialog.get_transient_for() is win)
        check("modal", dialog.get_modal())
        icon_info = Gtk.IconTheme.get_default().lookup_icon("tech.nexoaustral.NexoTerminal",
                                                            128, 0)
        icon_file = icon_info.get_filename() if icon_info else None
        check("icono oficial", dialog.get_logo_icon_name() == "tech.nexoaustral.NexoTerminal",
              f"{dialog.get_logo_icon_name()} — archivo: {icon_file} — "
              f"XDG_DATA_DIRS={os.environ.get('XDG_DATA_DIRS')}")
        if PHASE == "paquete":
            # El del paquete extraído, no una copia instalada en el sistema.
            check("icono oficial del paquete", (icon_file or "").startswith(
                os.environ["NEXO_ACERCA_RAIZ"]), icon_file)
        check("nombre", dialog.get_program_name() == "NexoTerminal")
        check("versión dinámica", dialog.get_version() == VERSION, dialog.get_version())
        comments = dialog.get_comments()
        check("descripción", about.description() in comments, comments)
        check("aviso de independencia (IBM y VileR)",
              "IBM" in comments and "VileR" in comments and about.independence_notice()
              in comments, comments)
        check("copyright NexoAustral", dialog.get_copyright() == "© 2026 NexoAustral")
        check("sitio web", dialog.get_website() == "https://nexoaustral.tech")
        check("licencia personalizada", dialog.get_license_type() == Gtk.License.CUSTOM)
        if lang == "es":
            check("descripción en español", "Un emulador de terminal" in comments, comments)
            check("independencia en español", "proyecto independiente" in comments, comments)
        else:
            check("descripción en inglés", "A native, lightweight terminal" in comments)
        # Una sola ventana: abrirla otra vez la trae al frente.
        check("una sola instancia", app.show_about(win) is dialog)
        shot(dialog, "acerca")

        # Botones nativos «Créditos» y «Licencia»: GTK rellena cada página al abrirla.
        toggles = [w for w in descendants(dialog) if isinstance(w, Gtk.ToggleButton)]

        def toggle(names):
            return next((t for t in toggles if t.get_label() and
                         t.get_label().replace("_", "") in names), None)

        credits_btn = toggle(("Credits", "Créditos"))
        lic_btn = toggle(("License", "Licencia"))
        check("botón de créditos", credits_btn is not None, [t.get_label() for t in toggles])
        check("botón de licencia", lic_btn is not None, [t.get_label() for t in toggles])

        joined = ""
        if credits_btn is not None:
            credits_btn.set_active(True)
            pump(0.6)
            joined = "\n".join(label_texts(dialog))
            shot(dialog, "acerca-creditos")
            credits_btn.set_active(False)
            pump(0.3)
        for expected in ("VileR", "PxPlus IBM EGA 8x14", "The Ultimate Oldschool PC Font Pack",
                         "https://int10h.org/oldschool-pc-fonts/",
                         "https://int10h.org/oldschool-pc-fonts/readme/",
                         "https://creativecommons.org/licenses/by-sa/4.0/",
                         "https://github.com/NexoAustral/NexoTerminal",
                         i18n._("Classic CMD font"), i18n._("Source code"),
                         i18n._("Historical origin: IBM EGA character set (1984)")):
            check(f"créditos: {expected}", expected in joined)
        check("créditos: licencia de la fuente",
              i18n._("License: {license}").format(license="CC BY-SA 4.0") in joined)

        full = ""
        if lic_btn is not None:
            lic_btn.set_active(True)
            pump(0.6)
            buffers = [w.get_buffer() for w in descendants(dialog)
                       if isinstance(w, Gtk.TextView)]
            full = "\n".join(b.get_text(b.get_start_iter(), b.get_end_iter(), False)
                             for b in buffers)
            shot(dialog, "acerca-licencia")
            lic_btn.set_active(False)
            pump(0.3)
        check("GPL-3.0 completa", "GNU GENERAL PUBLIC LICENSE" in full
              and "END OF TERMS AND CONDITIONS" in full, len(full))
        check("CC BY-SA 4.0 completa", "Attribution-ShareAlike 4.0 International Public License"
              in full and "Creative Commons may be contacted" in full, len(full))
        check("aviso de procedencia en la licencia",
              "IBM" in full and "1984" in full and "VileR" in full)
        if lang == "es":
            check("avisos de licencia en español", "no está cubierta por la GPL" in full)

        # Enlaces: el sitio se abre con el idioma original; otros esquemas, nunca.
        handled = dialog.emit("activate-link", "https://nexoaustral.tech")
        check("enlace al sitio", handled and opened and opened[-1][0] ==
              "https://nexoaustral.tech", opened)
        expected_env = [] if ORIGINAL_LANGUAGE is None else [f"LANGUAGE={ORIGINAL_LANGUAGE}"]
        check("enlace con el idioma original", opened and opened[-1][1] == expected_env, opened)
        count = len(opened)
        dialog.emit("activate-link", "file:///etc/passwd")
        dialog.emit("activate-link", "javascript:alert(1)")
        check("solo http/https", len(opened) == count, opened)
        dialog.emit("activate-link", "https://int10h.org/oldschool-pc-fonts/")
        check("enlace al autor de la fuente",
              opened[-1][0] == "https://int10h.org/oldschool-pc-fonts/", opened)
        check("nada se abre sin pulsar", count == 1, opened)

        # Cerrar (botón nativo «Cerrar»): se destruye y se libera.
        dialog.response(Gtk.ResponseType.DELETE_EVENT)
        check("se cierra", wait_until(lambda: app._about_dialog is None), app._about_dialog)
    finally:
        Gio.AppInfo.launch_default_for_uri = real_launch

    check("ventana principal sin cambios", sorted(win.sidebar.buttons) == sidebar_before,
          (sidebar_before, sorted(win.sidebar.buttons)))
    check("sin icono nuevo en la barra lateral", "about" not in win.sidebar.buttons)
    win.do_delete_event(None)
    pump(1.0)
    app.release()


try:
    run()
except Exception:  # noqa: BLE001
    check("sin excepciones", False, traceback.format_exc())
(Path(os.environ["NEXO_ACERCA_DIR"]) / f"resultado-{PHASE}.json").write_text(
    json.dumps(checks, ensure_ascii=False, indent=1))
