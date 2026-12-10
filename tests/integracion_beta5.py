# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.5 — prompt y esquemas de colores con VTE, PTY y Bash reales.

Se ejecuta en un proceso propio (lo lanza test_beta5.py) y en dos fases con la
misma configuración temporal (NEXO_BETA5_DIR):

- fase 1 (``Beta5Test``): cada opción del prompt en una pestaña ya abierta y en
  una nueva; el redibujado inmediato; los esquemas medidos en los píxeles que
  dibuja VTE; el esquema personalizado; deja preferencias guardadas;
- fase 2 (``Beta5RestartTest``): un NexoTerminal nuevo con esa configuración
  muestra el mismo prompt y el mismo esquema (persistencia tras reiniciar).

Nunca se automatiza el escritorio: los cambios se hacen con los controles de
Preferencias o con la API de preferencias, dentro del proceso.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import pwd
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = Path(os.environ.get("NEXO_BETA5_DIR") or tempfile.mkdtemp(prefix="nexoterminal-b5-"))
PHASE = os.environ.get("NEXO_BETA5_PHASE", "1")
for _name, _sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                    ("XDG_RUNTIME_DIR", "run")):
    os.environ[_name] = str(_TMP / _sub)
    os.makedirs(os.environ[_name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(_TMP / "bash_history")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402

from nexoterminal import dialogs, schemes  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
USER = pwd.getpwuid(os.getuid()).pw_name
HOST = socket.gethostname().split(".")[0]
WORK = _TMP / "proyecto"
# Esquema personalizado que deja la fase 1: Dracula con el rojo y el fondo cambiados.
CUSTOM = schemes.values("dracula")
CUSTOM["palette"][1] = "#123456"
CUSTOM["background"] = "#101418"
BLOCKS = ("".join(f"\\e[{40 + i}m   " for i in range(8)) + "\\e[0m\\n"
          + "".join(f"\\e[{100 + i}m   " for i in range(8)) + "\\e[0m\\n")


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


def lines(view):
    text = view.terminal.get_text_format(Vte.Format.TEXT) or ""
    rows = text.rstrip("\n").split("\n")
    while rows and not rows[-1].strip():
        rows.pop()
    return rows


def painted_palette(terminal):
    """Los 16 colores tal como VTE los dibuja (bloques de 3 celdas, filas 0 y 1)."""
    import cairo
    alloc = terminal.get_allocation()
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, alloc.width, alloc.height)
    terminal.draw(cairo.Context(surface))
    surface.flush()
    data, stride = surface.get_data(), surface.get_stride()
    padding = terminal.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
    cw, ch = terminal.get_char_width(), terminal.get_char_height()
    colors = []
    for i in range(16):
        x = padding.left + (i % 8) * 3 * cw + cw + cw // 2
        y = padding.top + (i // 8) * ch + ch // 2
        b, g, r = data[y * stride + x * 4: y * stride + x * 4 + 3]
        colors.append("#%02x%02x%02x" % (r, g, b))
    return colors


def painted_background(terminal):
    """Color de fondo dibujado por VTE (esquina inferior derecha, sin texto)."""
    import cairo
    alloc = terminal.get_allocation()
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, alloc.width, alloc.height)
    terminal.draw(cairo.Context(surface))
    surface.flush()
    data, stride = surface.get_data(), surface.get_stride()
    x, y = alloc.width - 30, alloc.height - 10
    b, g, r = data[y * stride + x * 4: y * stride + x * 4 + 3]
    return "#%02x%02x%02x" % (r, g, b)


def hex_of(button):
    c = button.get_rgba()
    return "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255))


class _AppCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls._orig = {n: getattr(dialogs, n) for n in ("confirm", "ask", "error", "info")}
        dialogs.confirm = dialogs.ask = lambda *_a, **_k: True
        dialogs.error = dialogs.info = lambda *_a, **_k: None
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        WORK.mkdir(exist_ok=True)
        cls.win = cls.app.open_window(str(WORK))
        cls.win.present()
        assert wait_until(lambda: cls.win.tabs.current().readiness() is State.READY, 15)

    @classmethod
    def tearDownClass(cls):
        for name, func in cls._orig.items():
            setattr(dialogs, name, func)
        cls.app.prefs.flush()
        for window in list(cls.app.get_windows()):
            if hasattr(window, "do_delete_event"):
                window.do_delete_event(None)
        pump(1.0)
        cls.app.release()

    def setUp(self):
        # Si una prueba anterior falló a medias, se vuelve al prompt.
        for view in self.win.tabs.views():
            state = view.readiness()
            if state is State.EDITING:
                view.terminal.feed_child(b"\x07\x05\x15")     # Ctrl+G, fin, borrar línea
            elif state is not State.READY:
                view.terminal.feed_child(b"\x03")
                wait_until(lambda: view.readiness() is State.READY, 3)
        pump(0.2)

    def view(self):
        return self.win.tabs.current()

    def ready(self, view, timeout=10):
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, timeout),
                        f"estado {view.readiness()}")

    def next_prompt(self, view):
        """Hace que Bash muestre un prompt nuevo (orden «true», sin teclas) y
        devuelve sus líneas visibles."""
        self.ready(view)
        before = len(lines(view))
        view.run_command("true")
        self.assertTrue(wait_until(lambda: len(lines(view)) > before
                                   and view.readiness() is State.READY, 10))
        pump(0.2)
        return lines(view)

    def show_blocks(self, view):
        self.ready(view)
        view.run_command("clear; printf '" + BLOCKS + "'")
        self.ready(view)
        pump(0.3)


@unittest.skipUnless(HAS_DISPLAY and PHASE == "1", "fase 1 con sesión gráfica")
class Beta5Test(_AppCase):
    # ------------------------------------------------------------- prompt
    def test_01_every_prompt_option_reaches_open_tab(self):
        view = self.view()
        original = self.next_prompt(view)[-1]
        prefs = self.app.show_preferences(self.win, "prompt")
        pump(0.5)
        try:
            f, combo = prefs._prompt_fields, prefs._prompt_combo
            short = str(WORK)
            home = os.path.expanduser("~")
            if short.startswith(home + "/"):
                short = "~" + short[len(home):]
            cases = [
                ("perfil Linux", lambda: combo.set_active_id("linux"), f"{USER}@{HOST}:{short}$"),
                ("ocultar usuario", lambda: f["show_user"].set_active(False), f"{HOST}:{short}$"),
                ("mostrar usuario", lambda: f["show_user"].set_active(True),
                 f"{USER}@{HOST}:{short}$"),
                ("nombre del usuario", lambda: f["user_text"].set_text("ana"),
                 f"ana@{HOST}:{short}$"),
                ("nombre del equipo", lambda: f["host_text"].set_text("nexo"), f"ana@nexo:{short}$"),
                ("ocultar equipo", lambda: f["show_host"].set_active(False), f"ana:{short}$"),
                ("ruta completa", lambda: f["path_style"].set_active_id("full"), f"ana:{WORK}$"),
                ("solo la carpeta", lambda: f["path_style"].set_active_id("base"), "ana:proyecto$"),
                ("símbolo", lambda: f["symbol"].get_child().set_text("❯"), "ana:proyecto❯"),
                ("dos líneas", lambda: f["two_lines"].set_active(True), ("ana proyecto", "❯")),
                ("Minimalista", lambda: combo.set_active_id("minimal"), "proyecto❯"),
                ("NexoAustral", lambda: combo.set_active_id("nexoaustral"),
                 (f"{USER}@{HOST} {short}", "❯")),
                ("restaurar el original", lambda: prefs._set_prompt_profile("original"), original),
            ]
            for name, action, expected in cases:
                with self.subTest(name):
                    action()
                    pump(0.3)
                    got = [line.rstrip() for line in self.next_prompt(view)]
                    if isinstance(expected, tuple):
                        self.assertEqual(got[-2:], [e.rstrip() for e in expected])
                    else:
                        self.assertEqual(got[-1], expected.rstrip())
        finally:
            prefs.destroy()
            pump(0.2)

    def test_02_prompt_colors_are_independent(self):
        view = self.view()
        prefs = self.app.show_preferences(self.win, "prompt")
        pump(0.5)
        try:
            prefs._prompt_combo.set_active_id("linux")
            colors = {"color_user": "#ff0000", "color_host": "#00ff00",
                      "color_path": "#0000ff", "color_symbol": "#ffff00"}
            for name, value in colors.items():
                rgba = Gdk.RGBA()
                rgba.parse(value)
                prefs._prompt_fields[name].set_rgba(rgba)
                prefs._prompt_fields[name].emit("color-set")
            pump(0.3)
            self.next_prompt(view)
            html = view.terminal.get_text_format(Vte.Format.HTML).lower()
            last = [line for line in html.split("\n") if 'color="#ffff00"' in line][-1]
            for name, value in colors.items():
                self.assertIn(value, last, name)
            self.assertEqual(self.app.prefs.get("prompt.profile"), "custom")
        finally:
            prefs.destroy()
            pump(0.2)

    def test_03_new_tab_uses_chosen_prompt(self):
        self.app.prefs.set("prompt.profile", "minimal")
        view = self.win.new_tab(str(WORK))
        try:
            self.ready(view, 15)
            self.assertEqual(lines(view)[-1].rstrip(), "proyecto❯")
        finally:
            self.win.close_tab(view)
            pump(0.5)

    def test_04_busy_program_is_not_disturbed(self):
        """Con un programa en primer plano no se envía nada al terminal; el
        prompt nuevo aparece cuando el programa termina."""
        view = self.view()
        self.ready(view)
        self.app.prefs.set("prompt.profile", "linux")
        pump(0.3)
        self.next_prompt(view)
        view.run_command("head -n 1 && echo LEIDO_B5")      # programa que espera una línea
        self.assertTrue(wait_until(lambda: view.readiness() is State.PROGRAM, 5))
        self.assertTrue(wait_until(lambda: "LEIDO_B5" in
                                   view.terminal.get_text_format(Vte.Format.TEXT), 5))
        pump(0.3)
        screen_before = view.terminal.get_text_format(Vte.Format.TEXT)
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.6)
        self.assertEqual(view.terminal.get_text_format(Vte.Format.TEXT), screen_before)
        self.assertIs(view.readiness(), State.PROGRAM)     # nadie le envió nada
        view.terminal.feed_child(b"fin\n")                  # el usuario responde
        self.assertTrue(wait_until(lambda: "LEIDO_B5" in
                                   view.terminal.get_text_format(Vte.Format.TEXT), 5))
        self.ready(view)
        self.assertEqual(lines(view)[-1].rstrip(), "proyecto❯")

    def test_05_prompt_channel_never_runs_commands(self):
        """Un mensaje con sustitución de órdenes en la FIFO del prompt se descarta."""
        view = self.view()
        self.ready(view)
        marker = _TMP / "NO_DEBE_EXISTIR"
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.3)
        self.next_prompt(view)
        self.assertTrue(view.channel.send_prompt(f"$(touch {marker})x "))
        self.assertTrue(view.channel.send_prompt("`touch " + str(marker) + "`y "))
        self.assertFalse(view.channel.send_prompt("a\nb"))
        got = self.next_prompt(view)
        self.assertFalse(marker.exists())
        self.assertEqual(got[-1].rstrip(), "proyecto❯")

    def test_06_restore_original_in_open_tab(self):
        view = self.view()
        self.app.prefs.set("prompt.profile", "original")
        pump(0.3)
        original = self.next_prompt(view)[-1]
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.3)
        self.assertEqual(self.next_prompt(view)[-1].rstrip(), "proyecto❯")
        self.app.prefs.set("prompt.profile", "original")
        pump(0.3)
        self.assertEqual(self.next_prompt(view)[-1], original)

    # ------------------------------------------------- redibujado inmediato
    def clear_and_type(self, view, text, left=0):
        self.ready(view)
        view.run_command("clear")
        self.ready(view)
        pump(0.3)
        view.terminal.feed_child(text.encode())          # el usuario escribe
        if left:
            view.terminal.feed_child(b"\x1b[D" * left)     # y mueve el cursor
        self.assertTrue(wait_until(lambda: lines(view)[-1].endswith(text), 5))
        pump(0.3)

    def test_07_prompt_redrawn_now_keeping_typed_text(self):
        view = self.view()
        self.app.prefs.set("prompt.profile", "linux")
        pump(0.5)
        self.clear_and_type(view, "echo parcial abc", left=3)
        self.app.prefs.set("prompt.profile", "minimal")
        self.assertTrue(wait_until(lambda: lines(view) == ["proyecto❯ echo parcial abc"], 5),
                        lines(view))                      # en su sitio, sin líneas de más
        self.assertIs(view.readiness(), State.EDITING)   # nada se ejecutó
        self.app.prefs.set("prompt.profile", "nexoaustral")          # a dos líneas
        self.assertTrue(wait_until(lambda: len(lines(view)) == 2
                                   and lines(view)[-1] == "❯ echo parcial abc", 5), lines(view))
        self.app.prefs.set("prompt.profile", "minimal")              # y de vuelta a una
        self.assertTrue(wait_until(lambda: lines(view) == ["proyecto❯ echo parcial abc"], 5),
                        lines(view))
        view.terminal.feed_child(b"X\r")         # el cursor seguía antes de «abc»
        self.assertTrue(wait_until(lambda: "parcial Xabc" in lines(view), 5), lines(view))
        self.ready(view)
        view.run_command("history 3")

        def history():
            return [l for l in lines(view) if l.strip()[:1].isdigit()]
        self.assertTrue(wait_until(lambda: len(history()) == 3, 5), lines(view)[-6:])
        self.ready(view)
        history = history()
        self.assertTrue(history[-2].endswith("echo parcial Xabc"), history)  # sin líneas vacías

    def test_08_exit_status_kept(self):
        view = self.view()
        self.ready(view)
        view.run_command("false")
        self.ready(view)
        self.app.prefs.set("prompt.profile", "linux")
        pump(0.6)
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.6)
        view.run_command('echo "estado=$?"')
        self.assertTrue(wait_until(lambda: "estado=1" in lines(view), 5), lines(view)[-3:])

    def test_09_no_redraw_on_secondary_prompt_or_search(self):
        view = self.view()
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.5)
        self.clear_and_type(view, "echo 'abc")
        view.terminal.feed_child(b"\r")                    # comillas sin cerrar: «> »
        self.assertTrue(wait_until(lambda: lines(view)[-1].rstrip() == ">", 5))
        before = lines(view)
        self.app.prefs.set("prompt.profile", "linux")
        pump(0.8)
        self.assertEqual(lines(view), before)             # no se envió nada
        view.terminal.feed_child(b"def'\r")
        self.ready(view)
        self.assertIn("def", lines(view))                  # la orden quedó intacta
        self.assertTrue(lines(view)[-1].startswith(USER + "@"))   # prompt nuevo después
        view.terminal.feed_child(b"\x12ech")               # búsqueda Ctrl+R
        pump(0.4)
        before = lines(view)
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.8)
        self.assertEqual(lines(view), before)
        view.terminal.feed_child(b"\x07")                  # Ctrl+G: sale de la búsqueda
        view.terminal.feed_child(b"\x15")
        self.ready(view)

    # ------------------------------------------------------------ esquemas
    def test_10_schemes_are_complete_and_distinct(self):
        self.assertEqual(len(schemes.SCHEMES), 8)
        palettes_seen = set()
        for name, scheme in schemes.SCHEMES.items():
            for field in schemes.COLOR_FIELDS:
                self.assertRegex(scheme[field], r"^#[0-9a-f]{6}$", f"{name}.{field}")
            self.assertEqual(len(scheme["palette"]), 16, name)
            self.assertNotEqual(scheme["foreground"], scheme["background"], name)
            palettes_seen.add((scheme["background"], tuple(scheme["palette"])))
        self.assertEqual(len(palettes_seen), 8)

    def test_11_scheme_applies_now_to_every_open_tab(self):
        first = self.view()
        second = self.win.new_tab(str(WORK))
        prefs = self.app.show_preferences(self.win, "appearance")
        pump(0.5)
        try:
            self.app.prefs.set("prompt.profile", "minimal")
            for view in (first, second):
                self.show_blocks(view)
            combo = prefs._combos["appearance.color_scheme"]
            for name in schemes.SCHEMES:
                with self.subTest(name):
                    combo.set_active_id(name)             # como al elegir en la lista
                    pump(0.6)
                    expected = schemes.values(name)
                    self.assertEqual(self.app.prefs.get("appearance.color_scheme"), name)
                    for view in (first, second):
                        # VTE solo dibuja la pestaña visible: se muestra cada una.
                        nb = self.win.tabs.notebook
                        nb.set_current_page(nb.page_num(view))
                        pump(0.3)
                        self.assertEqual(painted_palette(view.terminal), expected["palette"])
                        self.assertEqual(painted_background(view.terminal),
                                         expected["background"])
                        t = view.terminal
                        self.assertEqual(view.style.foreground.to_string(),
                                         schemes_rgb(expected["foreground"]))
                        self.assertEqual(view.style.cursor.to_string(),
                                         schemes_rgb(expected["cursor"]))
                        self.assertEqual(view.style.highlight.to_string(),
                                         schemes_rgb(expected["selection_background"]))
                        self.assertIsNotNone(t)
                    # Controles de Preferencias y vista previa
                    self.assertEqual([hex_of(b) for b in prefs._palette_buttons],
                                     expected["palette"])
                    self.assertEqual(hex_of(prefs._scheme_buttons["background"]),
                                     expected["background"])
                    self.assertEqual(prefs._scheme_preview.scheme, expected)
                    # Prompt (perfil predefinido): colores del esquema
                    nb.set_current_page(nb.page_num(first))
                    pump(0.2)
                    first.run_command("true")
                    self.ready(first)
                    html = first.terminal.get_text_format(Vte.Format.HTML).lower()
                    last = [l for l in html.split("\n") if "proyecto" in l][-1]
                    self.assertIn(expected["prompt_path"], last)
        finally:
            prefs.destroy()
            self.win.close_tab(second)
            pump(0.5)

    def test_12_editing_a_color_switches_to_custom_keeping_the_rest(self):
        view = self.view()
        self.show_blocks(view)
        prefs = self.app.show_preferences(self.win, "appearance")
        pump(0.5)
        try:
            prefs._combos["appearance.color_scheme"].set_active_id("dracula")
            pump(0.4)
            button = prefs._palette_buttons[1]
            rgba = Gdk.RGBA()
            rgba.parse(CUSTOM["palette"][1])
            button.set_rgba(rgba)
            button.emit("color-set")                    # como al elegir en el diálogo
            pump(0.4)
            rgba.parse(CUSTOM["background"])
            prefs._scheme_buttons["background"].set_rgba(rgba)
            prefs._scheme_buttons["background"].emit("color-set")
            pump(0.6)
            self.assertEqual(self.app.prefs.get("appearance.color_scheme"), "custom")
            self.assertEqual(prefs._combos["appearance.color_scheme"].get_active_id(), "custom")
            stored = self.app.prefs.get("appearance.custom_scheme")
            self.assertEqual(stored, dict(CUSTOM, cursor_foreground=CUSTOM["background"]))
            self.assertEqual(painted_palette(view.terminal), CUSTOM["palette"])
            self.assertEqual(painted_background(view.terminal), CUSTOM["background"])
        finally:
            prefs.destroy()
            pump(0.2)

    def test_13_theme_and_font_are_independent(self):
        p = self.app.prefs
        p.set("appearance.color_scheme", "nord")
        font_before = self.view().terminal.get_font().to_string()
        p.set("appearance.theme", "light")
        pump(0.3)
        self.assertEqual(self.view().style.background.to_string(), schemes_rgb("#2e3440"))
        p.set("appearance.color_scheme", "cmd")
        pump(0.3)
        self.assertEqual(self.view().terminal.get_font().to_string(), font_before)
        self.assertEqual(p.get("appearance.font_profile"), "standard")
        p.set("appearance.font_profile", "cmd")
        p.set("appearance.color_scheme", "dracula")
        pump(0.3)
        self.assertEqual(p.get("appearance.font_profile"), "cmd")
        self.assertEqual(self.view().terminal.get_font().get_family(), "PxPlus IBM EGA 8x14")
        p.set("appearance.font_profile", "standard")
        p.set("appearance.theme", "dark")
        pump(0.3)

    def test_14_scheme_change_redraws_prompt_keeping_typed_text(self):
        view = self.view()
        self.app.prefs.set("appearance.color_scheme", "nexo-dark")
        self.app.prefs.set("prompt.profile", "minimal")
        pump(0.5)
        self.clear_and_type(view, "ls -la")
        self.app.prefs.set("appearance.color_scheme", "dracula")
        pump(0.8)
        self.assertEqual(lines(view), ["proyecto❯ ls -la"])
        html = view.terminal.get_text_format(Vte.Format.HTML).lower()
        self.assertIn(schemes.SCHEMES["dracula"]["prompt_path"], html)
        self.assertIs(view.readiness(), State.EDITING)
        view.terminal.feed_child(b"\x15")
        self.ready(view)

    def test_99_leave_settings_for_restart(self):
        """Deja guardados un prompt y un esquema personalizado para la fase 2."""
        p = self.app.prefs
        p.set("prompt.profile", "custom")
        p.set("prompt.user_text", "persistente")
        p.set("prompt.show_host", False)
        p.set("prompt.path_style", "base")
        p.set("prompt.symbol", "»")
        p.set("prompt.two_lines", False)
        p.set("appearance.custom_scheme", CUSTOM)
        p.set("appearance.color_scheme", "custom")
        p.flush()
        self.assertTrue((_TMP / "config" / "nexoterminal" / "preferences.json").is_file())


def schemes_rgb(hex_color):
    rgba = Gdk.RGBA()
    rgba.parse(hex_color)
    return rgba.to_string()


@unittest.skipUnless(HAS_DISPLAY and PHASE == "2", "fase 2 con sesión gráfica")
class Beta5RestartTest(_AppCase):
    def test_settings_survive_restart(self):
        view = self.view()
        self.assertEqual(self.app.prefs.get("prompt.profile"), "custom")
        self.assertEqual(lines(view)[-1].rstrip(), "persistente:proyecto»")
        self.assertEqual(self.app.prefs.get("appearance.color_scheme"), "custom")
        self.show_blocks(view)
        self.assertEqual(painted_palette(view.terminal), CUSTOM["palette"])
        self.assertEqual(painted_background(view.terminal), CUSTOM["background"])
        prefs = self.app.show_preferences(self.win, "appearance")
        pump(0.5)
        self.assertEqual([hex_of(b) for b in prefs._palette_buttons], CUSTOM["palette"])
        self.assertEqual(prefs._combos["appearance.color_scheme"].get_active_id(), "custom")
        prefs.destroy()
        pump(0.2)


def _walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _walk(child)


if __name__ == "__main__":
    unittest.main()
