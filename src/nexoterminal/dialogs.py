# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Diálogos modales: confirmaciones, avisos y ayuda de atajos.

Todos usan Cancelar como respuesta predeterminada: pulsar Intro o Esc sin
mirar nunca ejecuta ni borra nada.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from . import keybindings  # noqa: E402
from .i18n import _  # noqa: E402


def _message(parent, title, text, message_type):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                               message_type=message_type,
                               buttons=Gtk.ButtonsType.NONE, text=title)
    if text:
        dialog.format_secondary_text(text)
    return dialog


def confirm(parent, title: str, text: str, accept_label: str) -> bool:
    """Confirmación de una acción con consecuencias (botón destructivo)."""
    dialog = _message(parent, title, text, Gtk.MessageType.WARNING)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(accept_label, Gtk.ResponseType.ACCEPT)
    accept.get_style_context().add_class("destructive-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    response = dialog.run()
    dialog.destroy()
    return response == Gtk.ResponseType.ACCEPT


def ask(parent, title: str, text: str, accept_label: str) -> bool:
    """Pregunta neutra (p. ej. «¿Abrir en una pestaña nueva?»)."""
    dialog = _message(parent, title, text, Gtk.MessageType.QUESTION)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(accept_label, Gtk.ResponseType.ACCEPT)
    accept.get_style_context().add_class("suggested-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    response = dialog.run()
    dialog.destroy()
    return response == Gtk.ResponseType.ACCEPT


def confirm_command(parent, name: str, command: str, where: str) -> bool:
    """Muestra el comando exacto antes de ejecutarlo."""
    dialog = _message(parent, _("Run “{name}”?").format(name=name), where, Gtk.MessageType.QUESTION)
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                        wrap_mode=Gtk.WrapMode.CHAR, left_margin=8, right_margin=8,
                        top_margin=6, bottom_margin=6)
    view.get_buffer().set_text(command)
    frame = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=200,
                               min_content_width=420, hscrollbar_policy=Gtk.PolicyType.NEVER)
    frame.add(view)
    dialog.get_message_area().pack_start(frame, True, True, 0)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(_("Run"), Gtk.ResponseType.ACCEPT)
    accept.get_style_context().add_class("suggested-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    dialog.show_all()
    response = dialog.run()
    dialog.destroy()
    return response == Gtk.ResponseType.ACCEPT


def info(parent, title: str, text: str = "") -> None:
    dialog = _message(parent, title, text, Gtk.MessageType.INFO)
    dialog.add_button(_("OK"), Gtk.ResponseType.OK)
    dialog.run()
    dialog.destroy()


def error(parent, title: str, text: str = "") -> None:
    dialog = _message(parent, title, text, Gtk.MessageType.ERROR)
    dialog.add_button(_("OK"), Gtk.ResponseType.OK)
    dialog.run()
    dialog.destroy()


def choose_restore(parent) -> tuple:
    """Restaurar valores predeterminados: qué restaurar (con confirmación).

    Devuelve ``(preferencias, accesos, favoritos)`` o ``None`` si se cancela.
    """
    dialog = _message(parent, _("Restore the default settings?"),
                      _("This cannot be undone. Nothing is run."),
                      Gtk.MessageType.WARNING)
    box = dialog.get_message_area()
    prefs = Gtk.CheckButton(label=_("Preferences (appearance, terminal, interface and shortcuts)"),
                            active=True)
    launchers = Gtk.CheckButton(label=_("Quick launchers (the examples are restored)"))
    favorites = Gtk.CheckButton(label=_("Favorite folders and favorite commands"))
    for check in (prefs, launchers, favorites):
        box.pack_start(check, False, False, 0)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(_("Restore"), Gtk.ResponseType.ACCEPT)
    accept.get_style_context().add_class("destructive-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    dialog.show_all()
    response = dialog.run()
    result = (prefs.get_active(), launchers.get_active(), favorites.get_active())
    dialog.destroy()
    if response != Gtk.ResponseType.ACCEPT or not any(result):
        return None
    return result


def show_shortcuts(parent, overrides: dict = None) -> None:
    dialog = Gtk.Dialog(title=_("Keyboard Shortcuts"), transient_for=parent, modal=True,
                        use_header_bar=True)
    grid = Gtk.Grid(column_spacing=24, row_spacing=6, margin=16)
    for row, (_action, accels, text) in enumerate(keybindings.effective(overrides)):
        keys = ",  ".join(filter(None, (keybindings.label(a) for a in accels))) or "—"
        grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
        key_label = Gtk.Label(label=keys, xalign=0)
        key_label.get_style_context().add_class("dim-label")
        grid.attach(key_label, 1, row, 1, 1)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                  propagate_natural_height=True, max_content_height=520)
    scroller.add(grid)
    dialog.get_content_area().add(scroller)
    dialog.add_button(_("Close"), Gtk.ResponseType.CLOSE)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def ask_text(parent, title: str, text: str, initial: str = "", max_length: int = 60):
    """Pide un texto breve. Devuelve el texto o None si se cancela."""
    dialog = _message(parent, title, text, Gtk.MessageType.QUESTION)
    entry = Gtk.Entry(text=initial, max_length=max_length, activates_default=True)
    dialog.get_message_area().pack_start(entry, False, False, 0)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    dialog.add_button(_("OK"), Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.ACCEPT)
    entry.show()
    response = dialog.run()
    value = entry.get_text()
    dialog.destroy()
    return value if response == Gtk.ResponseType.ACCEPT else None


def choose_save_file(parent, title: str, suggested: str, folder: str = None):
    """Selector nativo para guardar. Devuelve la ruta o None."""
    chooser = Gtk.FileChooserNative.new(title, parent, Gtk.FileChooserAction.SAVE,
                                        _("Save"), _("Cancel"))
    chooser.set_do_overwrite_confirmation(True)
    chooser.set_current_name(suggested)
    if folder:
        chooser.set_current_folder(folder)
    text_filter = Gtk.FileFilter()
    text_filter.set_name(_("Text (*.txt)"))
    text_filter.add_pattern("*.txt")
    chooser.add_filter(text_filter)
    try:
        if chooser.run() != Gtk.ResponseType.ACCEPT:
            return None
        return chooser.get_filename()
    finally:
        chooser.destroy()
