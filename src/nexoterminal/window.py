# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Ventana principal: barra de título, barra lateral, pestañas y acciones."""

import os
import shlex

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_NAME, appearance, dialogs, i18n, prompt as prompt_mod, readiness  # noqa: E402
from .i18n import _  # noqa: E402
from . import statusbar as status  # noqa: E402
from . import favorites as favorites_mod  # noqa: E402
from .geometry import Geometry  # noqa: E402
from . import keybindings  # noqa: E402
from .keybindings import tooltip  # noqa: E402
from .launchers import compose, display_name  # noqa: E402
from .paths import display_path, expand_user_path  # noqa: E402
from .popovers import LaunchersPopover, ProjectsPopover, SettingsPopover  # noqa: E402
from .search import SearchBar  # noqa: E402
from .session import user_shell  # noqa: E402
from .sidebar import Sidebar  # noqa: E402
from .tabs import TabManager  # noqa: E402
from .terminal_view import ClearResult, TerminalView  # noqa: E402
from .widgets import Toast, icon_button  # noqa: E402

ZOOM_STEPS = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5, 1.7, 2.0, 2.5, 3.0]
HOME = os.path.expanduser("~")


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app, working_directory: str):
        super().__init__(application=app, title=APP_NAME)
        self.app = app
        self.prefs = app.prefs
        self._initial_directory = working_directory
        self._zoom = 1.0
        self._closing = False
        self._pending_close = set()   # vistas cerradas esperando la salida del shell
        self._fullscreen = False
        self._maximized = False
        self._history_window = None
        self._floating_popover = None
        self.settings_popover = None
        self._ready_announced = False

        self.get_style_context().add_class("nexo-window")
        visual = self.get_screen().get_rgba_visual()
        if visual is not None and self.get_screen().is_composited():
            self.set_visual(visual)      # necesario para la transparencia opcional
        self._restore_geometry()
        self.connect("window-state-event", self._on_window_state)
        self.connect("key-press-event", self._on_key_press)
        self.connect("configure-event", self._on_configure)

        self._build_actions()
        self._build_ui()
        self.apply_style(app.style)
        self.new_tab(working_directory)

    # ================================================================ UI
    def _build_ui(self) -> None:
        header = Gtk.HeaderBar(show_close_button=True, title=APP_NAME)
        header.get_style_context().add_class("nexo-headerbar")
        toggle = icon_button("sidebar", tooltip(_("Show or hide the sidebar"),
                                                "win.toggle-sidebar"),
                             action="win.toggle-sidebar", size=18, cls=Gtk.ToggleButton)
        header.pack_start(toggle)
        self.set_titlebar(header)
        self.header = header
        self._header_toggle = toggle

        p = self.prefs
        self.sidebar = Sidebar(self._make_popover, p.get("sidebar.position"),
                               p.get("sidebar.icon_size"), p.get("sidebar.tools"),
                               self._pinned_launchers())
        self.sidebar.set_reveal_child(p.get("sidebar.visible"))
        self.sidebar.connect("launcher-activated", lambda _s, ident: self.activate_launcher(ident))
        self.sidebar.connect("popover-closed", lambda *_: self._focus_current())

        self.tabs = TabManager()
        self.tabs.set_always_show(p.get("tabs.always_show"))
        self.tabs.connect("close-requested", lambda _t, view: self.close_tab(view))
        self.tabs.connect("rename-requested", lambda _t, view: self.rename_tab(view))
        self.tabs.connect("switched", self._on_tab_switched)

        self.search = SearchBar()
        self.search.connect("changed", self._on_search_changed)
        self.search.connect("next", lambda *_: self._find(forward=True))
        self.search.connect("previous", lambda *_: self._find(forward=False))
        self.search.connect("closed", self._on_search_closed)

        self.toast = Toast()

        overlay = Gtk.Overlay()
        overlay.add(self.tabs.notebook)
        overlay.add_overlay(self.search)
        overlay.add_overlay(self.toast)

        # Barra de pestañas encima de la salida; la búsqueda y los avisos flotan
        # solo sobre la salida.
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.pack_start(self.tabs.bar, False, False, 0)
        content.pack_start(overlay, True, True, 0)

        self._main = Gtk.Box()
        self._main.pack_start(self.sidebar, False, False, 0)
        self._main.pack_start(content, True, True, 0)
        self._place_sidebar(p.get("sidebar.position"))
        self.statusbar = status.StatusBar(p.get("statusbar.duration"))
        self.statusbar.set_no_show_all(True)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.pack_start(self._main, True, True, 0)
        outer.pack_start(self.statusbar, False, False, 0)
        self.add(outer)
        outer.show_all()
        self.statusbar.show_all()
        self.statusbar.set_visible(p.get("statusbar.visible"))
        header.show_all()
        self.sidebar.connect("notify::reveal-child", self._sync_sidebar_state)

    def _place_sidebar(self, position: str) -> None:
        self._main.reorder_child(self.sidebar, 0 if position == "left" else 1)

    def _pinned_launchers(self) -> list:
        return [item for item in self.app.launchers.items() if item.pinned]

    def refresh_sidebar(self) -> None:
        """Reconstruye la barra lateral tras cambiar preferencias o accesos fijados."""
        p = self.prefs
        position = p.get("sidebar.position")
        self.sidebar.rebuild(p.get("sidebar.tools"), self._pinned_launchers(),
                             p.get("sidebar.icon_size"), position)
        self._place_sidebar(position)

    # ============================================================ preferencias
    def apply_style(self, style) -> None:
        self._style = style
        context = self.get_style_context()
        if style.translucent:
            context.add_class("nexo-translucent")
        else:
            context.remove_class("nexo-translucent")
        for view in self.tabs.views():
            view.apply_style(style)

    def apply_preference(self, key: str) -> None:
        """Aplica al instante un cambio de preferencia que afecta a la ventana."""
        p = self.prefs
        if key.startswith("sidebar.") and key != "sidebar.visible":
            self.refresh_sidebar()
        elif key == "sidebar.visible":
            self.sidebar.set_reveal_child(p.get("sidebar.visible"))
        elif key == "tabs.always_show":
            self.tabs.set_always_show(p.get("tabs.always_show"))
        elif key.startswith("clipboard."):
            for view in self.tabs.views():
                self._configure_view(view)
        elif key == "shortcuts":
            self.refresh_sidebar()        # las ayudas emergentes muestran los atajos
        elif key == "statusbar.visible":
            self.statusbar.set_visible(p.get("statusbar.visible"))
            self._update_status_info()
        elif key == "statusbar.duration":
            self.statusbar.duration = p.get("statusbar.duration")
        elif key.startswith("completion."):
            for view in self.tabs.views():
                if view.suggestions is not None:
                    view.suggestions.clear()
                    view.suggestions.refresh()

    def _configure_view(self, view) -> None:
        view.set_clipboard_options(self.prefs.get("clipboard.copy_on_select"),
                                   self.prefs.get("clipboard.middle_click_paste"))

    # ====================================================== barra de estado
    def notify(self, message: str, detail: str = "") -> None:
        """Mensaje breve en la barra de estado (si está visible)."""
        if self.statusbar.get_visible() and not self._closing:
            self.statusbar.show_message(message, detail)

    def _update_status_info(self, *_args) -> None:
        if self._closing:
            return
        view = self.tabs.current()
        busy = view.busy_known() if view is not None else None
        self.statusbar.set_info(os.path.basename(user_shell()), self.tabs.count(), busy)

    # =========================================================== acciones
    def _build_actions(self) -> None:
        simple = {
            "new-tab": lambda: self.new_tab(),
            "new-window": self.new_window,
            "close-tab": lambda: self.close_tab(self.tabs.current()),
            "close-window": self.close,
            "copy": self.copy,
            "paste": self.paste,
            "find": self.open_search,
            "find-next": lambda: self._find(forward=True),
            "find-previous": lambda: self._find(forward=False),
            "clear": self.clear_screen,
            "clear-scrollback": self.clear_scrollback,
            "next-tab": lambda: self.tabs.cycle(1),
            "previous-tab": lambda: self.tabs.cycle(-1),
            "move-tab-right": lambda: self.tabs.move_current(1),
            "move-tab-left": lambda: self.tabs.move_current(-1),
            "zoom-in": lambda: self._zoom_step(1),
            "zoom-out": lambda: self._zoom_step(-1),
            "zoom-reset": lambda: self._set_zoom(1.0),
            "fullscreen": self._toggle_fullscreen,
            "show-shortcuts": lambda: dialogs.show_shortcuts(self, self.prefs.get("shortcuts")),
            "preferences": lambda: self.app.show_preferences(self),
            "about": lambda: self.app.show_about(self),
            "history": self.show_history,
            "projects": lambda: self.open_popover("projects"),
            "launchers": lambda: self.open_popover("launchers"),
            "new-launcher": lambda: self.app.edit_launcher_dialog(self, None),
            "duplicate-tab": self.duplicate_tab,
            "rename-tab": lambda: self.rename_tab(self.tabs.current()),
            "save-output": self.save_output,
            "open-folder": self.open_folder,
        }
        for name, callback in simple.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, cb=callback: cb())
            self.add_action(action)

        switch = Gio.SimpleAction.new("switch-tab", GLib.VariantType.new("i"))
        switch.connect("activate", lambda _a, param: self.tabs.select(param.get_int32() - 1))
        self.add_action(switch)

        launcher = Gio.SimpleAction.new("run-launcher", GLib.VariantType.new("s"))
        launcher.connect("activate", lambda _a, param: self.activate_launcher(param.get_string()))
        self.add_action(launcher)

        visible = self.prefs.get("sidebar.visible")
        sidebar = Gio.SimpleAction.new_stateful("toggle-sidebar", None,
                                                GLib.Variant.new_boolean(visible))
        sidebar.connect("activate", self._on_toggle_sidebar)
        self.add_action(sidebar)

    # ============================================================ pestañas
    def new_window(self):
        """Ventana nueva e independiente (sus pestañas no dependen de esta),
        en el directorio actual si se conoce."""
        window = self.app.open_window(self._current_directory() or self._initial_directory)
        window.notify(status.WINDOW_OPENED)
        return window

    def _new_tab_directory(self) -> str:
        mode = self.prefs.get("tabs.new_tab_directory")
        if mode == "home":
            return HOME
        if mode == "initial":
            return self._initial_directory
        return self._current_directory() or self._initial_directory

    def new_tab(self, working_directory: str = None) -> TerminalView:
        explicit = working_directory is not None
        cwd = working_directory or self._new_tab_directory()
        if explicit and not os.path.isdir(cwd):
            state = favorites_mod.path_status(cwd)
            self.toast.show_message(
                _("{path}: {status}. The home folder was opened.").format(
                    path=display_path(cwd), status=_(favorites_mod.STATUS_LABELS[state])), 5)
            self.notify(status.PATH_UNAVAILABLE)
            cwd = HOME
        view = TerminalView(self.app.style)
        view.set_font_scale(self._zoom)
        self._configure_view(view)
        view.connect("info-changed", self._on_view_info_changed)
        view.connect("exited", self._on_view_exited)
        view.connect("prompt-shown", self._on_prompt_shown)
        view.connect("command-started", self._update_status_info)
        view.connect("history-entry", lambda _v, entry: self.app.completion.add_history(entry))
        view.terminal.connect_after("button-press-event", self._on_terminal_button)
        current = self.tabs.current()
        if self.prefs.get("tabs.new_tab_position") == "end" or current is None:
            position = -1
        else:
            position = self.tabs.notebook.page_num(current) + 1
        self.tabs.add(view, position)
        view.start(cwd, integration=True, ps1=self._session_ps1())
        view.enable_suggestions(self.app.completion, self.app.completion_settings)
        self._refresh_titles(view)
        view.focus_terminal()
        self._update_status_info()
        if self.tabs.count() > 1:
            self.notify(status.TAB_OPENED)
        return view

    def _session_ps1(self):
        """PS1 del perfil elegido, o None para conservar el prompt del usuario."""
        spec = prompt_mod.spec_from_prefs(self.prefs)
        if spec is None:
            return None
        try:
            return prompt_mod.build_ps1(spec)
        except prompt_mod.PromptError:
            return None                     # nunca se abre una sesión con un PS1 inválido

    def apply_prompt(self) -> None:
        """Lleva el prompt elegido a las pestañas abiertas.

        Si Bash espera en su prompt principal, el prompt se redibuja al
        instante conservando lo escrito (``TerminalView.refresh_prompt``). Si
        no (programa en curso, prompt secundario…), no se envía nada al
        terminal y Bash lo aplica en su siguiente prompt. Un perfil no válido
        no se envía (las sesiones conservan el que tienen)."""
        spec = prompt_mod.spec_from_prefs(self.prefs)
        ps1 = None
        if spec is not None:
            try:
                ps1 = prompt_mod.build_ps1(spec)
            except prompt_mod.PromptError:
                return
        for view in self.tabs.views():
            if view.update_prompt(ps1):
                view.refresh_prompt()

    def _on_prompt_shown(self, view) -> None:
        if not self._ready_announced:
            self._ready_announced = True
            self.notify(status.READY)
        if view is self.tabs.current():
            self._update_status_info()

    def duplicate_tab(self) -> None:
        """Nueva sesión (otro shell) en el mismo directorio que la pestaña actual."""
        view = self.tabs.current()
        cwd = view.current_directory() if view is not None else None
        if cwd and not os.path.isdir(cwd):
            cwd = None
        self.new_tab(cwd or self._initial_directory)

    def rename_tab(self, view) -> None:
        if view is None or view not in self.tabs.views():
            return
        current = view.custom_title or ""
        text = dialogs.ask_text(self, _("Rename Tab"),
                                _("Tab name (empty: automatic, from the folder):"),
                                current, max_length=60)
        if text is None:
            self.notify(status.CANCELLED)
            return
        text = "".join(ch for ch in text if ch.isprintable()).strip()
        view.custom_title = text or None
        self._refresh_titles(view)
        self.notify(status.TAB_RENAMED)

    def close_tab(self, view) -> None:
        if view is None or view in self._pending_close:
            return
        if view.session.is_busy() and self.prefs.get("terminal.confirm_close"):
            name = view.session.foreground_name() or _("a process")
            if not dialogs.confirm(self, _("Close the tab?"),
                                   _("“{name}” is running in this tab and will be "
                                     "terminated.").format(name=name),
                                   _("Close Tab")):
                self.notify(status.CANCELLED)
                return
        self._detach_view(view)
        if self.tabs.count() > 0:
            self.notify(status.TAB_CLOSED)
            self._update_status_info()
        if self.tabs.count() == 0:
            self._begin_close()

    def _detach_view(self, view) -> None:
        """Retira la pestaña y cuelga la sesión; la vista se destruye al salir el shell."""
        self.tabs.remove(view)
        if view.session.exited:
            view.destroy()
            return
        self._pending_close.add(view)
        view.detach_scrolling()
        view.session.hangup()

    def _on_view_exited(self, view, status) -> None:
        # «child-exited» llega desde dentro de VTE, que después sigue
        # procesando la salida pendiente (y mueve la barra de desplazamiento):
        # destruir la vista aquí mismo provoca avisos Gtk-CRITICAL. Se hace
        # en el siguiente ciclo ocioso.
        GLib.idle_add(self._finish_view, view, status)

    def _finish_view(self, view, status) -> bool:
        self._release_view(view, status)
        return GLib.SOURCE_REMOVE

    def _release_view(self, view, status) -> None:
        if view in self._pending_close:
            self._pending_close.discard(view)
            view.destroy()
        elif status == -1:
            return  # el shell no pudo iniciarse: se deja el mensaje visible
        else:
            self.tabs.remove(view)
            view.destroy()
        if self.tabs.count() == 0:
            self._begin_close()

    def _begin_close(self) -> None:
        if not self._closing:
            self._save_geometry()
            if self._history_window is not None:
                self._history_window.destroy()
        self._closing = True
        self.hide()
        if not self._pending_close:
            self.destroy()

    def busy_names(self) -> list:
        """Programas en primer plano de las pestañas ocupadas (vacío si ninguna)."""
        busy = [v for v in self.tabs.views() if v.session.is_busy()]
        return sorted({v.session.foreground_name() or "?" for v in busy})

    def do_delete_event(self, _event):
        if self._closing:
            return True
        names = self.busy_names()
        if names and self.prefs.get("terminal.confirm_close"):
            if not dialogs.confirm(
                    self, _("Close the window?"),
                    _("Processes are running ({names}) and will be terminated.").format(
                        names=", ".join(names)),
                    _("Close Window")):
                return True
        self.close_confirmed()
        return True

    def close_confirmed(self) -> None:
        """Cierra la ventana como al confirmar su cierre: SIGHUP a cada pestaña y
        destrucción cuando VTE recoge los procesos (sin huérfanos ni zombis)."""
        if self._closing:
            return
        for view in self.tabs.views():
            self._detach_view(view)
        self._begin_close()

    def _on_tab_switched(self, _tabs, view) -> None:
        self._refresh_titles(view)
        GLib.idle_add(lambda: (self._update_status_info(), False)[1])
        if self.search.is_open:
            self._apply_search(view)
        GLib.idle_add(lambda: (view.focus_terminal(), False)[1])

    # ============================================================== títulos
    def _current_directory(self) -> str:
        view = self.tabs.current() if hasattr(self, "tabs") else None
        return view.current_directory() if view else ""

    def _on_view_info_changed(self, view) -> None:
        self._refresh_titles(view)

    def _refresh_titles(self, view) -> None:
        cwd = view.current_directory()
        shown = display_path(cwd) if cwd else ""
        name = os.path.basename(cwd.rstrip("/")) if cwd and cwd != "/" else (cwd or "")
        if shown == "~":
            name = "~"
        if view.custom_title:
            name = view.custom_title
        self.tabs.set_title(view, name or _("Terminal"), shown or None)
        if view is self.tabs.current():
            self.header.set_title(f"{APP_NAME} — {shown}" if shown else APP_NAME)

    # ========================================================= operaciones
    def _focus_current(self) -> None:
        view = self.tabs.current()
        if view is not None:
            view.focus_terminal()

    def _focused_entry(self):
        widget = self.get_focus()
        return widget if isinstance(widget, Gtk.Entry) else None

    def copy(self) -> None:
        entry = self._focused_entry()
        if entry is not None:
            entry.copy_clipboard()
            return
        view = self.tabs.current()
        if view is None:
            return
        if view.copy():
            self.notify(status.COPIED)
        else:
            self.toast.show_message(_("No text selected."), 2)

    def paste(self) -> None:
        entry = self._focused_entry()
        if entry is not None:
            entry.paste_clipboard()
            return
        view = self.tabs.current()
        if view is None:
            return
        # Pegado directo, sea cual sea el número de líneas (0.3.0-beta.5): VTE
        # pega el CLIPBOARD (nunca PRIMARY) tal cual, y usa el pegado entre
        # corchetes si el programa lo ha activado (Bash lo activa en su prompt):
        # las líneas quedan en la línea de órdenes y nada se ejecuta hasta que el
        # usuario pulsa Intro. No se añade ningún Intro; los saltos de línea
        # viajan como en cualquier terminal (el sistema los entrega como «\n»).
        view.paste()
        view.focus_terminal()
        self.notify(status.PASTED)

    def clear_screen(self) -> None:
        """Limpia pantalla e historial de desplazamiento (equivale a ``clear``).

        La acción nunca se deshabilita de verdad: si lo estuviera, su atajo
        llegaría al programa activo (Ctrl+Mayús+L produce Ctrl+L en el PTY,
        que dentro de ``sudo`` formaría parte de la contraseña). En su lugar,
        cuando no es seguro no envía nada y lo explica en la barra de estado.
        """
        view = self.tabs.current()
        if view is None:
            return
        if view.clear_screen() is ClearResult.SKIPPED_BUSY:
            if view.session.is_busy():
                name = view.session.foreground_name()
                who = _("“{name}” is running").format(name=name) if name \
                    else _("An unnamed program is running")
            else:
                who = _("The shell is not waiting for a command")
            self.toast.show_message(
                _("{reason}: the screen was not cleared to avoid interfering. "
                  "Ctrl+Shift+K clears only the scrollback.").format(reason=who), 5)
            self.notify(status.CLEAR_UNAVAILABLE)
        else:
            self.notify(status.CLEARED)
        view.focus_terminal()

    def clear_scrollback(self) -> None:
        view = self.tabs.current()
        if view is None:
            return
        if view.clear_scrollback() is ClearResult.SCROLLBACK_ONLY:
            name = view.session.foreground_name() or _("the active program")
            self.toast.show_message(
                _("Scrollback cleared. The screen of “{name}” was not changed.").format(
                    name=name), 4)
        self.notify(status.SCROLLBACK_CLEARED)
        view.focus_terminal()

    # ============================================== envío seguro de comandos
    def _blocked(self, view, state, action: str) -> None:
        reason = _(readiness.DESCRIPTIONS[state])
        self.toast.show_message(f"{reason} {action}", 6)
        self.notify(status.BLOCKED, reason.rstrip("."))
        view.focus_terminal()

    def insert_into_current(self, text: str) -> bool:
        """Escribe ``text`` en la pestaña actual sin ejecutarlo (sin Intro)."""
        view = self.tabs.current()
        if view is None:
            return False
        state = view.readiness()
        policy = readiness.insert_policy(state)
        if policy == readiness.BLOCK:
            self._blocked(view, state, _("Nothing was sent."))
            return False
        if policy == readiness.CONFIRM:
            name = view.session.foreground_name() or _("a program")
            if state is readiness.State.PROGRAM:
                detail = _("The text would be sent to “{name}”, not to the shell:\n\n"
                           "{text}").format(name=name, text=text)
            else:
                detail = _("The text would be sent to the shell while it runs a command "
                           "(not to the command line):\n\n{text}").format(text=text)
            if not dialogs.confirm(
                    self, _("A program is running"), detail, _("Send Anyway")):
                self.notify(status.CANCELLED)
                return False
            if view.readiness() is readiness.State.PASSWORD:    # cambió durante el diálogo
                self._blocked(view, readiness.State.PASSWORD, _("Nothing was sent."))
                return False
        view.paste_command(text)
        view.focus_terminal()
        self.notify(status.INSERTED)
        return True

    def run_in_current(self, text: str, fallback=None) -> bool:
        """Ejecuta ``text`` solo si el shell espera una orden con la línea vacía.

        En otro caso no envía nada y ofrece la alternativa ``fallback``
        (por defecto, ejecutar en una pestaña nueva).
        """
        view = self.tabs.current()
        if view is None:
            return False
        state = view.readiness()
        if readiness.run_policy(state) == readiness.ALLOW:
            view.run_command(text)
            view.focus_terminal()
            self.notify(status.SENT)
            return True
        if fallback is None:
            cwd = self._current_directory()
            fallback = (_("Run in a New Tab"), lambda: self.run_in_new_tab(text, cwd))
        label, callback = fallback
        if dialogs.ask(self, _("The current tab is not ready"),
                       _("{reason} Nothing was sent:\n\n{text}\n\n{question}").format(
                           reason=_(readiness.DESCRIPTIONS[state]), text=text,
                           question=_("{action}?").format(action=label)), label):
            callback()
        else:
            self.notify(status.SESSION_BUSY, _("nothing was sent"))
        return False

    def run_in_new_tab(self, command: str, directory: str = None, execute: bool = True):
        view = self.new_tab(directory)

        def done(ok):
            if ok and view in self.tabs.views():
                self.notify(status.SENT if execute else status.INSERTED)
            elif not ok and view in self.tabs.views():
                self.toast.show_message(_("The shell in the new tab was not ready in time: "
                                          "nothing was sent."), 6)
        view.run_when_ready(command, done, execute=execute)
        return view

    def navigate_to(self, path: str) -> bool:
        """Favorito → ``cd`` en la pestaña actual si es seguro; si no, ofrece pestaña nueva."""
        return self.run_in_current(f"cd -- {shlex.quote(path)}",
                                   (_("Open the Folder in a New Tab"),
                                    lambda: self.new_tab(path)))

    def activate_launcher(self, ident: str) -> None:
        item = self.app.launchers.get(ident)
        if item is None:
            return
        directory = expand_user_path(item.directory) if item.directory else None
        if directory:
            state = favorites_mod.path_status(item.directory)
            if state != "ok":
                dialogs.error(self, _("“{name}” cannot be used").format(name=display_name(item)),
                              _("The folder {path} {status}. Nothing was run.").format(
                                  path=display_path(directory),
                                  status=_(favorites_mod.STATUS_LABELS[state])))
                self.notify(status.PATH_UNAVAILABLE)
                return
        if item.mode == "insert":
            self.insert_into_current(compose(item))
        elif item.mode == "run":
            view = self.tabs.current()
            if view is None:
                return
            if readiness.run_policy(view.readiness()) == readiness.ALLOW and item.confirm:
                if not dialogs.confirm_command(self, display_name(item), compose(item),
                                               _("It will run in the current tab.")):
                    self.notify(status.CANCELLED)
                    return
            self.run_in_current(compose(item))
        elif item.mode == "new-tab-run":
            if item.confirm and not dialogs.confirm_command(
                    self, display_name(item), item.command, _("It will run in a new tab.")):
                self.notify(status.CANCELLED)
                return
            self.run_in_new_tab(item.command, directory)
        else:                                            # new-tab-dir
            if item.command:
                self.run_in_new_tab(item.command, directory, execute=False)
            else:
                self.new_tab(directory)

    # =================================================== salida y carpeta
    def save_output(self) -> None:
        """Guarda la salida disponible de la pestaña en un TXT (selector nativo)."""
        view = self.tabs.current()
        if view is None:
            return
        cwd = view.current_directory()
        name = _("nexoterminal-output-{date}.txt").format(
            date=GLib.DateTime.new_now_local().format("%Y%m%d-%H%M%S"))
        path = dialogs.choose_save_file(self, _("Save Terminal Output"), name,
                                        cwd if cwd and os.path.isdir(cwd) else HOME)
        if not path:
            self.notify(status.CANCELLED)
            return
        try:
            view.save_output(path)
        except (OSError, GLib.Error) as exc:
            dialogs.error(self, _("Could not save the output"), str(exc))
            return
        self.notify(status.OUTPUT_SAVED, os.path.basename(path))

    def open_folder(self) -> None:
        """Abre el directorio actual en Nemo (o el gestor de archivos predeterminado)."""
        view = self.tabs.current()
        cwd = view.current_directory() if view is not None else ""
        if not cwd or not os.path.isdir(cwd):
            self.notify(status.PATH_UNAVAILABLE)
            return
        target = Gio.File.new_for_path(cwd)
        try:
            # El gestor de archivos se abre con el idioma del sistema, no con el
            # de la interfaz de NexoTerminal (LANGUAGE original).
            context = Gio.AppLaunchContext()
            original = i18n.child_environment().get("LANGUAGE")
            if original is None:
                context.unsetenv("LANGUAGE")
            else:
                context.setenv("LANGUAGE", original)
            app = Gio.DesktopAppInfo.new("nemo.desktop")
            if app is not None:
                app.launch([target], context)
            else:
                Gio.AppInfo.launch_default_for_uri(target.get_uri(), context)
        except GLib.Error as exc:
            dialogs.error(self, _("Could not open the folder"), exc.message)

    # ================================================== menús y ventanas
    def _make_popover(self, name: str):
        app = self.app
        if name == "projects":
            popover = ProjectsPopover(app.favorites.directories())
            popover.connect("open-directory", lambda _p, path: self.new_tab(path))
            popover.connect("navigate", lambda _p, path: self.navigate_to(path))
            popover.connect("insert-cd", lambda _p, path: self.insert_into_current(
                f"cd -- {shlex.quote(path)}"))
            popover.connect("add-folder", lambda *_: app.add_favorite_dialog(self))
            popover.connect("manage", lambda *_: app.show_preferences(self, "favorites"))
        elif name == "launchers":
            popover = LaunchersPopover(app.launchers.items())
            popover.connect("activate-launcher", lambda _p, ident: self.activate_launcher(ident))
            popover.connect("edit-launcher", lambda _p, ident: app.edit_launcher_dialog(self, ident))
            popover.connect("new-launcher", lambda *_: app.edit_launcher_dialog(self, None))
            popover.connect("manage", lambda *_: app.show_preferences(self, "launchers"))
        elif name == "settings":
            popover = SettingsPopover(self._zoom)
            self.settings_popover = popover
            popover.connect("destroy", lambda *_: setattr(self, "settings_popover", None))
        else:
            return None
        return popover

    def open_popover(self, name: str) -> None:
        """Abre un menú desde un atajo; si su botón no está visible, bajo la barra de título."""
        if self.sidebar.open_popover(name):
            return
        if self._floating_popover is not None:
            self._floating_popover.popdown()
        popover = self._make_popover(name)
        if popover is None:
            return
        popover.set_relative_to(self._header_toggle)
        popover.set_position(Gtk.PositionType.BOTTOM)

        def on_closed(p):
            self._floating_popover = None
            GLib.idle_add(lambda: (p.destroy(), False)[1])
            self._focus_current()
        popover.connect("closed", on_closed)
        self._floating_popover = popover
        popover.popup()

    def show_history(self) -> None:
        if self._history_window is not None:
            self._history_window.present()
            return
        from .history_window import HistoryWindow
        window = HistoryWindow(self, self.app.favorites,
                               self.prefs.get("history.hide_sensitive"))
        window.connect("insert-command", self._on_history_insert)
        window.connect("destroy", lambda *_: setattr(self, "_history_window", None))
        self._history_window = window
        window.present()

    def _on_history_insert(self, window, command) -> None:
        self.present()
        if self.insert_into_current(command):
            window.destroy()

    # ============================================================= búsqueda
    def open_search(self) -> None:
        self.search.open()
        if self.search.pattern:
            self._apply_search(self.tabs.current())

    def _apply_search(self, view) -> bool:
        if view is None:
            return False
        error = view.set_search(self.search.pattern, self.search.case_sensitive,
                                self.search.use_regex)
        self.search.set_result(error=error)
        return error is None

    def _on_search_changed(self, _bar) -> None:
        if self._apply_search(self.tabs.current()) and self.search.pattern:
            self._find(forward=False)

    def _find(self, forward: bool) -> None:
        view = self.tabs.current()
        if view is None or not self.search.pattern:
            if not self.search.is_open:
                self.open_search()
            return
        found = view.find_next() if forward else view.find_previous()
        self.search.set_result(found=found)

    def _on_search_closed(self, _bar) -> None:
        for view in self.tabs.views():
            view.clear_search()
        self._focus_current()

    # ======================================================== presentación
    def _on_toggle_sidebar(self, action, _param) -> None:
        visible = not action.get_state().get_boolean()
        self.sidebar.set_reveal_child(visible)
        self.prefs.set("sidebar.visible", visible)

    def _sync_sidebar_state(self, *_args) -> None:
        action = self.lookup_action("toggle-sidebar")
        action.set_state(GLib.Variant.new_boolean(self.sidebar.get_reveal_child()))

    def _zoom_step(self, direction: int) -> None:
        if direction > 0:
            bigger = [z for z in ZOOM_STEPS if z > self._zoom + 1e-6]
            self._set_zoom(bigger[0] if bigger else ZOOM_STEPS[-1])
        else:
            smaller = [z for z in ZOOM_STEPS if z < self._zoom - 1e-6]
            self._set_zoom(smaller[-1] if smaller else ZOOM_STEPS[0])

    def _set_zoom(self, scale: float) -> None:
        self._zoom = scale
        for view in self.tabs.views():
            view.set_font_scale(scale)
        if self.settings_popover is not None:
            self.settings_popover.set_zoom(scale)

    def _toggle_fullscreen(self) -> None:
        if self._fullscreen:
            self.unfullscreen()
        else:
            self.fullscreen()

    def _on_key_press(self, _window, event) -> bool:
        """Atajos Ctrl+letra (Ctrl+T): solo en el prompt del shell.

        Se ejecuta antes que los aceleradores. Si en la pestaña hay un programa
        en primer plano o el shell está leyendo algo que no es una orden, la
        tecla se entrega tal cual al terminal (nano, vim, htop… la reciben como
        siempre) y el atajo no se activa.
        """
        if not keybindings.is_control_char_accel(event.keyval, event.state):
            return False
        name = Gtk.accelerator_name(Gdk.keyval_to_lower(event.keyval),
                                    Gdk.ModifierType.CONTROL_MASK)
        if not self.app.get_actions_for_accel(name):
            return False
        view = self.tabs.current()
        if view is None or self.get_focus() is not view.terminal:
            return False
        if view.readiness() in (readiness.State.READY, readiness.State.EDITING):
            return False                       # el acelerador abre la pestaña
        return self.propagate_key_event(event) or True

    def _on_window_state(self, _window, event) -> bool:
        state = event.new_window_state
        self._fullscreen = bool(state & Gdk.WindowState.FULLSCREEN)
        self._maximized = bool(state & Gdk.WindowState.MAXIMIZED)
        return False

    # ============================================== tamaño y posición
    def _restore_geometry(self) -> None:
        geom = self.app.geometry if self.prefs.get("window.remember_geometry") else None
        if geom is None:
            self.set_default_size(980, 620)
            self._geometry = Geometry()
            return
        self.set_default_size(geom.width, geom.height)
        # La posición solo se restaura en la primera ventana (las demás se escalonan).
        # En Wayland la coloca el compositor: un cliente no puede leerla ni fijarla.
        if (geom.x >= 0 and geom.y >= 0 and len(self.app.get_windows()) <= 1
                and not appearance.is_wayland(self.get_display())):
            self.move(geom.x, geom.y)
        if geom.maximized:
            self.maximize()
        self._geometry = Geometry(geom.width, geom.height, geom.x, geom.y, geom.maximized)

    def _on_configure(self, _window, _event) -> bool:
        # Solo se anota en memoria; se escribe una vez al cerrar la ventana.
        if not (self._maximized or self._fullscreen):
            w, h = self.get_size()
            if appearance.is_wayland(self.get_display()):
                # GTK devuelve (0, 0): se conserva la posición guardada (p. ej. de X11).
                x, y = self._geometry.x, self._geometry.y
            else:
                x, y = self.get_position()
            self._geometry = Geometry(w, h, x, y, False)
        return False

    def _save_geometry(self) -> None:
        if not self.prefs.get("window.remember_geometry"):
            return
        g = self._geometry
        self.app.save_geometry(Geometry(g.width, g.height, g.x, g.y, self._maximized))

    # ====================================================== menú contextual
    def _on_terminal_button(self, terminal, event) -> bool:
        # Se conecta "después" de VTE: si la aplicación captura el ratón
        # (htop, vim con mouse=a…) VTE consume el clic y este menú no aparece.
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        model = Gio.Menu()
        edit = Gio.Menu()
        edit.append(_("Copy"), "win.copy")
        edit.append(_("Paste"), "win.paste")
        model.append_section(None, edit)
        tools = Gio.Menu()
        tools.append(_("Find…"), "win.find")
        tools.append(_("Clear screen"), "win.clear")
        tools.append(_("Clear scrollback"), "win.clear-scrollback")
        tools.append(_("Command History…"), "win.history")
        model.append_section(None, tools)
        tabs = Gio.Menu()
        tabs.append(_("New tab"), "win.new-tab")
        tabs.append(_("Duplicate tab"), "win.duplicate-tab")
        tabs.append(_("Rename tab…"), "win.rename-tab")
        tabs.append(_("Close tab"), "win.close-tab")
        model.append_section(None, tabs)
        files = Gio.Menu()
        files.append(_("Open the folder in Nemo"), "win.open-folder")
        files.append(_("Save output as…"), "win.save-output")
        model.append_section(None, files)
        prefs = Gio.Menu()
        prefs.append(_("Preferences…"), "win.preferences")
        model.append_section(None, prefs)
        menu = Gtk.Menu.new_from_model(model)
        menu.attach_to_widget(terminal, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        menu.popup_at_pointer(event)
        return True
