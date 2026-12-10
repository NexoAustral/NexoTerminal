# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Ventana de preferencias (GTK nativo).

Cada control escribe en ``Preferences`` y el cambio se aplica al instante en
todas las ventanas. La ventana es única por aplicación y se destruye al
cerrarla (los manejadores de señales de los almacenes se desconectan).
"""

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import appearance, dialogs, keybindings, palettes, schemes  # noqa: E402
from .scheme_preview import SchemePreview  # noqa: E402
from . import prompt as prompt_mod  # noqa: E402
from . import favorites as favorites_mod  # noqa: E402
from . import i18n  # noqa: E402
from .i18n import N_, _  # noqa: E402
from .icons import Icon  # noqa: E402
from .launchers import MODE_LABELS, display_description, display_name  # noqa: E402
from .paths import display_path, expand_user_path  # noqa: E402
from .sidebar import TOOL_LABELS  # noqa: E402
from .theme import rgba  # noqa: E402
from .widgets import icon_button, release_on_destroy, steady_combos  # noqa: E402

PAGES = (           # títulos en inglés; se traducen al construir la ventana
    ("appearance", N_("Appearance")),
    ("terminal", N_("Terminal")),
    ("shortcuts", N_("Keyboard Shortcuts")),
    ("interface", N_("Interface")),
    ("completion", N_("Autocompletion")),
    ("prompt", N_("Prompt")),
    ("launchers", N_("Quick launchers")),
    ("favorites", N_("Favorites")),
)


# Claves que cambian los colores mostrados en la sección Colores.
SCHEME_KEYS = ("appearance.color_scheme", "appearance.custom_scheme")


def _hex(color: Gdk.RGBA) -> str:
    return "#{:02x}{:02x}{:02x}".format(round(color.red * 255), round(color.green * 255),
                                        round(color.blue * 255))


class _Page(Gtk.ScrolledWindow):
    """Página con secciones de filas «etiqueta — control»."""

    def __init__(self):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                           margin_top=12, margin_bottom=16, margin_start=18, margin_end=18)
        self.add(self.box)
        self.grid = None
        self.row = 0

    def section(self, title: str) -> None:
        label = Gtk.Label(label=title, xalign=0)
        label.get_style_context().add_class("nexo-prefs-section")
        self.box.pack_start(label, False, False, 4)
        self.grid = Gtk.Grid(column_spacing=16, row_spacing=8, margin_start=12)
        self.box.pack_start(self.grid, False, False, 0)
        self.row = 0

    def add_row(self, text: str, widget: Gtk.Widget, tip: str = None) -> Gtk.Widget:
        label = Gtk.Label(label=text, xalign=0, hexpand=True)
        if tip:
            label.set_tooltip_text(tip)
            widget.set_tooltip_text(tip)
        widget.set_halign(Gtk.Align.END)
        widget.set_valign(Gtk.Align.CENTER)
        self.grid.attach(label, 0, self.row, 1, 1)
        self.grid.attach(widget, 1, self.row, 1, 1)
        self.row += 1
        return widget

    def add_wide(self, widget: Gtk.Widget) -> Gtk.Widget:
        self.grid.attach(widget, 0, self.row, 2, 1)
        self.row += 1
        return widget

    def note(self, text: str) -> Gtk.Label:
        label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=60)
        label.get_style_context().add_class("nexo-dim")
        return self.add_wide(label)


class PreferencesWindow(Gtk.Window):
    def __init__(self, app, parent=None, page: str = None):
        super().__init__(title=_("Preferences"), transient_for=parent, modal=False,
                         destroy_with_parent=False)
        self.app = app
        self.prefs = app.prefs
        self.set_default_size(760, 560)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self._loading = False
        self._handlers = []
        self._rebuild_source = 0

        # La barra de título se muestra explícitamente: la ventana solo hace
        # show_all() de su contenido y, sin esto, GTK la dejaba oculta (ventana
        # sin título ni botón de cierre; corregido en la Etapa 3.1).
        header = Gtk.HeaderBar(show_close_button=True, title=_("Preferences"))
        self.set_titlebar(header)
        header.show_all()

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        sidebar = Gtk.StackSidebar(stack=self.stack)
        sidebar.set_size_request(170, -1)

        footer = Gtk.Box(spacing=6, margin=8)
        for text, callback in ((_("Import…"), self._on_import), (_("Export…"), self._on_export)):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda *_a, cb=callback: cb())
            footer.pack_start(button, False, False, 0)
        close = Gtk.Button(label=_("Close"))
        close.set_tooltip_text(_("Close Preferences (Esc). Changes are already applied."))
        close.connect("clicked", lambda *_: self.destroy())
        footer.pack_end(close, False, False, 0)
        restore = Gtk.Button(label=_("Restore Defaults…"))
        restore.connect("clicked", lambda *_: self._on_restore())
        footer.pack_end(restore, False, False, 0)

        body = Gtk.Box()
        body.pack_start(sidebar, False, False, 0)
        body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.pack_start(body, True, True, 0)
        outer.pack_start(Gtk.Separator(), False, False, 0)
        outer.pack_start(footer, False, False, 0)
        self.add(outer)

        self._build_pages()
        if page:
            self.stack.set_visible_child_name(page)
        self._handlers = [
            (app.launchers, app.launchers.connect("changed", lambda *_: self._fill_launchers())),
            (app.favorites, app.favorites.connect("changed", lambda *_: self._fill_favorites())),
            (app.prefs, app.prefs.connect("changed", self._on_pref_changed)),
        ]
        self.connect("destroy", self._on_destroy)
        self.connect("key-press-event", self._on_key)
        release_on_destroy(self)
        outer.show_all()

    def _on_destroy(self, *_args) -> None:
        for obj, handler in self._handlers:
            if obj.handler_is_connected(handler):
                obj.disconnect(handler)
        self._handlers = []
        if self._rebuild_source:
            GLib.source_remove(self._rebuild_source)
            self._rebuild_source = 0
        self.prefs.flush()

    def _on_key(self, _w, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        return False

    def _on_pref_changed(self, _prefs, key) -> None:
        if key in SCHEME_KEYS:
            # También cuando el cambio viene de esta ventana (selector de esquema).
            self._refresh_scheme_controls()
        # Cambios externos (restaurar, importar): se recargan los controles.
        if not self._loading and key != "shortcuts":
            self._schedule_rebuild()
        elif key == "shortcuts":
            self._fill_shortcuts()

    def _build_pages(self) -> None:
        self._loading = True
        self._combos = {}
        builders = {
            "appearance": self._page_appearance,
            "terminal": self._page_terminal,
            "shortcuts": self._page_shortcuts,
            "interface": self._page_interface,
            "completion": self._page_completion,
            "prompt": self._page_prompt,
            "launchers": self._page_launchers,
            "favorites": self._page_favorites,
        }
        for name, title in PAGES:
            page = builders[name]()
            steady_combos(page)          # un clic abre la lista y la deja abierta
            self.stack.add_titled(page, name, _(title))
        self.stack.show_all()
        self._loading = False

    def _schedule_rebuild(self) -> None:
        """Agrupa varios cambios (importar, restaurar) en una sola reconstrucción."""
        if not self._rebuild_source:
            self._rebuild_source = GLib.idle_add(self._on_rebuild_idle)

    def _on_rebuild_idle(self):
        self._rebuild_source = 0
        self._rebuild_pages()
        return GLib.SOURCE_REMOVE

    def _rebuild_pages(self) -> None:
        current = self.stack.get_visible_child_name()
        for child in self.stack.get_children():
            child.destroy()
        self._build_pages()
        if current:
            self.stack.set_visible_child_name(current)

    # -- utilidades de enlace ----------------------------------------------------
    def _set(self, key, value) -> None:
        if self._loading:
            return
        self._loading = True
        try:
            self.prefs.set(key, value)
        finally:
            self._loading = False

    def _switch(self, key) -> Gtk.Switch:
        switch = Gtk.Switch(active=self.prefs.get(key))
        switch.connect("notify::active", lambda w, _p: self._set(key, w.get_active()))
        return switch

    def _combo(self, key, options) -> Gtk.ComboBoxText:
        combo = Gtk.ComboBoxText()
        self._combos[key] = combo
        for value, text in options:
            combo.append(str(value), text)
        combo.set_active_id(str(self.prefs.get(key)))
        types = {str(v): v for v, _t in options}
        combo.connect("changed", lambda c: self._set(key, types[c.get_active_id()]))
        return combo

    def _color_button(self, color_hex) -> Gtk.ColorButton:
        button = Gtk.ColorButton(use_alpha=False)
        button.set_rgba(rgba(color_hex))
        return button

    # -- Apariencia ----------------------------------------------------------------
    def _page_appearance(self) -> Gtk.Widget:
        page = _Page()
        p = self.prefs
        page.section(_("Theme"))
        page.add_row(_("Interface theme"), self._combo(
            "appearance.theme", (("dark", _("Dark")), ("light", _("Light")),
                                 ("system", _("System")))))

        page.section(_("Text"))
        system_font = p.get("appearance.font") is None
        use_system = Gtk.Switch(active=system_font)
        font_button = Gtk.FontButton(use_font=True, show_size=False)
        font_button.set_level(Gtk.FontChooserLevel.FAMILY | Gtk.FontChooserLevel.STYLE)
        font_button.set_filter_func(lambda family, _face, *_d: family.is_monospace(), None)
        font_button.set_font(p.get("appearance.font") or appearance.system_monospace_font())
        font_button.set_sensitive(not system_font)

        def on_font_set(button):
            desc = Pango.FontDescription.from_string(button.get_font() or "")
            desc.unset_fields(Pango.FontMask.SIZE)
            self._set("appearance.font", desc.to_string() or None)

        def on_use_system(switch, _p):
            font_button.set_sensitive(not switch.get_active())
            if switch.get_active():
                self._set("appearance.font", None)
            else:
                on_font_set(font_button)
        font_button.connect("font-set", on_font_set)
        use_system.connect("notify::active", on_use_system)
        page.add_row(_("Use the system monospace font"), use_system)
        page.add_row(_("Monospace font"), font_button)
        profile = self._combo("appearance.font_profile", (
            ("standard", _("Standard (the font above)")),
            ("cmd", _("Classic CMD (MS-DOS look)"))))
        page.add_row(_("Font profile"), profile)
        family, pixel, source = appearance.cmd_font()
        if pixel:
            page.note(_("Classic CMD uses “{font}” ({source}).").format(font=family, source=source))
        else:
            page.note(_("Classic CMD: no compatible pixel font is installed (PxPlus/Px437 IBM "
                        "VGA, Terminus); “{font}” is used as an approximation. Installing one of "
                        "them in ~/.local/share/fonts enables it with no other changes.").format(
                            font=family))

        current_size = p.get("appearance.font_size")
        if current_size is None:
            desc = Pango.FontDescription.from_string(appearance.system_monospace_font())
            current_size = desc.get_size() / Pango.SCALE or 11
        size = Gtk.SpinButton.new_with_range(6, 48, 0.5)
        size.set_digits(1)
        size.set_value(current_size)
        size.connect("value-changed", lambda s: self._set("appearance.font_size",
                                                          s.get_value()))
        page.add_row(_("Font size"), size)
        page.add_row(_("Show bold text in bright colors"),
                     self._switch("appearance.bold_is_bright"))

        page.section(_("Colors"))
        page.add_row(_("Color scheme"), self._combo(
            "appearance.color_scheme", [(k, _(schemes.LABELS[k])) for k in schemes.IDS]))
        self._scheme_preview = SchemePreview(schemes.effective(p))
        page.add_wide(self._scheme_preview)
        self._scheme_buttons = {}
        for field, label in (("foreground", _("Text color")), ("background", _("Background color")),
                             ("cursor", _("Cursor color"))):
            button = self._color_button(schemes.effective(p)[field])
            button.connect("color-set", self._on_scheme_color, field)
            page.add_row(label, button)
            self._scheme_buttons[field] = button
        page.add_row(_("ANSI colors"), self._palette_grid())
        page.note(_("Changing a color switches to the Custom scheme, which keeps the other "
                    "colors. The scheme does not change the font or the interface theme."))

        page.section(_("Cursor"))
        page.add_row(_("Shape"), self._combo("appearance.cursor_shape", (
            ("block", _("Block")), ("ibeam", _("I-beam")), ("underline", _("Underline")))))
        page.add_row(_("Blinking"), self._combo("appearance.cursor_blink", (
            ("system", _("Follow the system")), ("on", _("On")), ("off", _("Off")))))

        page.section(_("Transparency"))
        available = appearance.translucency_available(self.get_screen())
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 30, 100, 5)
        scale.set_size_request(220, -1)
        scale.set_value(p.get("appearance.opacity"))
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.RIGHT)
        scale.connect("format-value", lambda _s, v: f"{int(v)} %")
        scale.connect("value-changed", lambda s: self._set("appearance.opacity",
                                                           int(round(s.get_value()))))
        scale.set_sensitive(available)
        page.add_row(_("Terminal background opacity"), scale)
        page.note(_("Only the terminal area becomes translucent; the title bar and the "
                    "sidebar stay opaque.") if available else
                  _("Not available: the window manager is not using compositing."))
        return page

    def _palette_grid(self) -> Gtk.Widget:
        grid = Gtk.Grid(column_spacing=4, row_spacing=4, halign=Gtk.Align.END)
        self._palette_buttons = []
        for i, color in enumerate(schemes.effective(self.prefs)["palette"]):
            button = self._color_button(color)
            name = _(palettes.COLOR_NAMES[i % 8])
            text = _("Bright {color}").format(color=name) if i >= 8 else name
            button.set_tooltip_text(f"{text} ({i})")
            button.connect("color-set", self._on_palette_color, i)
            grid.attach(button, i % 8, i // 8, 1, 1)
            self._palette_buttons.append(button)
        return grid

    def _refresh_scheme_controls(self) -> None:
        """Muestra el esquema en uso en sus controles, sin reconstruir la página
        (el selector puede tener su lista abierta)."""
        scheme = schemes.effective(self.prefs)
        for field, button in getattr(self, "_scheme_buttons", {}).items():
            button.set_rgba(rgba(scheme[field]))      # set_rgba no emite «color-set»
        for button, color in zip(getattr(self, "_palette_buttons", []), scheme["palette"]):
            button.set_rgba(rgba(color))
        preview = getattr(self, "_scheme_preview", None)
        if preview is not None:
            preview.set_scheme(scheme)

    def _edit_scheme(self, field, value, index=None) -> None:
        """Cambia un color: se pasa a «Personalizado» conservando los demás."""
        scheme = schemes.effective(self.prefs)
        if index is None:
            if field == "background" and scheme["cursor_foreground"] == scheme["background"]:
                scheme["cursor_foreground"] = value
            scheme[field] = value
        else:
            scheme["palette"][index] = value
        self._loading = True
        try:
            self.prefs.set("appearance.custom_scheme", scheme)
            self.prefs.set("appearance.color_scheme", schemes.CUSTOM)
        finally:
            self._loading = False
        combo = self._find_combo("appearance.color_scheme")
        if combo is not None and combo.get_active_id() != schemes.CUSTOM:
            self._loading = True
            combo.set_active_id(schemes.CUSTOM)
            self._loading = False

    def _on_scheme_color(self, button, field) -> None:
        self._edit_scheme(field, _hex(button.get_rgba()))

    def _on_palette_color(self, button, index) -> None:
        self._edit_scheme("palette", _hex(button.get_rgba()), index)

    def _find_combo(self, key):
        return self._combos.get(key)

    # -- Terminal ------------------------------------------------------------------
    def _page_terminal(self) -> Gtk.Widget:
        page = _Page()
        p = self.prefs
        page.section(_("Startup"))
        page.add_row(_("Initial folder"), self._combo("startup.directory_mode", (
            ("launch", _("Where NexoTerminal is opened from")), ("home", _("Home folder")),
            ("custom", _("Custom"))))).connect("changed", lambda *_: update_dir())
        dir_box = Gtk.Box(spacing=4)
        directory = Gtk.Entry(text=p.get("startup.directory"), width_chars=28,
                              placeholder_text="/proyectos")
        choose = Gtk.Button(label=_("Choose…"))
        dir_box.pack_start(directory, True, True, 0)
        dir_box.pack_start(choose, False, False, 0)
        page.add_row(_("Custom folder"), dir_box)
        status = page.note("")

        def update_dir():
            custom = p.get("startup.directory_mode") == "custom"
            dir_box.set_sensitive(custom)
            text = directory.get_text().strip()
            if custom and text:
                state = favorites_mod.path_status(text)
                status.set_text("" if state == "ok" else
                                _("The folder {status}: the home folder will be used until it "
                                  "is available.").format(
                                      status=_(favorites_mod.STATUS_LABELS[state])))
            else:
                status.set_text("")

        def on_dir_changed(entry):
            self._set("startup.directory", entry.get_text().strip())
            update_dir()

        def on_choose(_b):
            chooser = Gtk.FileChooserNative.new(_("Initial folder"), self,
                                                Gtk.FileChooserAction.SELECT_FOLDER,
                                                _("Choose"), _("Cancel"))
            if chooser.run() == Gtk.ResponseType.ACCEPT and chooser.get_filename():
                directory.set_text(chooser.get_filename())
            chooser.destroy()
        directory.connect("changed", on_dir_changed)
        choose.connect("clicked", on_choose)
        update_dir()

        page.section(_("Scrollback"))
        lines = Gtk.SpinButton.new_with_range(0, 1_000_000, 1000)
        lines.set_value(p.get("terminal.scrollback_lines"))
        lines.connect("value-changed", lambda s: self._set("terminal.scrollback_lines",
                                                           int(s.get_value())))
        unlimited = self._switch("terminal.scrollback_unlimited")
        lines.set_sensitive(not unlimited.get_active())
        unlimited.connect("notify::active", lambda s, _p: lines.set_sensitive(not s.get_active()))
        page.add_row(_("Maximum lines"), lines)
        page.add_row(_("Unlimited"), unlimited,
                     _("VTE stores the scrollback compressed; without a limit it can grow a lot."))

        page.section(_("Tabs"))
        page.add_row(_("Folder for new tabs"), self._combo(
            "tabs.new_tab_directory", (("current", _("The current tab’s folder")),
                                       ("initial", _("The initial folder")),
                                       ("home", _("Home folder")))))
        page.add_row(_("Position of new tabs"), self._combo(
            "tabs.new_tab_position", (("next", _("Next to the current one")), ("end", _("At the end")))))
        page.add_row(_("Confirm before closing sessions with running processes"),
                     self._switch("terminal.confirm_close"))

        page.section(_("Copy and paste"))
        page.add_row(_("Copy on select"), self._switch("clipboard.copy_on_select"))
        page.add_row(_("Paste with the middle button"), self._switch("clipboard.middle_click_paste"),
                     _("Pastes the primary selection (X11 standard)."))

        page.section(_("Other"))
        page.add_row(_("Audible bell"), self._switch("terminal.audible_bell"))
        page.add_row(_("Hide commands that may contain passwords in the history"),
                     self._switch("history.hide_sensitive"))
        return page

    # -- Atajos --------------------------------------------------------------------
    def _page_shortcuts(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        self.shortcut_store = Gtk.ListStore(str, str, str)       # acción, descripción, atajo
        view = Gtk.TreeView(model=self.shortcut_store)
        view.append_column(Gtk.TreeViewColumn(_("Action"), Gtk.CellRendererText(), text=1))
        accel = Gtk.CellRendererAccel(editable=True,
                                      accel_mode=Gtk.CellRendererAccelMode.GTK)
        accel.connect("accel-edited", self._on_accel_edited)
        accel.connect("accel-cleared", self._on_accel_cleared)
        column = Gtk.TreeViewColumn(_("Shortcut"), accel, text=2)
        view.append_column(column)
        self.shortcut_view = view
        scroller = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroller.add(view)
        self.shortcut_message = Gtk.Label(xalign=0, wrap=True)
        self.shortcut_message.get_style_context().add_class("nexo-status-warning")
        help_label = Gtk.Label(
            label=_("Click a shortcut and press the new key combination. Backspace turns it "
                    "off. Keys the terminal needs (Ctrl+C, Ctrl+R, Alt+B…) are not allowed."),
            xalign=0, wrap=True)
        help_label.get_style_context().add_class("nexo-dim")
        buttons = Gtk.Box(spacing=6)
        reset_one = Gtk.Button(label=_("Reset selected"))
        reset_one.connect("clicked", lambda *_: self._reset_shortcut(view))
        reset_all = Gtk.Button(label=_("Reset all"))
        reset_all.connect("clicked", lambda *_: self.prefs.set("shortcuts", {}))
        buttons.pack_start(reset_one, False, False, 0)
        buttons.pack_start(reset_all, False, False, 0)
        for widget in (scroller, help_label, self.shortcut_message, buttons):
            box.pack_start(widget, widget is scroller, widget is scroller, 0)
        self._fill_shortcuts()
        return box

    def _fill_shortcuts(self) -> None:
        if not hasattr(self, "shortcut_store"):
            return
        self.shortcut_store.clear()
        for action, accels, text in keybindings.effective(self.prefs.get("shortcuts")):
            shown = ", ".join(filter(None, (keybindings.label(a) for a in accels))) or _("Disabled")
            self.shortcut_store.append([action, text, shown])

    def _on_accel_edited(self, _cell, path, key, mods, _code) -> None:
        action = self.shortcut_store[path][0]
        accel = Gtk.accelerator_name(key, mods)
        overrides = self.prefs.get("shortcuts")
        table = keybindings.effective(overrides)
        problem = keybindings.check_accel(action, accel, table)
        if problem:
            self.shortcut_message.set_text(problem)
            return
        self.shortcut_message.set_text("")
        overrides[action] = [accel]
        self.prefs.set("shortcuts", overrides)

    def _on_accel_cleared(self, _cell, path) -> None:
        action = self.shortcut_store[path][0]
        overrides = self.prefs.get("shortcuts")
        overrides[action] = []
        self.shortcut_message.set_text("")
        self.prefs.set("shortcuts", overrides)

    def _reset_shortcut(self, view) -> None:
        model, it = view.get_selection().get_selected()
        if it is None:
            return
        overrides = self.prefs.get("shortcuts")
        overrides.pop(model[it][0], None)
        self.prefs.set("shortcuts", overrides)

    # -- Interfaz --------------------------------------------------------------------
    def _page_interface(self) -> Gtk.Widget:
        page = _Page()
        page.section(_("Language"))
        page.add_row(_("Interface language"), self._language_combo())
        page.add_wide(self._language_restart_bar())
        self._language_note = page.note(_(
            "The language is applied when NexoTerminal starts. It only changes the "
            "interface: terminals and their programs keep the system language."))
        self._update_language_note()
        page.section(_("Sidebar"))
        page.add_row(_("Show the sidebar"), self._switch("sidebar.visible"))
        page.add_row(_("Position"), self._combo("sidebar.position", (
            ("left", _("Left")), ("right", _("Right")))))
        page.add_row(_("Icon size"), self._combo("sidebar.icon_size", (
            (16, _("Small")), (20, _("Normal")), (24, _("Large")))))
        page.section(_("Tools"))
        page.note(_("Check the visible tools and sort them with the arrows. "
                    "Settings always stays at the bottom."))
        self.tools_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.tools_list.get_style_context().add_class("frame")
        page.add_wide(self.tools_list)
        self._fill_tools()
        page.section(_("Tabs and window"))
        page.add_row(_("Show tabs with a single session"), self._switch("tabs.always_show"))
        page.add_row(_("Remember size, position and maximized state"),
                     self._switch("window.remember_geometry"))
        page.section(_("Status bar"))
        page.add_row(_("Show the bottom status bar"), self._switch("statusbar.visible"))
        duration = Gtk.SpinButton.new_with_range(1, 15, 1)
        duration.set_value(self.prefs.get("statusbar.duration"))
        duration.connect("value-changed",
                         lambda w: self._set("statusbar.duration", int(w.get_value())))
        page.add_row(_("Message duration (seconds)"), duration)
        return page

    def _language_combo(self) -> Gtk.ComboBoxText:
        """English (predeterminado), los idiomas con catálogo instalado (nombre en
        su propio idioma) e «Idioma del sistema». Un idioma nuevo solo necesita
        su catálogo: la lista se forma con los que hay en ``locale/``."""
        system = i18n.resolve(i18n.SYSTEM)
        options = [(i18n.DEFAULT, _("English (Default)"))]
        options += [(code, i18n.language_name(code)) for code in i18n.available_languages()]
        options.append((i18n.SYSTEM, _("System language ({language})").format(
            language=i18n.language_name(system))))
        current = self.prefs.get("interface.language")
        if current not in {value for value, _text in options}:
            options.insert(1, (current, current))        # idioma sin catálogo instalado
        combo = self._combo("interface.language", options)
        combo.connect("changed", lambda *_args: self._update_language_note())
        return combo

    def _language_restart_bar(self) -> Gtk.Widget:
        """Aviso amarillo y botón verde «Reiniciar ahora», justo bajo el selector.
        Solo se muestran con un cambio de idioma pendiente."""
        bar = Gtk.Box(spacing=8)
        bar.get_style_context().add_class("nexo-language-warning")
        icon = Icon("warning", 16)
        icon.get_style_context().add_class("nexo-language-warning-icon")
        bar.pack_start(icon, False, False, 0)
        self._language_warning = Gtk.Label(
            label=_("Restart required to apply the selected language."),
            xalign=0, wrap=True, hexpand=True)
        bar.pack_start(self._language_warning, True, True, 0)
        button = Gtk.Button()
        button.get_style_context().add_class("nexo-restart-button")
        content = Gtk.Box(spacing=6)
        content.pack_start(Icon("refresh", 16), False, False, 0)
        content.pack_start(Gtk.Label(label=_("Restart now")), False, False, 0)
        button.add(content)
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", lambda *_args: self.app.restart(self))
        bar.pack_end(button, False, False, 0)
        self._language_restart = button
        bar.show_all()
        bar.set_no_show_all(True)        # show_all() de la ventana no lo muestra
        self._language_bar = bar
        return bar

    def _update_language_note(self) -> None:
        """Aviso y botón visibles solo si el idioma elegido no es el activo (la
        elección ya está guardada; volver al idioma activo los oculta)."""
        chosen = i18n.resolve(self.prefs.get("interface.language"))
        self._language_bar.set_visible(chosen != self.app.language)

    # -- Autocompletado ----------------------------------------------------------------
    def _page_completion(self) -> Gtk.Widget:
        page = _Page()
        page.section(_("Suggestions while typing"))
        page.note(_("Only in NexoTerminal Bash sessions and only while the shell shows its "
                    "prompt. Never during passwords, sudo, ssh, editors or other programs. "
                    "Accepting a suggestion types it on the line: it never runs it. Tab is "
                    "still Bash completion."))
        page.add_row(_("Turn on autocompletion"), self._switch("completion.enabled"))
        page.add_row(_("Gray predictive text (→ or End to accept)"),
                     self._switch("completion.inline"))
        page.add_row(_("Match menu (↓ to choose, Enter to insert)"),
                     self._switch("completion.menu"))
        items = Gtk.SpinButton.new_with_range(3, 15, 1)
        items.set_value(self.prefs.get("completion.max_items"))
        items.connect("value-changed",
                      lambda w: self._set("completion.max_items", int(w.get_value())))
        page.add_row(_("Maximum items in the menu"), items)
        page.section(_("Suggestion sources"))
        page.add_row(_("Command history"), self._switch("completion.history"))
        page.add_row(_("Commands, aliases and functions"), self._switch("completion.commands"))
        page.add_row(_("Files and folders"), self._switch("completion.files"))
        page.note(_("History lines that seem to contain passwords or tokens are left out. "
                    "It is a heuristic filter: it cannot guarantee to detect every secret."))
        return page

    # -- Prompt ------------------------------------------------------------------------
    def _page_prompt(self) -> Gtk.Widget:
        page = _Page()
        p = self.prefs
        page.section(_("Prompt of NexoTerminal sessions"))
        page.note(_("Visual change only: it does not change the user, the computer name or "
                    "~/.bashrc. It is applied at once in tabs waiting at the prompt, keeping "
                    "anything half-typed, without running anything. If a program is running, "
                    "it appears at the next prompt; nothing is ever interrupted."))
        profile = Gtk.ComboBoxText()
        for key in prompt_mod.PROFILES:
            profile.append(key, _(prompt_mod.PROFILE_LABELS[key]))
        profile.set_active_id(p.get("prompt.profile"))
        page.add_row(_("Profile"), profile)

        self.prompt_preview = Gtk.Label(xalign=0, selectable=False)
        self.prompt_preview.get_style_context().add_class("nexo-prompt-preview")
        page.add_wide(self.prompt_preview)
        self.prompt_error = Gtk.Label(xalign=0, wrap=True)
        self.prompt_error.get_style_context().add_class("nexo-status-warning")
        page.add_wide(self.prompt_error)

        page.section(_("Custom"))
        fields = {}
        fields["show_user"] = page.add_row(_("Show the user"), Gtk.Switch())
        fields["user_text"] = page.add_row(_("Displayed user name"),
                                           Gtk.Entry(placeholder_text=_("(real name)"),
                                                     max_length=prompt_mod.MAX_TEXT))
        fields["show_host"] = page.add_row(_("Show the computer"), Gtk.Switch())
        fields["host_text"] = page.add_row(_("Displayed computer name"),
                                           Gtk.Entry(placeholder_text=_("(real name)"),
                                                     max_length=prompt_mod.MAX_TEXT))
        path = Gtk.ComboBoxText()
        for key in prompt_mod.PATH_STYLES:
            path.append(key, _(prompt_mod.PATH_LABELS[key]))
        fields["path_style"] = page.add_row(_("Path"), path)
        symbol = Gtk.ComboBoxText.new_with_entry()
        for value in prompt_mod.SYMBOLS:
            symbol.append(value, value)
        symbol.get_child().set_max_length(prompt_mod.MAX_SYMBOL)
        symbol.get_child().set_width_chars(4)
        fields["symbol"] = page.add_row(_("Final symbol"), symbol)
        fields["two_lines"] = page.add_row(_("Two-line prompt"), Gtk.Switch())
        for name, label in (("color_user", _("User color")), ("color_host", _("Computer color")),
                            ("color_path", _("Path color")),
                            ("color_symbol", _("Symbol color"))):
            fields[name] = page.add_row(label, Gtk.ColorButton(use_alpha=False))
        restore = Gtk.Button(label=_("Restore the original prompt"))
        restore.connect("clicked", lambda *_: self._set_prompt_profile("original"))
        page.add_wide(restore)
        self._prompt_fields = fields
        self._prompt_combo = profile

        def load(spec):
            previous, self._loading = self._loading, True
            try:
                spec = spec or prompt_mod.PromptSpec()
                fields["show_user"].set_active(spec.show_user)
                fields["show_host"].set_active(spec.show_host)
                fields["user_text"].set_text(spec.user_text)
                fields["host_text"].set_text(spec.host_text)
                fields["path_style"].set_active_id(spec.path_style)
                fields["symbol"].get_child().set_text(spec.symbol)
                fields["two_lines"].set_active(spec.two_lines)
                for name in ("color_user", "color_host", "color_path", "color_symbol"):
                    fields[name].set_rgba(rgba(getattr(spec, name)))
            finally:
                self._loading = previous
        self._load_prompt_fields = load

        def custom_changed(*_args):
            if self._loading:
                return
            values = {
                "prompt.show_user": fields["show_user"].get_active(),
                "prompt.show_host": fields["show_host"].get_active(),
                "prompt.user_text": fields["user_text"].get_text(),
                "prompt.host_text": fields["host_text"].get_text(),
                "prompt.path_style": fields["path_style"].get_active_id() or "short",
                "prompt.symbol": fields["symbol"].get_child().get_text(),
                "prompt.two_lines": fields["two_lines"].get_active(),
            }
            for name in ("color_user", "color_host", "color_path", "color_symbol"):
                values[f"prompt.{name}"] = _hex(fields[name].get_rgba())
            for key, value in values.items():
                try:
                    if key in ("prompt.user_text", "prompt.host_text"):
                        prompt_mod.validate_text(value)
                    elif key == "prompt.symbol":
                        prompt_mod.validate_symbol(value)
                except prompt_mod.PromptError as exc:
                    self.prompt_error.set_text(str(exc))
                    return
            self.prompt_error.set_text("")
            for key, value in values.items():
                self._set(key, value)
            self._set_prompt_profile("custom", reload=False)

        for name, widget in fields.items():
            if isinstance(widget, Gtk.Switch):
                widget.connect("notify::active", custom_changed)
            elif isinstance(widget, Gtk.Entry):
                widget.connect("changed", custom_changed)
            elif isinstance(widget, Gtk.ColorButton):
                widget.connect("color-set", custom_changed)
            elif name == "symbol":
                widget.connect("changed", custom_changed)
            else:
                widget.connect("changed", custom_changed)
        profile.connect("changed", lambda c: None if self._loading
                        else self._set_prompt_profile(c.get_active_id()))
        load(prompt_mod.spec_from_prefs(p) or prompt_mod.preset_spec("linux", p))
        self._update_prompt_preview()
        return page

    def _set_prompt_profile(self, name: str, reload: bool = True) -> None:
        self._set("prompt.profile", name)
        if self._prompt_combo.get_active_id() != name:
            previous, self._loading = self._loading, True
            self._prompt_combo.set_active_id(name)
            self._loading = previous
        if reload and name in prompt_mod.PRESETS:
            self._load_prompt_fields(prompt_mod.preset_spec(name, self.prefs))
        self._update_prompt_preview()

    def _update_prompt_preview(self) -> None:
        spec = prompt_mod.spec_from_prefs(self.prefs)
        if spec is None:
            self.prompt_preview.set_markup(
                "<i>" + GLib.markup_escape_text(_("User’s original prompt (defined by ~/.bashrc)"))
                + "</i>")
            return
        lines = []
        for line in prompt_mod.preview(spec):
            parts = []
            for text, color in line:
                escaped = GLib.markup_escape_text(text)
                parts.append(f'<span foreground="{color}">{escaped}</span>' if color
                             else f'<span foreground="#d7dae0">{escaped}</span>')
            lines.append("".join(parts))
        self.prompt_preview.set_markup("\n".join(lines) + '<span foreground="#d7dae0">ls</span>')

    def _fill_tools(self) -> None:
        for child in self.tools_list.get_children():
            child.destroy()
        tools = self.prefs.get("sidebar.tools")
        icons = {"new-tab": "terminal", "clear": "eraser", "copy": "copy", "paste": "paste",
                 "find": "search", "history": "history", "projects": "folder",
                 "launchers": "add"}
        for index, tool in enumerate(tools):
            row = Gtk.Box(spacing=10, margin=4, margin_start=8)
            check = Gtk.CheckButton(active=tool["visible"])
            check.connect("toggled", self._on_tool_visible, tool["id"])
            row.pack_start(check, False, False, 0)
            row.pack_start(Icon(icons[tool["id"]], 18), False, False, 0)
            row.pack_start(Gtk.Label(label=_(TOOL_LABELS[tool["id"]]), xalign=0), True, True, 0)
            up = icon_button("go-up", _("Move up"), size=16, small=True)
            down = icon_button("go-down", _("Move down"), size=16, small=True)
            up.set_sensitive(index > 0)
            down.set_sensitive(index < len(tools) - 1)
            up.connect("clicked", lambda *_a, i=index: self._move_tool(i, -1))
            down.connect("clicked", lambda *_a, i=index: self._move_tool(i, 1))
            row.pack_end(down, False, False, 0)
            row.pack_end(up, False, False, 0)
            self.tools_list.add(row)
        self.tools_list.show_all()

    def _on_tool_visible(self, check, tool_id) -> None:
        tools = self.prefs.get("sidebar.tools")
        for tool in tools:
            if tool["id"] == tool_id:
                tool["visible"] = check.get_active()
        self._set("sidebar.tools", tools)

    def _move_tool(self, index, delta) -> None:
        tools = self.prefs.get("sidebar.tools")
        j = index + delta
        if 0 <= j < len(tools):
            tools.insert(j, tools.pop(index))
            self._set("sidebar.tools", tools)
            self._fill_tools()

    # -- Accesos rápidos -----------------------------------------------------------
    def _page_launchers(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        note = Gtk.Label(label=_("Launchers are inserted without running unless you choose "
                                 "another mode. Nothing runs when NexoTerminal starts or when "
                                 "importing."),
                         xalign=0, wrap=True)
        note.get_style_context().add_class("nexo-dim")
        self.launcher_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.launcher_list.connect("row-activated",
                                   lambda _l, row: self.app.edit_launcher_dialog(self, row.ident))
        scroller = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroller.add(self.launcher_list)
        buttons = Gtk.Box(spacing=6)
        new = Gtk.Button(label=_("New Launcher…"))
        new.get_style_context().add_class("suggested-action")
        new.connect("clicked", lambda *_: self.app.edit_launcher_dialog(self, None))
        examples = Gtk.Button(label=_("Restore Examples…"))
        examples.connect("clicked", lambda *_: self._restore_examples())
        buttons.pack_start(new, False, False, 0)
        buttons.pack_end(examples, False, False, 0)
        box.pack_start(note, False, False, 0)
        box.pack_start(scroller, True, True, 0)
        box.pack_start(buttons, False, False, 0)
        self._fill_launchers()
        return box

    def _fill_launchers(self) -> None:
        if not hasattr(self, "launcher_list"):
            return
        for child in self.launcher_list.get_children():
            child.destroy()
        items = self.app.launchers.items()
        for index, item in enumerate(items):
            row = Gtk.ListBoxRow()
            row.ident = item.id
            hbox = Gtk.Box(spacing=10, margin=6)
            hbox.pack_start(Icon(item.icon, 18), False, False, 0)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            title = display_name(item) + (_("  · sidebar") if item.pinned else "")
            texts.pack_start(Gtk.Label(label=title, xalign=0), False, False, 0)
            detail = Gtk.Label(label=f"{_(MODE_LABELS[item.mode])} — {item.command or item.directory}",
                               xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=50)
            detail.get_style_context().add_class("nexo-dim")
            texts.pack_start(detail, False, False, 0)
            hbox.pack_start(texts, True, True, 0)
            specs = (
                ("edit", _("Edit"), lambda *_a, i=item.id: self.app.edit_launcher_dialog(self, i),
                 True),
                ("copy", _("Duplicate"), lambda *_a, i=item.id: self.app.launchers.duplicate(i), True),
                ("go-up", _("Move up"), lambda *_a, i=item.id: self.app.launchers.move(i, -1),
                 index > 0),
                ("go-down", _("Move down"), lambda *_a, i=item.id: self.app.launchers.move(i, 1),
                 index < len(items) - 1),
                ("trash", _("Delete"), lambda *_a, it=item: self._delete_launcher(it), True),
            )
            for icon, tip, callback, sensitive in specs:
                button = icon_button(icon, tip, size=16, small=True)
                button.set_sensitive(sensitive)
                button.connect("clicked", callback)
                hbox.pack_start(button, False, False, 0)
            row.add(hbox)
            row.set_tooltip_text(display_description(item) or None)
            self.launcher_list.add(row)
        if not items:
            empty = Gtk.Label(label=_("No quick launchers."), margin=12)
            empty.get_style_context().add_class("nexo-dim")
            self.launcher_list.add(empty)
        self.launcher_list.show_all()

    def _delete_launcher(self, item) -> None:
        if dialogs.confirm(self, _("Delete “{name}”?").format(name=display_name(item)),
                           _("The quick launcher will be deleted."), _("Delete")):
            self.app.launchers.remove(item.id)

    def _restore_examples(self) -> None:
        if dialogs.confirm(self, _("Restore the example launchers?"),
                           _("All current quick launchers will be replaced with the examples."),
                           _("Restore")):
            self.app.launchers.restore_examples()

    # -- Favoritos -----------------------------------------------------------------
    def _page_favorites(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        note = Gtk.Label(label=_("Paths are saved as typed (symbolic links such as /proyectos "
                                 "are kept). Folders are never created."),
                         xalign=0, wrap=True)
        note.get_style_context().add_class("nexo-dim")
        self.favorite_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        scroller = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroller.add(self.favorite_list)
        buttons = Gtk.Box(spacing=6)
        add = Gtk.Button(label=_("Add Folder…"))
        add.get_style_context().add_class("suggested-action")
        add.connect("clicked", lambda *_: self.app.add_favorite_dialog(self))
        buttons.pack_start(add, False, False, 0)
        box.pack_start(note, False, False, 0)
        box.pack_start(scroller, True, True, 0)
        box.pack_start(buttons, False, False, 0)
        self._fill_favorites()
        return box

    def _fill_favorites(self) -> None:
        if not hasattr(self, "favorite_list"):
            return
        for child in self.favorite_list.get_children():
            child.destroy()
        dirs = self.app.favorites.directories()
        for index, fav in enumerate(dirs):
            status = favorites_mod.path_status(fav.path)
            hbox = Gtk.Box(spacing=10, margin=6)
            hbox.pack_start(Icon(fav.icon, 18), False, False, 0)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.pack_start(Gtk.Label(label=favorites_mod.display_name(fav), xalign=0), False, False, 0)
            path = Gtk.Label(label=fav.path if fav.path.startswith("~")
                             else display_path(fav.path), xalign=0,
                             ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=50)
            path.get_style_context().add_class("nexo-dim")
            texts.pack_start(path, False, False, 0)
            if status != "ok":
                warn = Gtk.Label(label=_(favorites_mod.STATUS_LABELS[status]), xalign=0)
                warn.get_style_context().add_class("nexo-status-warning")
                texts.pack_start(warn, False, False, 0)
            hbox.pack_start(texts, True, True, 0)
            specs = (
                ("edit", _("Edit name and path"),
                 lambda *_a, i=index: self.app.edit_favorite_dialog(self, i), True),
                ("go-up", _("Move up"), lambda *_a, i=index: self.app.favorites.move_directory(i, -1),
                 index > 0),
                ("go-down", _("Move down"), lambda *_a, i=index: self.app.favorites.move_directory(i, 1),
                 index < len(dirs) - 1),
                ("trash", _("Delete"), lambda *_a, i=index, f=fav: self._delete_favorite(i, f),
                 True),
            )
            for icon, tip, callback, sensitive in specs:
                button = icon_button(icon, tip, size=16, small=True)
                button.set_sensitive(sensitive)
                button.connect("clicked", callback)
                hbox.pack_start(button, False, False, 0)
            hbox.set_tooltip_text(expand_user_path(fav.path))
            self.favorite_list.add(hbox)
        if not dirs:
            empty = Gtk.Label(label=_("No favorite folders."), margin=12)
            empty.get_style_context().add_class("nexo-dim")
            self.favorite_list.add(empty)
        self.favorite_list.show_all()

    def _delete_favorite(self, index, fav) -> None:
        if dialogs.confirm(self, _("Remove “{name}” from favorites?").format(
                               name=favorites_mod.display_name(fav)),
                           _("The folder is not changed; it is only removed from the list."),
                           _("Remove")):
            self.app.favorites.remove_directory(index)

    # -- pie: importar, exportar, restaurar ----------------------------------------
    def _on_export(self) -> None:
        self.app.export_dialog(self)

    def _on_import(self) -> None:
        self.app.import_dialog(self)

    def _on_restore(self) -> None:
        self.app.restore_defaults_dialog(self)
