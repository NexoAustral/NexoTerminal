# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Gtk.Application de NexoTerminal."""

import os
import sys

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, VERSION, appearance, geometry, keybindings, paths  # noqa: E402
from . import fonts, i18n, shell_integration  # noqa: E402
from .i18n import _, ngettext  # noqa: E402
from . import statusbar as status  # noqa: E402
from .completion import CompletionEngine  # noqa: E402
from .config import Config  # noqa: E402
from .favorites import FavoritesStore  # noqa: E402
from .launchers import LauncherStore  # noqa: E402
from .preferences import Preferences, is_previous_install, startup_language  # noqa: E402
from .theme import Theme, install_css  # noqa: E402

# Variables heredadas que no deben filtrarse a los shells de NexoTerminal
# (pertenecen a la terminal o sesión desde la que se lanzó la aplicación).
INHERITED_ENV_TO_DROP = (
    "GNOME_TERMINAL_SCREEN",
    "GNOME_TERMINAL_SERVICE",
    "TERM_PROGRAM",
    "TERM_PROGRAM_VERSION",
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
)

# Preferencias que cambian el estilo del terminal (se aplican a todas las pestañas).
STYLE_PREFIXES = ("appearance.", "terminal.scrollback", "terminal.audible_bell")
# Claves que cambian el PS1: las del prompt y el esquema de colores (los
# perfiles predefinidos del prompt usan los colores del esquema).
PROMPT_KEYS = ("prompt.", "appearance.color_scheme", "appearance.custom_scheme")
WINDOW_PREFIXES = ("sidebar.", "tabs.always_show", "clipboard.", "shortcuts", "statusbar.",
                   "completion.")


def sanitize_environment() -> None:
    for name in INHERITED_ENV_TO_DROP:
        os.environ.pop(name, None)


class NexoTerminalApplication(Gtk.Application):
    def __init__(self, unique: bool = True):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if not unique:
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self.config = None
        self.theme = None
        self.style = None
        self.prefs = None
        self.launchers = None
        self.favorites = None
        self.geometry = None
        self.notices = []
        self.language = i18n.active_language()
        self.restart_requested = False     # main() vuelve a lanzar la aplicación al salir
        self._prefs_window = None
        self._about_dialog = None
        self._settings_handler = 0
        self._fontconfig_handler = 0
        self.completion = CompletionEngine()
        self._adjusting_gtk_theme = False
        self._prompt_source = 0
        self.add_main_option("working-directory", ord("d"), GLib.OptionFlags.NONE,
                             GLib.OptionArg.FILENAME, _("Initial working directory"), "DIR")
        self.add_main_option("version", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             _("Show the version"), None)
        self.add_main_option("separate", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             _("Run in a separate process"), None)

    def do_handle_local_options(self, options):
        if options.contains("version"):
            print(f"{APP_NAME} {VERSION}")
            return 0
        return -1

    # ============================================================ arranque
    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name(APP_NAME)
        # Fuente del perfil «CMD clásico», solo para este proceso (no se instala
        # en el sistema). Antes de crear widgets o calcular estilos.
        fonts.register_bundled_fonts()
        # Icono propio (instalado en hicolor por el paquete); desde el código
        # fuente se busca también en packaging/; si no, el genérico del tema.
        icon_theme = Gtk.IconTheme.get_default()
        local_icons = paths.PROJECT_DIR / "packaging" / "icons"
        if local_icons.is_dir():
            icon_theme.append_search_path(str(local_icons))
        Gtk.Window.set_default_icon_name(
            APP_ID if icon_theme.has_icon(APP_ID) else "utilities-terminal")
        self.config = Config.load_defaults()
        self._load_user_data()
        self.theme = Theme.load(appearance.resolve_theme_name(self.prefs.get("appearance.theme")))
        self.style = appearance.build_style(self.theme, self.prefs)
        self._install_theme()
        overrides = self.prefs.get("shortcuts")
        keybindings.set_current_overrides(overrides)
        keybindings.install(self, overrides)
        self.prefs.connect("changed", self._on_pref_changed)
        self.prefs.connect("saved", lambda *_: self.notify(status.PREFS_SAVED))
        try:
            shell_integration.cleanup_stale()
        except OSError:
            pass
        self.launchers.connect("changed", lambda *_: self._for_windows("refresh_sidebar"))
        settings = Gtk.Settings.get_default()
        if settings is not None:
            # Tema «del sistema»: se reacciona al cambio (señal, sin sondeo).
            self._settings_handler = settings.connect("notify::gtk-theme-name",
                                                      self._on_gtk_theme_changed)
            # Cuando el sistema avisa de un cambio de fuentes, GTK recarga
            # fontconfig y se pierden las fuentes de aplicación: se vuelve a
            # registrar la de «CMD clásico» y se reaplica el estilo.
            self._fontconfig_handler = settings.connect("notify::gtk-fontconfig-timestamp",
                                                        self._on_fontconfig_changed)

    def _load_user_data(self) -> None:
        """Carga preferencias, accesos, favoritos y estado. No escribe nada
        salvo para migrar un archivo de una versión anterior."""
        cfg = paths.config_dir()
        self.prefs = Preferences(self.config.tree(), cfg / "preferences.json")
        self.prefs.load()
        if is_previous_install(cfg, paths.state_dir()):
            self.prefs.adopt_previous_language()
        # Idioma de la interfaz: antes de crear cualquier texto visible. Solo cambia
        # la interfaz; los shells reciben el entorno regional original.
        self.language = i18n.setup(self.prefs.get("interface.language"))
        self.launchers = LauncherStore(cfg / "launchers.json")
        self.launchers.load()
        seed = self.prefs.migrated_favorites or self.config.get("favorites", [])
        self.favorites = FavoritesStore(cfg / "favorites.json", seed)
        self.favorites.load()
        if self.prefs.migrated_favorites and self.favorites.load_result.status == "missing":
            self.favorites.save()
        self.geometry = geometry.load(paths.state_dir() / "window.json")
        # Al escribir accesos o favoritos queda también constancia del idioma
        # (ver Preferences.persist_language_choice).
        for store in (self.launchers, self.favorites):
            store.connect("changed", lambda *_args: self.prefs.persist_language_choice())
        self.notices = []
        names = (("preferences.json", self.prefs.load_result),
                 ("launchers.json", self.launchers.load_result),
                 ("favorites.json", self.favorites.load_result))
        for name, result in names:
            if result.status == "corrupt":
                self.notices.append(
                    _("{file} was damaged: it was moved aside as {backup} and the default "
                      "values are used.").format(file=name,
                                                 backup=os.path.basename(result.backup)))
            elif result.status == "unreadable":
                self.notices.append(_("Could not read {file} ({error}); it will not be "
                                      "changed.").format(file=name, error=result.error))
        if self.prefs.migrated_from:
            self.notices.append(_("Settings migrated from version {version} (copy in "
                                  "preferences.json.v{version}.bak).").format(
                                      version=self.prefs.migrated_from))
        rejected = len(self.prefs.rejected_keys) + self.launchers.rejected + self.favorites.rejected
        if rejected:
            self.notices.append(ngettext("{n} invalid setting was ignored.",
                                         "{n} invalid settings were ignored.",
                                         rejected).format(n=rejected))

    def do_shutdown(self):
        if self._prompt_source:
            GLib.source_remove(self._prompt_source)
            self._prompt_source = 0
        if self.prefs is not None:
            self.prefs.flush()
        settings = Gtk.Settings.get_default()
        if settings is not None:
            for name in ("_settings_handler", "_fontconfig_handler"):
                if getattr(self, name):
                    settings.disconnect(getattr(self, name))
                    setattr(self, name, 0)
        Gtk.Application.do_shutdown(self)

    def do_command_line(self, command_line):
        options = command_line.get_options_dict().end().unpack()
        cwd = options.get("working-directory")
        if isinstance(cwd, (bytes, bytearray, list)):
            cwd = bytes(cwd).rstrip(b"\0").decode("utf-8", "surrogateescape")
        base = command_line.get_cwd() or os.path.expanduser("~")
        if cwd:
            cwd = os.path.abspath(os.path.join(base, os.path.expanduser(cwd)))
        else:
            cwd = self.startup_directory(base)
        self.open_window(cwd)
        return 0

    def startup_directory(self, launch_dir: str) -> str:
        mode = self.prefs.get("startup.directory_mode")
        if mode == "home":
            return os.path.expanduser("~")
        if mode == "custom" and self.prefs.get("startup.directory"):
            return paths.expand_user_path(self.prefs.get("startup.directory"))
        return launch_dir

    def open_window(self, working_directory: str):
        from .window import MainWindow
        window = MainWindow(self, working_directory)
        window.present()
        if self.notices:
            window.toast.show_message("  ".join(self.notices), 12)
            self.notices = []
        return window

    # ======================================================= preferencias
    def _for_windows(self, method: str, *args) -> None:
        from .window import MainWindow
        for window in self.get_windows():
            if isinstance(window, MainWindow):
                getattr(window, method)(*args)

    def _install_theme(self) -> None:
        install_css(self.theme, appearance.theme_extra_css(self.theme)
                    + appearance.translucent_css(self.style))
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", self.theme.name == "dark")
            self._sync_gtk_theme(settings)

    def _sync_gtk_theme(self, settings) -> None:
        """Ventanas propias (Preferencias, diálogos) acordes con el tema elegido.

        Solo afecta a este proceso: se cambia la propiedad en memoria de
        Gtk.Settings, nunca la configuración del escritorio. Con el tema
        «del sistema» se vuelve al tema GTK del sistema.
        """
        self._adjusting_gtk_theme = True
        try:
            settings.reset_property("gtk-theme-name")
            if self.prefs.get("appearance.theme") == "system":
                return
            system = settings.get_property("gtk-theme-name") or ""
            variant = appearance.gtk_theme_variant(system, want_dark=self.theme.name == "dark")
            if variant:
                settings.set_property("gtk-theme-name", variant)
        finally:
            self._adjusting_gtk_theme = False

    def _on_gtk_theme_changed(self, *_args) -> None:
        if not self._adjusting_gtk_theme:
            self._refresh_style()

    def completion_settings(self) -> dict:
        g = self.prefs.get
        return {"enabled": g("completion.enabled"), "inline": g("completion.inline"),
                "menu": g("completion.menu"), "history": g("completion.history"),
                "commands": g("completion.commands"), "files": g("completion.files"),
                "max_items": g("completion.max_items")}

    def main_window(self):
        """Ventana principal más reciente (para los avisos de la barra de estado)."""
        from .window import MainWindow
        for window in self.get_windows():
            if isinstance(window, MainWindow) and not window._closing:
                return window
        return None

    def notify(self, message: str, detail: str = "") -> None:
        window = self.main_window()
        if window is not None:
            window.notify(message, detail)

    def _refresh_style(self) -> None:
        name = appearance.resolve_theme_name(self.prefs.get("appearance.theme"))
        if name != self.theme.name:
            self.theme = Theme.load(name)
        self.style = appearance.build_style(self.theme, self.prefs)
        self._install_theme()
        self._for_windows("apply_style", self.style)

    def _on_fontconfig_changed(self, *_args) -> None:
        fonts.ensure_registered()
        if self.prefs.get("appearance.font_profile") == "cmd":
            self._refresh_style()

    def _on_pref_changed(self, _prefs, key: str) -> None:
        if key.startswith(STYLE_PREFIXES):
            self._refresh_style()
        if key == "shortcuts":
            overrides = self.prefs.get("shortcuts")
            keybindings.set_current_overrides(overrides)
            keybindings.install(self, overrides)
        if key.startswith(WINDOW_PREFIXES):
            self._for_windows("apply_preference", key)
        if key.startswith(PROMPT_KEYS) and not self._prompt_source:
            # Un cambio en Preferencias toca varias claves seguidas: se envía
            # el prompt resultante una sola vez (inactividad, un disparo).
            self._prompt_source = GLib.idle_add(self._on_prompt_idle)

    def _on_prompt_idle(self):
        self._prompt_source = 0
        self._for_windows("apply_prompt")
        return GLib.SOURCE_REMOVE

    def save_geometry(self, geom) -> None:
        self.geometry = geom
        try:
            geometry.save(paths.state_dir() / "window.json", geom)
        except OSError:
            return
        self.prefs.persist_language_choice()

    # ============================================== ventanas y diálogos
    # -- reinicio (cambio de idioma) -------------------------------------------
    def restart(self, parent=None) -> bool:
        """Reinicia NexoTerminal de forma ordenada para aplicar el idioma elegido.

        Con procesos activos se pide confirmación, como al cerrar una ventana
        (según «terminal.confirm_close»); si se cancela, no se cierra nada. Si
        no, se cierran todas las ventanas con el procedimiento habitual (SIGHUP
        y espera a que VTE recoja cada proceso) y, cuando la aplicación termina,
        ``main()`` vuelve a lanzarla. Devuelve si el reinicio sigue adelante."""
        from . import dialogs
        windows = [w for w in self.get_windows() if hasattr(w, "close_confirmed")]
        names = sorted({name for w in windows for name in w.busy_names()})
        if names and self.prefs.get("terminal.confirm_close"):
            if not dialogs.confirm(
                    parent, _("Restart NexoTerminal?"),
                    _("Processes are running ({names}) and will be terminated.").format(
                        names=", ".join(names)),
                    _("Restart now")):
                return False
        self.restart_requested = True
        self.prefs.flush()
        if self._prefs_window is not None:
            self._prefs_window.destroy()
        if self._about_dialog is not None:
            self._about_dialog.destroy()
        for window in windows:
            window.close_confirmed()
        return True

    def show_preferences(self, parent=None, page: str = None):
        if self._prefs_window is None:
            from .prefs_window import PreferencesWindow
            self._prefs_window = PreferencesWindow(self, parent, page)
            self._prefs_window.connect("destroy",
                                       lambda *_: setattr(self, "_prefs_window", None))
        elif page:
            self._prefs_window.stack.set_visible_child_name(page)
        self._prefs_window.present()
        return self._prefs_window

    def show_about(self, parent=None):
        """Ventana «Acerca de NexoTerminal» (una sola; se destruye al cerrarla)."""
        if self._about_dialog is None:
            from .about import build
            self._about_dialog = build(parent)
            self._about_dialog.connect("destroy",
                                       lambda *_: setattr(self, "_about_dialog", None))
        self._about_dialog.present()
        return self._about_dialog

    def edit_launcher_dialog(self, parent, ident=None):
        from .launcher_editor import edit_launcher
        original = self.launchers.get(ident) if ident else None
        if ident and original is None:
            return None
        result = edit_launcher(parent, original)
        if result is None:
            return None
        try:
            if original is not None:
                self.launchers.update(result)
            else:
                result = self.launchers.add(result)
                self.notify(status.LAUNCHER_CREATED)
        except (OSError, ValueError, KeyError) as exc:
            from . import dialogs
            dialogs.error(parent, _("Could not save the quick launcher"), str(exc))
            return None
        return result

    def add_favorite_dialog(self, parent):
        chooser = Gtk.FileChooserNative.new(_("Add Folder to Favorites"), parent,
                                            Gtk.FileChooserAction.SELECT_FOLDER,
                                            _("Add"), _("Cancel"))
        try:
            if chooser.run() != Gtk.ResponseType.ACCEPT or not chooser.get_filename():
                return None
            path = chooser.get_filename()
        finally:
            chooser.destroy()
        try:
            added = self.favorites.add_directory(path)
            self.notify(status.FAVORITE_ADDED)
            return added
        except (OSError, ValueError) as exc:
            from . import dialogs
            dialogs.error(parent, _("Could not add the folder"), str(exc))
            return None

    def edit_favorite_dialog(self, parent, index: int) -> bool:
        from . import dialogs
        from .favorites import STATUS_LABELS, display_name, path_status
        dirs = self.favorites.directories()
        if not 0 <= index < len(dirs):
            return False
        fav = dirs[index]
        dialog = Gtk.Dialog(title=_("Edit Favorite"), transient_for=parent, modal=True,
                            use_header_bar=True)
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        save = dialog.add_button(_("Save"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin=16)
        name = Gtk.Entry(text=display_name(fav), hexpand=True, width_chars=36)
        path = Gtk.Entry(text=fav.path, hexpand=True)
        status = Gtk.Label(xalign=0, wrap=True)
        status.get_style_context().add_class("nexo-status-warning")
        for row, (text, widget) in enumerate(((_("Name"), name), (_("Path"), path))):
            label = Gtk.Label(label=text, xalign=1)
            label.get_style_context().add_class("dim-label")
            grid.attach(label, 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
        grid.attach(status, 1, 2, 1, 1)

        def check(*_args):
            text = path.get_text().strip()
            state = path_status(text) if text else "missing"
            status.set_text("" if state == "ok" else _("Warning: the path {status}.").format(
                status=_(STATUS_LABELS[state])))
            save.set_sensitive(bool(name.get_text().strip()) and bool(text)
                               and text.startswith(("/", "~", "$")))
        name.connect("changed", check)
        path.connect("changed", check)
        check()
        dialog.get_content_area().add(grid)
        grid.show_all()
        try:
            if dialog.run() != Gtk.ResponseType.ACCEPT:
                return False
            self.favorites.update_directory(index, name.get_text(), path.get_text())
            return True
        except (OSError, ValueError, IndexError) as exc:
            dialogs.error(parent, _("Could not save the favorite"), str(exc))
            return False
        finally:
            dialog.destroy()

    def export_dialog(self, parent) -> bool:
        from . import dialogs, exchange
        self.prefs.flush()
        chooser = Gtk.FileChooserNative.new(_("Export Settings"), parent,
                                            Gtk.FileChooserAction.SAVE, _("Export"), _("Cancel"))
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(_("nexoterminal-settings.json"))
        try:
            if chooser.run() != Gtk.ResponseType.ACCEPT or not chooser.get_filename():
                return False
            target = chooser.get_filename()
        finally:
            chooser.destroy()
        try:
            exchange.export_to_file(target, self.prefs, self.launchers, self.favorites)
        except OSError as exc:
            dialogs.error(parent, _("Could not export"), str(exc))
            return False
        self.notify(status.EXPORTED)
        dialogs.info(parent, _("Settings exported"),
                     _("Preferences, {launchers} quick launchers and {favorites} favorites in "
                       "{file}.").format(launchers=len(self.launchers.items()),
                                         favorites=len(self.favorites.directories()),
                                         file=target))
        return True

    def import_dialog(self, parent) -> bool:
        from . import dialogs, exchange
        chooser = Gtk.FileChooserNative.new(_("Import Settings"), parent,
                                            Gtk.FileChooserAction.OPEN, _("Import"), _("Cancel"))
        json_filter = Gtk.FileFilter()
        json_filter.set_name(_("NexoTerminal settings (JSON)"))
        json_filter.add_pattern("*.json")
        chooser.add_filter(json_filter)
        try:
            if chooser.run() != Gtk.ResponseType.ACCEPT or not chooser.get_filename():
                return False
            source = chooser.get_filename()
        finally:
            chooser.destroy()
        try:
            bundle = exchange.read_file(source)
        except (OSError, ValueError) as exc:
            dialogs.error(parent, _("Could not import"), str(exc))
            return False
        choice = self._ask_import_options(parent, bundle)
        if choice is None:
            return False
        try:
            exchange.apply(bundle, self.prefs, self.launchers, self.favorites, *choice)
        except (OSError, ValueError) as exc:
            dialogs.error(parent, _("Could not import"), str(exc))
            return False
        self.notify(status.IMPORTED)
        notes = [_("Import completed. No command was run.")]
        if bundle.forced_confirmation:
            notes.append(ngettext("{n} launcher that runs commands now asks for confirmation.",
                                  "{n} launchers that run commands now ask for confirmation.",
                                  bundle.forced_confirmation).format(
                                      n=bundle.forced_confirmation))
        if bundle.rejected:
            notes.append(ngettext("{n} invalid item was discarded.",
                                  "{n} invalid items were discarded.",
                                  bundle.rejected).format(n=bundle.rejected))
        dialogs.info(parent, _("Settings imported"), " ".join(notes))
        return True

    @staticmethod
    def _ask_import_options(parent, bundle):
        dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                                   message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.NONE,
                                   text=_("What do you want to import?"))
        dialog.format_secondary_text(_("Importing does not run any command."))
        area = dialog.get_message_area()
        prefs = Gtk.CheckButton(label=_("Preferences"), active=bundle.preferences is not None,
                                sensitive=bundle.preferences is not None)
        n = len(bundle.launchers or [])
        launchers = Gtk.CheckButton(label=_("Quick launchers ({n})").format(n=n),
                                    active=bundle.launchers is not None,
                                    sensitive=bundle.launchers is not None)
        merge = Gtk.CheckButton(label=_("Add them to the current ones (instead of replacing them)"),
                                margin_start=24, sensitive=bundle.launchers is not None)
        favorites = Gtk.CheckButton(label=_("Favorite folders and commands"),
                                    active=bundle.favorites is not None,
                                    sensitive=bundle.favorites is not None)
        for check in (prefs, launchers, merge, favorites):
            area.pack_start(check, False, False, 0)
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        accept = dialog.add_button(_("Import"), Gtk.ResponseType.ACCEPT)
        accept.get_style_context().add_class("suggested-action")
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        area.show_all()
        response = dialog.run()
        result = (prefs.get_active(), launchers.get_active(), favorites.get_active(),
                  merge.get_active())
        dialog.destroy()
        if response != Gtk.ResponseType.ACCEPT or not any(result[:3]):
            return None
        return result

    def restore_defaults(self, prefs=True, launchers=False, favorites=False) -> None:
        if prefs:
            self.prefs.reset()
        if launchers:
            self.launchers.restore_examples()
        if favorites:
            self.favorites.reset(self.config.get("favorites", []))

    def restore_defaults_dialog(self, parent) -> bool:
        from . import dialogs
        choice = dialogs.choose_restore(parent)
        if choice is None:
            return False
        try:
            self.restore_defaults(*choice)
        except OSError as exc:
            dialogs.error(parent, _("Could not restore"), str(exc))
            return False
        return True


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # Idioma elegido, leído sin escribir nada: ayuda de la línea de órdenes y
    # mensajes previos a la ventana. La aplicación lo confirma al iniciar.
    # LANGUAGE (solo en este proceso) hace que los textos propios de GLib/GTK de
    # la ayuda sigan el mismo idioma; los hijos reciben el original.
    i18n.setup(startup_language(paths.config_dir(), paths.state_dir()))
    if os.geteuid() == 0 and "--version" not in argv:
        # Uso habitual sin privilegios: para tareas de administración, sudo
        # dentro de una sesión normal. (Etapa 3.)
        sys.stderr.write(_("NexoTerminal does not run as root. Open it as your user and use "
                           "“sudo” inside the terminal when needed.") + "\n")
        return 1
    # Identidad de ventana (WM_CLASS) = id de la aplicación = nombre del .desktop:
    # Cinnamon asocia así la ventana a su lanzador y permite fijarla al panel.
    GLib.set_prgname(APP_ID)
    Gdk.set_program_class(APP_ID)
    sanitize_environment()
    app = NexoTerminalApplication(unique="--separate" not in argv)
    status = app.run(argv)
    if app.restart_requested:
        relaunch()
    return status


def relaunch_command() -> tuple:
    """(ejecutable, argumentos, entorno) para volver a lanzar NexoTerminal tal
    como se inició: mismo intérprete y argumentos, entorno regional original
    (LANGUAGE sin el idioma de la interfaz)."""
    argv = list(getattr(sys, "orig_argv", None) or [sys.executable] + sys.argv)
    executable = sys.executable or argv[0]
    return executable, argv, i18n.child_environment()


def relaunch() -> None:
    """Sustituye este proceso por un NexoTerminal nuevo (mismo PID). Solo se
    llama cuando todas las ventanas se han cerrado y sus procesos se recogieron."""
    executable, argv, env = relaunch_command()
    sys.stdout.flush()
    sys.stderr.flush()
    os.execve(executable, argv, env)
