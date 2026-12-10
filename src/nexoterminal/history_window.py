# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Ventana del historial de comandos (independiente de la superficie de trabajo).

Nada se ejecuta desde aquí: «Insertar» escribe el comando en la pestaña
actual sin pulsar Intro, con las mismas protecciones que los accesos rápidos.
"""

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GObject, Gtk, Pango  # noqa: E402

from . import history  # noqa: E402
from .paths import display_path  # noqa: E402
from .widgets import release_on_destroy  # noqa: E402
from .i18n import _, ngettext  # noqa: E402

COL_COMMAND, COL_STAR, COL_FAVORITE = range(3)


class HistoryWindow(Gtk.Window):
    __gsignals__ = {
        "insert-command": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, parent, favorites_store, hide_sensitive: bool = True, shell: str = None):
        super().__init__(title=_("Command History"), transient_for=parent,
                         destroy_with_parent=True, modal=False)
        self.set_default_size(640, 460)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self._favorites = favorites_store
        self._only_favorites = False

        header = Gtk.HeaderBar(show_close_button=True, title=_("Command History"))
        self.set_titlebar(header)
        switch = Gtk.StackSwitcher()
        self._mode = Gtk.Stack()
        self._mode.add_titled(Gtk.Box(), "all", _("All"))
        self._mode.add_titled(Gtk.Box(), "favorites", _("Favorites"))
        switch.set_stack(self._mode)
        self._mode.connect("notify::visible-child-name", self._on_mode_changed)
        header.pack_start(switch)
        header.show_all()          # sin esto quedaba oculta (Etapa 3.1)

        self.search = Gtk.SearchEntry(placeholder_text=_("Search history"), hexpand=True)
        self.search.connect("search-changed", lambda *_: self._filter.refilter())
        self.search.connect("activate", lambda *_: self._insert_selected())

        entries, path, hidden, error = history.load(hide_sensitive=hide_sensitive, shell=shell)
        self.entries, self.source, self.hidden, self.error = entries, path, hidden, error
        self.store = Gtk.ListStore(str, str, bool)
        self._fill()
        self._filter = self.store.filter_new()
        self._filter.set_visible_func(self._visible)

        self.view = Gtk.TreeView(model=self._filter, headers_visible=False,
                                 enable_search=False, activate_on_single_click=False)
        self.view.connect("row-activated", lambda *_: self._insert_selected())
        star = Gtk.CellRendererText(xalign=0.5)
        self.view.append_column(Gtk.TreeViewColumn("", star, text=COL_STAR))
        cell = Gtk.CellRendererText(family="monospace", ellipsize=Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn(_("Command"), cell, text=COL_COMMAND)
        column.set_expand(True)
        self.view.append_column(column)
        self.view.set_tooltip_column(COL_COMMAND)
        self.view.get_selection().connect("changed", self._update_buttons)
        scroller = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroller.add(self.view)

        self.copy_button = Gtk.Button(label=_("Copy"))
        self.copy_button.connect("clicked", lambda *_: self._copy_selected())
        self.favorite_button = Gtk.Button(label=_("Mark as favorite"))
        self.favorite_button.connect("clicked", lambda *_: self._toggle_favorite())
        self.insert_button = Gtk.Button(label=_("Insert"))
        self.insert_button.set_tooltip_text(_("Types the command in the current tab "
                                            "without running it (Enter)"))
        self.insert_button.get_style_context().add_class("suggested-action")
        self.insert_button.connect("clicked", lambda *_: self._insert_selected())
        buttons = Gtk.Box(spacing=6)
        buttons.pack_start(self.favorite_button, False, False, 0)
        buttons.pack_end(self.insert_button, False, False, 0)
        buttons.pack_end(self.copy_button, False, False, 0)

        self.info = Gtk.Label(xalign=0, wrap=True)
        self.info.get_style_context().add_class("nexo-dim")
        self.info.set_text(self._info_text())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        box.pack_start(self.search, False, False, 0)
        box.pack_start(scroller, True, True, 0)
        box.pack_start(buttons, False, False, 0)
        box.pack_start(self.info, False, False, 0)
        self.add(box)
        self.connect("key-press-event", self._on_key)
        release_on_destroy(self)
        self._update_buttons()
        box.show_all()
        self.search.grab_focus()

    # -- datos ---------------------------------------------------------------
    def _fill(self) -> None:
        self.store.clear()
        favorites = self._favorites.commands()
        favorite_set = set(favorites)
        # Primero los favoritos que ya no están en el archivo de historial.
        for command in favorites:
            if command not in self.entries:
                self.store.append([command, "★", True])
        for command in self.entries:
            fav = command in favorite_set
            self.store.append([command, "★" if fav else "", fav])

    def _info_text(self) -> str:
        if self.error:
            text = self.error
        else:
            count = len(self.entries)
            text = ngettext("{n} command from {file}", "{n} commands from {file}",
                            count).format(n=count, file=display_path(str(self.source)))
            if self.hidden:
                text += ngettext(" · {n} hidden because it seems to contain passwords or keys",
                                 " · {n} hidden because they seem to contain passwords or keys",
                                 self.hidden).format(n=self.hidden)
        return text + _(". Bash saves the history when each session closes: commands from "
                        "open tabs will appear once those tabs are closed.")

    def _visible(self, model, it, _data) -> bool:
        if self._only_favorites and not model[it][COL_FAVORITE]:
            return False
        query = self.search.get_text().strip()
        return not query or history.matches(model[it][COL_COMMAND], query)

    def _on_mode_changed(self, stack, _pspec) -> None:
        self._only_favorites = stack.get_visible_child_name() == "favorites"
        self._filter.refilter()

    def selected(self):
        model, it = self.view.get_selection().get_selected()
        return (model, it) if it is not None else (None, None)

    def selected_command(self) -> str:
        model, it = self.selected()
        return model[it][COL_COMMAND] if it is not None else ""

    def _update_buttons(self, *_args) -> None:
        model, it = self.selected()
        has = it is not None
        for button in (self.copy_button, self.insert_button, self.favorite_button):
            button.set_sensitive(has)
        self.favorite_button.set_label(_("Remove from favorites") if has and model[it][COL_FAVORITE]
                                       else _("Mark as favorite"))

    # -- acciones ------------------------------------------------------------
    def _copy_selected(self) -> None:
        command = self.selected_command()
        if command:
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(command, -1)
            clipboard.store()

    def _toggle_favorite(self) -> None:
        model, it = self.selected()
        if it is None:
            return
        child = model.convert_iter_to_child_iter(it)
        command = self.store[child][COL_COMMAND]
        state = self._favorites.toggle_command(command)
        self.store[child][COL_FAVORITE] = state
        self.store[child][COL_STAR] = "★" if state else ""
        self._filter.refilter()
        self._update_buttons()

    def _insert_selected(self) -> None:
        command = self.selected_command()
        if not command:
            model = self._filter
            first = model.get_iter_first()
            if first is None:
                return
            command = model[first][COL_COMMAND]
        self.emit("insert-command", command)

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_Up) and self.search.has_focus():
            self.view.grab_focus()
            return False
        return False
