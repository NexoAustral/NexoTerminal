# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Formulario para crear o editar un acceso rápido."""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from . import favorites as favorites_mod  # noqa: E402
from . import launchers  # noqa: E402
from .i18n import NC_, N_, _, pgettext  # noqa: E402
from .icons import Icon  # noqa: E402
from .widgets import release_on_destroy, steady_combo  # noqa: E402

ICON_LABELS = {      # en inglés; se traducen al mostrarlos (icon_label)
    "terminal": N_("Terminal"), "folder": N_("Folder"), "home": N_("Home folder"), "git": "Git",
    "sparkle": N_("Assistant"), "code": N_("Code"), "eraser": N_("Clear"), "refresh": N_("Update"),
    "activity": N_("Activity"), "package": N_("Package"), "server": N_("Server"), "play": N_("Run"),
    "bolt": N_("Quick"), "star": N_("Favorite"), "search": N_("Find"), "history": N_("History"),
    "settings": NC_("launcher icon", "Settings"),
}


def icon_label(name: str) -> str:
    if name not in ICON_LABELS:
        return name
    return pgettext("launcher icon", ICON_LABELS[name]) if name == "settings"         else _(ICON_LABELS[name])


class LauncherEditor(Gtk.Dialog):
    def __init__(self, parent, launcher: launchers.Launcher = None):
        is_new = launcher is None
        super().__init__(title=_("New Quick Launcher") if is_new else _("Edit Quick Launcher"),
                         transient_for=parent, modal=True, use_header_bar=True)
        self.set_default_size(520, -1)
        self._original = launcher or launchers.Launcher(name="")
        self._icon = self._original.icon
        self.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        self.save_button = self.add_button(_("Save"), Gtk.ResponseType.ACCEPT)
        # Guardar un formulario no ejecuta nada: es la respuesta predeterminada.
        self.set_default_response(Gtk.ResponseType.ACCEPT)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin=16)
        row = 0

        def attach(label, widget, expand=True):
            nonlocal row
            lab = Gtk.Label(label=label, xalign=1, yalign=0.5 if expand else 0.0)
            lab.get_style_context().add_class("dim-label")
            grid.attach(lab, 0, row, 1, 1)
            widget.set_hexpand(True)
            grid.attach(widget, 1, row, 1, 1)
            row += 1
            return widget

        self.name = attach(_("Name"), Gtk.Entry(text=launchers.display_name(self._original),
                                               max_length=launchers.MAX_NAME,
                                               activates_default=False))
        self.description = attach(_("Description"), Gtk.Entry(
            text=launchers.display_description(self._original), max_length=launchers.MAX_DESCRIPTION,
            placeholder_text=_("Optional")))

        self.icon_button = Gtk.MenuButton()
        self.icon_image = Icon(self._icon, 18)
        icon_box = Gtk.Box(spacing=8)
        icon_box.pack_start(self.icon_image, False, False, 0)
        self.icon_name = Gtk.Label(label=icon_label(self._icon), xalign=0)
        icon_box.pack_start(self.icon_name, False, False, 0)
        self.icon_button.add(icon_box)
        self._icons_popover = self._icon_popover()
        self.icon_button.set_popover(self._icons_popover)
        # El selector de iconos no es hijo del diálogo: se destruye con él.
        self.connect("destroy", lambda *_: self._icons_popover.destroy())
        release_on_destroy(self)
        self.icon_button.set_halign(Gtk.Align.START)
        holder = Gtk.Box()
        holder.pack_start(self.icon_button, False, False, 0)
        attach(_("Icon"), holder)

        self.command_view = Gtk.TextView(monospace=True, wrap_mode=Gtk.WrapMode.CHAR,
                                         accepts_tab=False, left_margin=6, right_margin=6,
                                         top_margin=4, bottom_margin=4)
        self.command_view.get_buffer().set_text(self._original.command)
        frame = Gtk.ScrolledWindow(min_content_height=64, max_content_height=160,
                                   propagate_natural_height=True,
                                   hscrollbar_policy=Gtk.PolicyType.NEVER,
                                   shadow_type=Gtk.ShadowType.IN)
        frame.add(self.command_view)
        attach(_("Command"), frame, expand=False)

        dir_box = Gtk.Box(spacing=4)
        self.directory = Gtk.Entry(text=self._original.directory,
                                   placeholder_text=_("Optional (e.g. /proyectos or ~/work)"))
        choose = Gtk.Button(label=_("Choose…"))
        choose.connect("clicked", self._on_choose_directory)
        dir_box.pack_start(self.directory, True, True, 0)
        dir_box.pack_start(choose, False, False, 0)
        attach(_("Directory"), dir_box)

        self.mode = Gtk.ComboBoxText()
        steady_combo(self.mode)
        for mode in launchers.MODES:
            self.mode.append(mode, _(launchers.MODE_LABELS[mode]))
        self.mode.set_active_id(self._original.mode)
        attach(_("Mode"), self.mode)
        self.mode_help = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        self.mode_help.get_style_context().add_class("dim-label")
        grid.attach(self.mode_help, 1, row, 1, 1)
        row += 1

        self.confirm = Gtk.CheckButton(label=_("Ask for confirmation before running"),
                                       active=self._original.confirm)
        grid.attach(self.confirm, 1, row, 1, 1)
        row += 1
        self.pinned = Gtk.CheckButton(label=_("Show in the sidebar"),
                                      active=self._original.pinned)
        grid.attach(self.pinned, 1, row, 1, 1)
        row += 1
        self.message = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        self.message.get_style_context().add_class("nexo-status-warning")
        grid.attach(self.message, 1, row, 1, 1)

        self.get_content_area().add(grid)
        for widget in (self.name, self.directory):
            widget.connect("changed", self._validate)
        self.command_view.get_buffer().connect("changed", self._validate)
        self.mode.connect("changed", self._validate)
        grid.show_all()
        self._validate()

    # -- icono -------------------------------------------------------------
    def _icon_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        flow = Gtk.FlowBox(max_children_per_line=6, min_children_per_line=6,
                           selection_mode=Gtk.SelectionMode.NONE, margin=6,
                           column_spacing=2, row_spacing=2)
        for name in launchers.ICONS:
            button = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
            button.add(Icon(name, 20))
            button.set_tooltip_text(icon_label(name))
            button.connect("clicked", self._on_icon_chosen, name, popover)
            flow.add(button)
        flow.show_all()
        popover.add(flow)
        return popover

    def _on_icon_chosen(self, _button, name, popover):
        self._icon = name
        self.icon_image.set_icon(name)
        self.icon_name.set_text(icon_label(name))
        popover.popdown()

    def _on_choose_directory(self, _button):
        chooser = Gtk.FileChooserNative.new(_("Choose working folder"), self,
                                            Gtk.FileChooserAction.SELECT_FOLDER,
                                            _("Choose"), _("Cancel"))
        if chooser.run() == Gtk.ResponseType.ACCEPT and chooser.get_filename():
            self.directory.set_text(chooser.get_filename())
        chooser.destroy()

    # -- validación --------------------------------------------------------
    def command_text(self) -> str:
        buf = self.command_view.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)

    def values(self) -> dict:
        return {
            "id": self._original.id,
            "name": self.name.get_text(),
            "description": self.description.get_text(),
            "icon": self._icon,
            "command": self.command_text(),
            "directory": self.directory.get_text(),
            "mode": self.mode.get_active_id() or "insert",
            "confirm": self.confirm.get_active(),
            "pinned": self.pinned.get_active(),
        }

    def _validate(self, *_args) -> bool:
        mode = self.mode.get_active_id() or "insert"
        self.mode_help.set_text(_(launchers.MODE_HELP[mode]))
        self.confirm.set_sensitive(mode in ("run", "new-tab-run"))
        try:
            launchers.validate(self.values())
            error = ""
        except ValueError as exc:
            error = str(exc)
        warning = ""
        directory = self.directory.get_text().strip()
        if not error and directory:
            status = favorites_mod.path_status(directory)
            if status != "ok":
                warning = _("Warning: the folder {status}. It will not be created; it is "
                            "checked when the launcher is used.").format(
                                status=_(favorites_mod.STATUS_LABELS[status]))
        self.message.set_text(error or warning)
        self.save_button.set_sensitive(not error)
        return not error

    def result(self) -> launchers.Launcher:
        """Acceso validado (lanza ValueError si no es válido)."""
        return launchers.validate(self.values())


def edit_launcher(parent, launcher=None):
    """Muestra el formulario. Devuelve el acceso validado o None si se cancela."""
    dialog = LauncherEditor(parent, launcher)
    try:
        while True:
            if dialog.run() != Gtk.ResponseType.ACCEPT:
                return None
            if dialog._validate():
                return dialog.result()
    finally:
        dialog.destroy()
