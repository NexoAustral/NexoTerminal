# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Menús emergentes compactos de la barra lateral.

Se crean al abrirlos (con los datos y el estado de las rutas de ese momento)
y la barra lateral los destruye al cerrarse.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GObject, Gtk, Pango  # noqa: E402

from . import favorites as favorites_mod  # noqa: E402
from .icons import Icon  # noqa: E402
from .keybindings import tooltip  # noqa: E402
from . import launchers as launchers_mod  # noqa: E402
from .launchers import MODE_LABELS  # noqa: E402
from .paths import display_path  # noqa: E402
from .widgets import icon_button, release_on_destroy  # noqa: E402
from .i18n import N_, _  # noqa: E402

MAX_LIST_HEIGHT = 380


def _popover_box(popover: Gtk.Popover, title: str) -> Gtk.Box:
    popover.get_style_context().add_class("nexo-popover")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                  margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
    heading = Gtk.Label(label=title, xalign=0)
    heading.get_style_context().add_class("nexo-popover-title")
    box.pack_start(heading, False, False, 0)
    popover.add(box)
    return box


def _dim_label(text: str, css: str = "nexo-popover-dim") -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=36)
    label.get_style_context().add_class(css)
    return label


def _scrolled(child) -> Gtk.ScrolledWindow:
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                  propagate_natural_height=True,
                                  max_content_height=MAX_LIST_HEIGHT)
    scroller.add(child)
    return scroller


def _footer(*buttons) -> Gtk.Box:
    box = Gtk.Box(spacing=4, margin_top=4)
    box.get_style_context().add_class("nexo-popover-footer")
    for button in buttons:
        box.pack_start(button, True, True, 0)
    return box


class _ActionPopover(Gtk.Popover):
    """Cierra el menú antes de emitir: los diálogos no quedan bajo él."""

    def __init__(self):
        super().__init__()
        release_on_destroy(self)

    def _emit_and_close(self, signal, *args):
        self.popdown()
        self.emit(signal, *args)


class ProjectsPopover(_ActionPopover):
    """Directorios favoritos: abrir en pestaña nueva, ir a ellos o insertar ``cd``."""

    __gsignals__ = {
        "open-directory": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "navigate": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "insert-cd": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "add-folder": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "manage": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, directories):
        super().__init__()
        box = _popover_box(self, _("Projects"))
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.connect("row-activated", self._on_row_activated)
        for fav in directories:
            self.listbox.add(self._row(fav, favorites_mod.path_status(fav.path)))
        if directories:
            box.pack_start(_scrolled(self.listbox), False, False, 0)
            box.pack_start(_dim_label(_("Click: open in a new tab.")), False, False, 2)
        else:
            box.pack_start(_dim_label(_("No favorite folders.")), False, False, 4)
        add = Gtk.Button(label=_("Add Folder…"))
        add.connect("clicked", lambda *_: self._emit_and_close("add-folder"))
        manage = Gtk.Button(label=_("Manage…"))
        manage.connect("clicked", lambda *_: self._emit_and_close("manage"))
        box.pack_start(_footer(add, manage), False, False, 0)
        box.show_all()

    def _row(self, fav, status) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.path = fav.expanded
        row.status = status
        hbox = Gtk.Box(spacing=10, margin_top=4, margin_bottom=4, margin_start=6, margin_end=2)
        hbox.pack_start(Icon(fav.icon, 18), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.pack_start(Gtk.Label(label=favorites_mod.display_name(fav), xalign=0), False, False, 0)
        path_label = _dim_label(display_path(fav.expanded))
        path_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        texts.pack_start(path_label, False, False, 0)
        if status != "ok":
            texts.pack_start(_dim_label(_(favorites_mod.STATUS_LABELS[status]),
                                        "nexo-status-warning"), False, False, 0)
        hbox.pack_start(texts, True, True, 0)
        if status == "ok":
            go = icon_button("go-into", _("Go to this folder in the current tab "
                               "(only if the shell is waiting for a command)"), size=16, small=True)
            go.connect("clicked", lambda *_: self._emit_and_close("navigate", fav.expanded))
            insert = icon_button("insert", _("Type “cd” in the current tab (without running it)"),
                                 size=16, small=True)
            insert.connect("clicked", lambda *_: self._emit_and_close("insert-cd", fav.expanded))
            hbox.pack_end(insert, False, False, 0)
            hbox.pack_end(go, False, False, 0)
        row.add(hbox)
        row.set_activatable(status == "ok")
        row.set_tooltip_text(fav.path if status == "ok"
                             else f"{fav.path}: {_(favorites_mod.STATUS_LABELS[status])}")
        return row

    def _on_row_activated(self, _listbox, row):
        if row.status == "ok":
            self._emit_and_close("open-directory", row.path)


MODE_SHORT = {
    "insert": N_("Inserts without running"),
    "run": N_("Runs here"),
    "new-tab-run": N_("Runs in a new tab"),
    "new-tab-dir": N_("Opens a new tab"),
}


class LaunchersPopover(_ActionPopover):
    """Accesos rápidos: activar, editar, crear y administrar."""

    __gsignals__ = {
        "activate-launcher": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "edit-launcher": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "new-launcher": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "manage": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, items):
        super().__init__()
        box = _popover_box(self, _("Quick launchers"))
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.connect("row-activated",
                             lambda _l, row: self._emit_and_close("activate-launcher", row.ident))
        for item in items:
            self.listbox.add(self._row(item))
        if items:
            box.pack_start(_scrolled(self.listbox), False, False, 0)
        else:
            box.pack_start(_dim_label(_("No quick launchers yet.")), False, False, 4)
        new = Gtk.Button(label=_("New Launcher…"))
        new.set_tooltip_text(tooltip(_("Create a quick launcher"), "win.new-launcher"))
        new.connect("clicked", lambda *_: self._emit_and_close("new-launcher"))
        manage = Gtk.Button(label=_("Manage…"))
        manage.connect("clicked", lambda *_: self._emit_and_close("manage"))
        box.pack_start(_footer(new, manage), False, False, 0)
        box.show_all()

    def _row(self, item) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.ident = item.id
        hbox = Gtk.Box(spacing=10, margin_top=4, margin_bottom=4, margin_start=6, margin_end=2)
        hbox.pack_start(Icon(item.icon, 18), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        name = Gtk.Label(label=launchers_mod.display_name(item), xalign=0, ellipsize=Pango.EllipsizeMode.END,
                         max_width_chars=30)
        texts.pack_start(name, False, False, 0)
        texts.pack_start(_dim_label(_(MODE_SHORT[item.mode])), False, False, 0)
        hbox.pack_start(texts, True, True, 0)
        edit = icon_button("edit", _("Edit"), size=16, small=True)
        edit.connect("clicked", lambda *_: self._emit_and_close("edit-launcher", item.id))
        hbox.pack_end(edit, False, False, 0)
        row.add(hbox)
        description = launchers_mod.display_description(item)
        tip = [description] if description else []
        if item.command:
            tip.append(item.command)
        tip.append(_(MODE_LABELS[item.mode]) + (_(" · with confirmation") if item.confirm else ""))
        row.set_tooltip_text("\n".join(tip))
        return row


class SettingsPopover(Gtk.Popover):
    """Ajustes rápidos: zoom, barra lateral, preferencias, atajos y «Acerca de»."""

    def __init__(self, zoom: float = 1.0):
        super().__init__()
        box = _popover_box(self, _("Settings"))

        zoom_row = Gtk.Box(spacing=4)
        zoom_row.pack_start(Gtk.Label(label=_("Text size"), xalign=0), True, True, 0)
        zoom_row.pack_start(icon_button("remove", _("Smaller  (Ctrl+−)"), "win.zoom-out",
                                        size=16, small=True), False, False, 0)
        self.zoom_label = Gtk.Button(label="100 %", action_name="win.zoom-reset",
                                     relief=Gtk.ReliefStyle.NONE)
        self.zoom_label.set_tooltip_text(_("Normal size  (Ctrl+0)"))
        zoom_row.pack_start(self.zoom_label, False, False, 0)
        zoom_row.pack_start(icon_button("add", _("Larger  (Ctrl++)"), "win.zoom-in",
                                        size=16, small=True), False, False, 0)
        box.pack_start(zoom_row, False, False, 0)

        entries = (
            (_("Sidebar  (Ctrl+Shift+B)"), "win.toggle-sidebar"),
            (_("Preferences…  (Ctrl+,)"), "win.preferences"),
            (_("Keyboard Shortcuts"), "win.show-shortcuts"),
            (_("About NexoTerminal"), "win.about"),
        )
        for text, action in entries:
            box.pack_start(Gtk.ModelButton(text=text, action_name=action), False, False, 0)
        self.set_zoom(zoom)
        box.show_all()

    def set_zoom(self, scale: float) -> None:
        self.zoom_label.set_label(f"{round(scale * 100)} %")
