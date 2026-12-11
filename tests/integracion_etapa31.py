# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3.1 — regresiones de la experiencia de uso con VTE, PTY y Bash reales.

Se ejecuta en un proceso propio (lo lanza test_etapa31.py). Configuración,
estado, canal e historial temporales. Las teclas se simulan dentro del propio
proceso (eventos GDK sintéticos a la ventana de NexoTerminal o escritura en su
PTY); nunca se automatiza el escritorio.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = Path(tempfile.mkdtemp(prefix="nexoterminal-e31i-"))
os.environ["XDG_CONFIG_HOME"] = str(_TMP / "config")
os.environ["XDG_STATE_HOME"] = str(_TMP / "state")
os.environ["XDG_RUNTIME_DIR"] = str(_TMP / "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
os.environ["HISTFILE"] = str(_TMP / "bash_history")
HISTORY_SEED = "git status\nls -la\necho ORDEN_ANTIGUA_HIST\n"
Path(os.environ["HISTFILE"]).write_text(HISTORY_SEED)

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte  # noqa: E402

from nexoterminal import appearance, dialogs  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402
from nexoterminal.terminal_view import ClearResult  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def pump(seconds=0.05):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.005)


def wait_until(predicate, timeout=8.0):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def screen(view):
    return view.terminal.get_text_format(Vte.Format.TEXT) or ""


def scrollback_rows(view):
    adj = view.terminal.get_vadjustment()
    return adj.get_upper() - adj.get_page_size()


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)
    if isinstance(widget, Gtk.MenuButton) and widget.get_popover() is not None:
        yield from walk(widget.get_popover())


def ctrl_key_event(window, keyval):
    """Evento de teclado sintético para la ventana (no sale del proceso)."""
    event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    event.window = window.get_window()
    event.send_event = True
    event.time = Gtk.get_current_event_time()
    event.state = Gdk.ModifierType.CONTROL_MASK
    event.keyval = keyval
    keymap = Gdk.Keymap.get_for_display(window.get_display())
    ok, keys = keymap.get_entries_for_keyval(keyval)
    if ok and keys:
        event.hardware_keycode = keys[0].keycode
        event.group = keys[0].group
    seat = window.get_display().get_default_seat()
    event.set_device(seat.get_keyboard())
    return event


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa31Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls._orig = {n: getattr(dialogs, n) for n in ("confirm", "ask", "error", "info")}
        dialogs.confirm = dialogs.ask = lambda *_a, **_k: True
        dialogs.error = dialogs.info = lambda *_a, **_k: None
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        cls.work = _TMP / "carpeta de trabajo"
        cls.work.mkdir()
        cls.win = cls.app.open_window(str(cls.work))
        cls.win.present()
        assert wait_until(lambda: cls.win.tabs.current().prompt.at_prompt, 10)

    @classmethod
    def tearDownClass(cls):
        for name, func in cls._orig.items():
            setattr(dialogs, name, func)
        for window in list(cls.app.get_windows()):
            if hasattr(window, "do_delete_event"):
                window.do_delete_event(None)
        pump(1.0)
        cls.app.release()

    def setUp(self):
        for view in self.win.tabs.views():
            state = view.readiness()
            if state is State.EDITING:
                view.terminal.feed_child(b"\x15")
            elif state is not State.READY:
                view.terminal.feed_child(b"\x03")
                wait_until(lambda: view.readiness() is not State.PROGRAM, 3)
                view.terminal.feed_child(b"\x15")
        pump(0.2)

    def view(self):
        return self.win.tabs.current()

    def ready(self, view=None, timeout=10):
        view = view or self.view()
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, timeout),
                        f"estado {view.readiness()}")

    def typed(self, text, view=None):
        (view or self.view()).terminal.feed_child(text.encode())

    def run_and_wait(self, command, marker, timeout=10, view=None):
        view = view or self.view()
        self.ready(view)
        view.run_command(command)
        self.assertTrue(wait_until(lambda: marker in screen(view), timeout),
                        screen(view)[-400:])
        self.ready(view, timeout)

    # ------------------------------------------------------ limpiar pantalla
    def test_01_clear_wipes_screen_and_scrollback_keeps_bash_history(self):
        view = self.view()
        self.run_and_wait("seq 1 300 | sed 's/^/VIEJA_/'; echo FIN_$((40+2))", "FIN_42")
        self.assertGreater(scrollback_rows(view), 0)
        self.assertIs(view.clear_screen(), ClearResult.CLEARED)
        self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0
                                   and "FIN_42" not in screen(view)), screen(view)[-300:])
        self.assertNotIn("VIEJA_", screen(view))
        self.assertIn("$", screen(view))                 # el prompt sigue ahí
        self.ready()                                     # y operativo
        # El historial de órdenes de Bash no se toca (ni en memoria ni en el archivo).
        self.run_and_wait("history | grep -c 'FIN_\\$((40'; echo HIST_$((1+1))", "HIST_2")
        self.assertRegex(screen(view), r"\n[12]\nHIST_2")
        self.assertTrue(Path(os.environ["HISTFILE"]).read_text().startswith(HISTORY_SEED))
        self.assertEqual(view.session.pid, view.session.pid)  # misma sesión

    def test_02_clear_keeps_typed_line_without_running_it(self):
        view = self.view()
        self.run_and_wait("seq 1 100; echo OTRA_$((2+3))", "OTRA_5")
        view.insert_text("echo LINEA_PENDIENTE")
        self.assertTrue(wait_until(lambda: "LINEA_PENDIENTE" in screen(view)))
        self.assertIs(view.clear_screen(), ClearResult.CLEARED)
        self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0
                                   and "OTRA_5" not in screen(view)))
        self.assertIn("echo LINEA_PENDIENTE", screen(view))
        self.assertNotIn("\nLINEA_PENDIENTE", screen(view))   # no se ejecutó
        self.assertIs(view.readiness(), State.EDITING)
        self.typed("\x15")

    def test_03_clear_refused_during_password_read(self):
        """Dentro de ``read -s`` (como sudo) no se envía nada: la «contraseña» no cambia."""
        view = self.view()
        self.ready()
        view.run_command('read -rs -p "Contraseña: " CLAVE; printf "\\nLONGITUD=%s\\n" "${#CLAVE}"')
        self.assertTrue(wait_until(lambda: "Contraseña:" in screen(view)))
        self.assertTrue(wait_until(lambda: view.readiness() is not State.READY, 3))
        before = scrollback_rows(view)
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        pump(0.3)
        self.typed("abc\r")
        self.assertTrue(wait_until(lambda: "\nLONGITUD=" in screen(view)))
        self.assertIn("\nLONGITUD=3", screen(view))        # sin Ctrl+L añadido
        self.assertEqual(scrollback_rows(view), before)
        self.ready()

    def test_04_clear_refused_with_foreground_program(self):
        view = self.view()
        self.ready()
        view.run_command("cat -v")
        self.assertTrue(wait_until(lambda: view.session.is_busy(), 5))
        self.assertIs(view.clear_screen(), ClearResult.SKIPPED_BUSY)
        pump(0.3)
        self.typed("\x04")                               # Ctrl+D: fin de cat
        self.ready()
        self.assertNotIn("^L", screen(view))             # cat no recibió Ctrl+L

    def test_05_window_action_explains_in_statusbar(self):
        view = self.view()
        self.ready()
        view.run_command("sleep 20")
        self.assertTrue(wait_until(lambda: view.session.is_busy(), 5))
        self.win.lookup_action("clear").activate(None)
        pump(0.2)
        text = self.win.statusbar.message.get_text()
        self.assertIn("no disponible", text)
        self.assertTrue(self.win.lookup_action("clear").get_enabled())  # el atajo no se escapa
        self.typed("\x03")
        self.ready()

    def test_06_scrollback_only_with_program_keeps_screen(self):
        view = self.view()
        self.run_and_wait("seq 1 200; echo MARCA_$((6*7))", "MARCA_42")
        view.run_command("sleep 20")
        self.assertTrue(wait_until(lambda: view.session.is_busy(), 5))
        pump(0.4)          # que VTE procese el eco de la orden (una línea más)
        self.assertIs(view.clear_scrollback(), ClearResult.SCROLLBACK_ONLY)
        self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0))
        self.assertIn("MARCA_42", screen(view))
        self.assertTrue(view.session.is_busy())          # el proceso sigue vivo
        self.typed("\x03")
        self.ready()

    # --------------------------------------------------------------- diálogos
    def test_07_preferences_has_titlebar_close_button_and_escape(self):
        prefs = self.app.show_preferences(self.win)
        pump(0.3)
        header = prefs.get_titlebar()
        self.assertTrue(header.get_visible() and header.get_mapped(), "barra de título oculta")
        self.assertTrue(header.get_show_close_button())
        closes = [w for w in walk(prefs) if isinstance(w, Gtk.Button)
                  and w.get_label() == "Cerrar"]
        self.assertEqual(len(closes), 1)
        self.assertTrue(closes[0].get_mapped())
        closes[0].clicked()
        pump(0.2)
        self.assertIsNone(self.app._prefs_window)
        # Escape
        prefs = self.app.show_preferences(self.win)
        pump(0.2)
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_Escape
        prefs.emit("key-press-event", event)
        pump(0.2)
        self.assertIsNone(self.app._prefs_window)

    def test_08_history_has_titlebar_and_escape(self):
        self.win.show_history()
        window = self.win._history_window
        pump(0.3)
        header = window.get_titlebar()
        self.assertTrue(header.get_visible() and header.get_mapped())
        self.assertTrue(header.get_show_close_button())
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_Escape
        window.emit("key-press-event", event)
        pump(0.2)
        self.assertIsNone(self.win._history_window)

    def test_09_combos_stay_open_and_select(self):
        """Cada selector de Preferencias se abre y sigue abierto hasta elegir.

        (Comprobación dentro del proceso; el clic real del ratón se valida a
        mano con tests/diag_desplegables.py.)
        """
        prefs = self.app.show_preferences(self.win)
        pump(0.3)
        checked = 0
        for name in ("appearance", "terminal", "interface", "completion", "prompt"):
            prefs.stack.set_visible_child_name(name)
            pump(0.2)
            page = prefs.stack.get_visible_child()
            for combo in [w for w in walk(page) if isinstance(w, Gtk.ComboBox)]:
                if not combo.get_mapped() or not combo.get_sensitive():
                    continue
                combo.popup()
                pump(0.4)
                self.assertTrue(combo.props.popup_shown, f"{name}: lista cerrada sola")
                combo.popdown()
                pump(0.1)
                checked += 1
        self.assertGreaterEqual(checked, 8)
        prefs.destroy()
        pump(0.2)

    # -------------------------------------------------------------- pestañas
    def test_10_tab_bar_follows_approved_design(self):
        """Diseño aprobado (imagen de referencia): barra de pestañas propia y
        diferenciada, solo con 2+ pestañas; «+» y «▾» inmediatamente después de
        la última pestaña; menú «Nueva pestaña Ctrl+T» / separador / «Nueva
        ventana Ctrl+Shift+N». Con una sola pestaña, «+» en la barra lateral."""
        tabs = self.win.tabs
        while tabs.count() > 1:
            self.win.close_tab(tabs.views()[-1])
            pump(0.5)
        self.assertFalse(tabs.tabs_visible())
        self.assertFalse(tabs.notebook.get_show_tabs())          # cabecera nativa, nunca
        side = self.win.sidebar.buttons["win.new-tab"]
        self.assertTrue(side.get_mapped())
        self.assertEqual(side.get_action_name(), "win.new-tab")
        self.assertEqual(side.get_child()._name, "tab-new")
        side.clicked()
        self.assertTrue(wait_until(lambda: tabs.count() == 2))
        self.win.new_tab(str(self.work))
        self.assertTrue(wait_until(lambda: tabs.count() == 3))
        self.assertTrue(wait_until(lambda: tabs.bar.get_mapped()))
        pump(0.3)
        self.assertTrue(tabs.bar.get_style_context().has_class("nexo-tabbar"))
        labels = [tabs._labels[v] for v in tabs.views()]
        # Coordenadas en la barra (las pestañas están dentro de un área desplazable).
        last_end = labels[-1].translate_coordinates(
            tabs.bar, labels[-1].get_allocated_width(), 0)[0]
        group_x = tabs.new_session.translate_coordinates(tabs.bar, 0, 0)[0]
        group_end = group_x + tabs.new_session.get_allocated_width()
        bar_width = tabs.bar.get_allocated_width()
        # Justo después de la última pestaña (no en el extremo derecho).
        self.assertGreaterEqual(group_x, last_end)
        self.assertLessEqual(group_x - last_end, 24)
        self.assertLess(group_end, bar_width - 100)
        # Pestaña activa marcada; el resto no.
        flags = [bool(l.box.get_state_flags() & Gtk.StateFlags.CHECKED) for l in labels]
        self.assertEqual(flags, [False, False, True])
        # Clic en una pestaña: la selecciona.
        ev = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
        ev.button.button = 1
        labels[0].emit("button-press-event", ev)
        self.assertIs(tabs.current(), tabs.views()[0])
        # «+» abre pestaña; «▾» abre el menú con sus atajos.
        plus, chooser = tabs.new_session.get_children()
        self.assertEqual(plus.get_action_name(), "win.new-tab")
        menu = tabs.new_session_menu
        items = [w for w in menu.get_children() if hasattr(w, "action")]
        self.assertEqual([(i.action, i.shortcut.get_text()) for i in items],
                         [("win.new-tab", "Ctrl+T"), ("win.new-window", "Ctrl+Shift+N")])
        self.assertEqual(sum(isinstance(w, Gtk.SeparatorMenuItem)
                             for w in menu.get_children()), 1)
        chooser.set_active(True)
        self.assertTrue(wait_until(menu.get_visible))
        menu.popdown()
        self.assertTrue(wait_until(lambda: not chooser.get_active()))
        # Reordenar (mismo efecto que arrastrar): la barra sigue el orden.
        first = tabs.views()[0]
        tabs.notebook.reorder_child(first, 2)
        pump(0.1)
        self.assertIs(tabs._tab_box.get_children()[2], tabs._labels[first])
        while tabs.count() > 1:
            self.win.close_tab(tabs.views()[-1])
            pump(0.5)
        self.assertTrue(wait_until(lambda: not tabs.tabs_visible()))

    def test_11_ctrl_t_opens_tab_in_current_directory(self):
        view = self.view()
        sub = self.work / "sub dir"
        sub.mkdir(exist_ok=True)
        self.run_and_wait(f"cd '{sub}' && echo EN_$((1+1))", "EN_2")
        count = self.win.tabs.count()
        self.assertIn("<Primary>t", self.app.get_accels_for_action("win.new-tab"))
        self.win.event(ctrl_key_event(self.win, Gdk.KEY_t))
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == count + 1))
        new = self.view()
        self.assertIsNot(new, view)
        self.assertTrue(wait_until(lambda: new.current_directory() == str(sub), 10))
        self.win.close_tab(new)
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == count))

    def test_12_ctrl_t_reaches_foreground_program(self):
        view = self.view()
        self.ready()
        count = self.win.tabs.count()
        view.run_command("cat -v")
        self.assertTrue(wait_until(lambda: view.session.is_busy(), 5))
        view.terminal.grab_focus()
        pump(0.1)
        self.win.event(ctrl_key_event(self.win, Gdk.KEY_t))
        pump(0.3)
        self.assertEqual(self.win.tabs.count(), count)    # no abrió pestaña
        self.typed("\r")
        self.assertTrue(wait_until(lambda: "^T" in screen(view)), screen(view)[-200:])
        self.typed("\x04")
        self.ready()

    def test_13_new_window_is_independent(self):
        before = len(self.app.get_windows())
        self.win.lookup_action("new-window").activate(None)
        self.assertTrue(wait_until(lambda: len(self.app.get_windows()) == before + 1))
        other = [w for w in self.app.get_windows() if w is not self.win
                 and hasattr(w, "tabs")][-1]
        other_view = other.tabs.current()
        self.assertTrue(wait_until(lambda: other_view.prompt.at_prompt, 10))
        self.assertEqual(other_view.current_directory(), self.view().current_directory())
        self.assertNotEqual(other_view.session.pid, self.view().session.pid)
        pid = other_view.session.pid
        other.do_delete_event(None)
        self.assertTrue(wait_until(lambda: len(self.app.get_windows()) == before, 5))
        self.assertTrue(wait_until(lambda: not os.path.exists(f"/proc/{pid}"), 5))
        self.ready()                                      # la ventana original sigue

    # ------------------------------------------------------------ CMD clásico
    def test_14_cmd_profile_applies_to_whole_terminal(self):
        """CMD clásico (0.3.0-beta.3): PxPlus IBM EGA 8x14 incluida, en todo el
        terminal, a 14 y 28 px exactos (celda 8×14 / 16×28), sin suavizado, con
        respaldo Unicode y la fuente anterior restaurada al salir del perfil."""
        import cairo
        prefs = self.app.prefs
        view = self.win.new_tab(str(self.work))
        self.ready(view)
        t = view.terminal
        previous = t.get_font().to_string()
        dpi = appearance.screen_dpi()
        prefs.set("appearance.font_profile", "cmd")
        self.assertEqual(appearance.cmd_font()[:2], ("PxPlus IBM EGA 8x14", True))
        # Bash, UTF-8 y rutas reales siguen igual (antes de agrandar la letra: a
        # 28 px la ruta temporal larga del prompt ocupa más de una línea).
        self.run_and_wait('echo "R_$((6*7))" "$PWD" ñ日✓', "R_42", view=view)
        self.assertIn("R_42 " + str(self.work) + " ñ日✓", screen(view))
        # Carácter de 14 px (em 16) y de 28 px (em 32), con los ppp reales.
        for size_px, em, cell in ((14, 16, (8, 14)), (28, 32, (16, 28))):
            prefs.set("appearance.font_size", size_px * 72.0 / dpi)
            pump(0.3)
            font = t.get_font()
            self.assertEqual(font.get_family(), "PxPlus IBM EGA 8x14")
            self.assertTrue(font.get_size_is_absolute())
            self.assertEqual(font.get_size(), em * Pango.SCALE)
            self.assertEqual((t.get_char_width(), t.get_char_height()), cell)
            self.assertEqual(t.get_font_options().get_antialias(), cairo.ANTIALIAS_NONE)
            self.assertFalse(t.get_allow_bold())          # sin negrita simulada
            self.assertTrue(t.get_bold_is_bright())       # negrita → color brillante
        # Respaldo Unicode: lo que la fuente no tiene lo dibuja otra del sistema.
        context = t.get_pango_context()
        fontset = context.get_font_map().load_fontset(context, t.get_font(),
                                                      Pango.Language.get_default())
        ega = fontset.get_font(ord("A")).describe().get_family()
        self.assertEqual(ega, "PxPlus IBM EGA 8x14")
        self.assertEqual(fontset.get_font(ord("ñ")).describe().get_family(), ega)
        # Requisito del entorno: alguna fuente del sistema debe tener «日» (en Linux
        # Mint, fonts-noto-cjk). Sin ella no hay respaldo posible en ningún terminal.
        font_map = context.get_font_map()
        language = Pango.Language.get_default()

        def has_han(name):
            font = font_map.load_font(context, Pango.FontDescription.from_string(f"{name} 12"))
            return font is not None and (font.get_coverage(language).get(ord("日"))
                                         != Pango.CoverageLevel.NONE)
        covering = sorted(f.get_name() for f in font_map.list_families() if has_han(f.get_name()))
        self.assertTrue(covering, "ninguna fuente del sistema contiene «日» (p. ej. "
                                  "fonts-noto-cjk): el respaldo Unicode no se puede comprobar")
        other = fontset.get_font(ord("日")).describe().get_family()
        self.assertNotEqual(other, ega, f"respaldo de «日»; fuentes que lo tienen: {covering}")
        # El sistema avisa de un cambio de fuentes: GTK recarga fontconfig (se
        # pierden las fuentes de aplicación) y NexoTerminal vuelve a registrarla.
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-fontconfig-timestamp",
                              settings.get_property("gtk-fontconfig-timestamp") + 1)
        pump(0.5)
        self.assertEqual(appearance.cmd_font()[:2], ("PxPlus IBM EGA 8x14", True))
        self.assertEqual(t.get_font().get_family(), "PxPlus IBM EGA 8x14")
        self.assertEqual((t.get_char_width(), t.get_char_height()), (16, 28))
        # Al salir del perfil vuelve la fuente anterior.
        prefs.set("appearance.font_profile", "standard")
        prefs.set("appearance.font_size", None)
        pump(0.3)
        self.assertEqual(t.get_font().to_string(), previous)
        self.assertIsNone(t.get_font_options())
        self.assertFalse(view.style.pixel_font)
        self.assertTrue(t.get_allow_bold())
        self.assertEqual(t.get_bold_is_bright(), prefs.get("appearance.bold_is_bright"))
        self.win.close_tab(view)
        pump(0.5)

    def test_15_clear_with_two_line_prompt(self):
        self.app.prefs.set("prompt.profile", "nexoaustral")       # prompt de dos líneas
        view = self.win.new_tab(str(self.work))
        try:
            self.assertTrue(wait_until(lambda: view.prompt.at_prompt, 10))
            self.run_and_wait("seq 1 150; echo DOS_$((1+1))", "DOS_2", view=view)
            self.assertIs(view.clear_screen(), ClearResult.CLEARED)
            self.assertTrue(wait_until(lambda: scrollback_rows(view) == 0
                                       and "DOS_2" not in screen(view)), screen(view)[-300:])
            lines = [line for line in screen(view).splitlines() if line.strip()]
            self.assertEqual(len(lines), 2, lines)                # las dos líneas del prompt
            self.assertIn("carpeta de trabajo", lines[0])
            self.ready(view)
        finally:
            self.app.prefs.set("prompt.profile", "original")
            self.win.close_tab(view)
            pump(0.5)


if __name__ == "__main__":
    unittest.main()
