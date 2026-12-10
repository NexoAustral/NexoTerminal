# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Ventana «Acerca de NexoTerminal» (1.0.0).

Usa el diálogo nativo de GTK (``Gtk.AboutDialog``): icono, nombre, versión,
descripción, aviso de independencia, copyright, sitio web, créditos (con la
tipografía PxPlus IBM EGA 8x14 de VileR) y el botón «Licencia», que muestra el
texto completo de la GPL-3.0 y de la CC BY-SA 4.0 leído de los archivos que
acompañan al programa. Se crea al abrirla y se destruye al cerrarla.

Los enlaces se abren con el navegador predeterminado solo cuando el usuario los
pulsa, con el idioma original del sistema (no el de la interfaz).
"""

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, VERSION, i18n, paths  # noqa: E402
from .i18n import _  # noqa: E402
from .widgets import release_on_destroy  # noqa: E402

WEBSITE = "https://nexoaustral.tech"
REPOSITORY = "https://github.com/NexoAustral/NexoTerminal"
FONT_NAME = "PxPlus IBM EGA 8x14"
FONT_AUTHOR = "VileR"
FONT_PROJECT = "The Ultimate Oldschool PC Font Pack"
FONT_SITE = "https://int10h.org/oldschool-pc-fonts/"
FONT_README = "https://int10h.org/oldschool-pc-fonts/readme/"
FONT_LICENSE = "CC BY-SA 4.0"
FONT_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
COPYRIGHT = "© 2026 NexoAustral"

# Texto completo de las licencias: el del programa (código fuente o paquete) y el
# de la fuente, que viaja junto a ella sin modificar.
GPL_FILES = (paths.PROJECT_DIR / "LICENSE", Path("/usr/share/common-licenses/GPL-3"))
FONT_LICENSE_FILE = paths.ASSETS_DIR / "fonts" / "pxplus-ibm-ega-8x14" / "LICENSE.TXT"
ALLOWED_SCHEMES = ("https", "http")


def _read_first(candidates) -> str:
    for path in candidates:
        try:
            return Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def description() -> str:
    return _("A native, lightweight terminal emulator for Linux.")


def independence_notice() -> str:
    return _("NexoTerminal is an independent project. It is not affiliated with, sponsored "
             "or endorsed by IBM or by VileR.")


def credit_sections() -> list:
    """Secciones de la página «Créditos»: (título, [entradas]).

    Una entrada «Texto https://…» se muestra como «Texto» enlazado."""
    return [
        (_("Source code"), [f"GitHub {REPOSITORY}"]),
        (_("Classic CMD font"), [
            f"{FONT_NAME} — {FONT_AUTHOR} {FONT_SITE}",
            f"{FONT_PROJECT} {FONT_README}",
            _("License: {license}").format(license=FONT_LICENSE) + f" {FONT_LICENSE_URL}",
            _("Historical origin: IBM EGA character set (1984)"),
        ]),
    ]


def license_text() -> str:
    """Avisos (traducidos) seguidos de los textos completos (originales, en inglés)."""
    gpl = _read_first(GPL_FILES)
    font = _read_first((FONT_LICENSE_FILE,))
    parts = [
        _("NexoTerminal is free software: you can redistribute it and/or modify it under "
          "the terms of the GNU General Public License, version 3 only (GPL-3.0-only). "
          "It comes with absolutely no warranty."),
        _("The bundled font {font} is not covered by the GPL. It is an independent work "
          "by {author} ({project}, {site}), distributed unmodified under the Creative "
          "Commons Attribution-ShareAlike 4.0 International license ({license}).").format(
            font=FONT_NAME, author=FONT_AUTHOR, project=FONT_PROJECT, site=FONT_SITE,
            license=FONT_LICENSE),
        _("Its glyphs reproduce the character set of the IBM Enhanced Graphics Adapter "
          "(EGA, 1984). The license granted by {author} covers the adaptation; the legal "
          "status of the original IBM designs may differ between countries and has not "
          "been established. IBM has not authorized, sponsored or endorsed NexoTerminal.").format(
            author=FONT_AUTHOR),
        independence_notice(),
        "",
        "=" * 72,
        "GNU General Public License, version 3 — NexoTerminal",
        "=" * 72,
        gpl.strip() or _("The license text was not found. See {url}").format(
            url="https://www.gnu.org/licenses/gpl-3.0.html"),
        "",
        "=" * 72,
        f"Creative Commons Attribution-ShareAlike 4.0 International — {FONT_NAME}",
        "=" * 72,
        font.strip() or _("The license text was not found. See {url}").format(
            url=FONT_LICENSE_URL + "legalcode"),
    ]
    return "\n\n".join(parts[:4]) + "\n" + "\n".join(parts[4:]) + "\n"


def open_link(parent, uri: str) -> bool:
    """Abre un enlace con el navegador predeterminado (idioma original del sistema)."""
    if GLib.Uri.peek_scheme(uri) not in ALLOWED_SCHEMES:
        return True
    context = parent.get_display().get_app_launch_context() if parent else Gio.AppLaunchContext()
    original = i18n.child_environment().get("LANGUAGE")
    if original is None:
        context.unsetenv("LANGUAGE")
    else:
        context.setenv("LANGUAGE", original)
    try:
        Gio.AppInfo.launch_default_for_uri(uri, context)
    except GLib.Error:
        pass
    return True


def build(parent=None) -> Gtk.AboutDialog:
    dialog = Gtk.AboutDialog(transient_for=parent, modal=True, destroy_with_parent=True)
    dialog.get_style_context().add_class("nexo-about")
    theme = Gtk.IconTheme.get_default()
    dialog.set_logo_icon_name(APP_ID if theme.has_icon(APP_ID) else "utilities-terminal")
    dialog.set_program_name(APP_NAME)
    dialog.set_version(VERSION)
    dialog.set_comments(description() + "\n\n" + independence_notice())
    dialog.set_copyright(COPYRIGHT)
    dialog.set_license_type(Gtk.License.CUSTOM)
    dialog.set_license(license_text())
    dialog.set_wrap_license(True)
    dialog.set_website(WEBSITE)
    dialog.set_website_label("nexoaustral.tech")
    dialog.set_authors([f"NexoAustral {WEBSITE}"])
    # msgid estándar de GTK: cada catálogo pone aquí a quien lo tradujo.
    translators = _("translator-credits")
    if translators != "translator-credits":
        dialog.set_translator_credits(translators)
    for title, people in credit_sections():
        dialog.add_credit_section(title, people)
    dialog.connect("activate-link", lambda d, uri: open_link(d, uri))
    dialog.connect("response", lambda d, _r: d.destroy())
    release_on_destroy(dialog)
    return dialog
