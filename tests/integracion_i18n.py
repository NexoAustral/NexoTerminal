# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3.2 — la interfaz real en inglés y en español (GTK, VTE y Bash reales).

Lo lanza ``test_i18n.py`` en un servidor X privado (Xephyr), en fases que
comparten la configuración temporal ``NEXO_I18N_DIR`` (cada fase es un
NexoTerminal nuevo, es decir, un reinicio):

- ``en``: instalación nueva → inglés aunque el sistema esté en español; nada se
  escribe al iniciar; ningún texto en español; nada cortado; la terminal
  conserva el entorno regional original; el usuario elige «Español» en
  Preferencias: se guarda, se avisa del reinicio y no se cierra ni cambia nada;
- ``es``: tras reiniciar, toda la interfaz en español (los textos aprobados de
  la beta.5); ningún texto original en inglés sin traducir; nada cortado; el
  usuario elige «Idioma del sistema»;
- ``system-es`` / ``system-de``: el idioma del sistema (``LANG``) decide: español
  con catálogo; alemán sin catálogo → inglés (respaldo).

Con ``NEXO_I18N_SHOTS`` guarda capturas de las ventanas principales. Nunca se
automatiza el escritorio: solo se usa la API de GTK dentro del proceso.
"""

import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = Path(os.environ.get("NEXO_I18N_DIR") or tempfile.mkdtemp(prefix="nexoterminal-i18n-"))
PHASE = os.environ.get("NEXO_I18N_PHASE", "en")
SHOTS = os.environ.get("NEXO_I18N_SHOTS", "")
for _name, _sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                    ("XDG_RUNTIME_DIR", "run"), ("XDG_CACHE_HOME", "cache")):
    os.environ[_name] = str(_TMP / _sub)
    os.makedirs(os.environ[_name], mode=0o700, exist_ok=True)
os.environ["HISTFILE"] = str(_TMP / "bash_history")
os.environ.pop("NEXOTERMINAL_LANGUAGE", None)
# Entorno regional del «sistema» antes de que NexoTerminal toque nada.
LOCALE_VARS = ("LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES")
ORIGINAL = {name: os.environ.get(name) for name in LOCALE_VARS}

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402

from nexoterminal import dialogs, i18n  # noqa: E402
from nexoterminal.application import NexoTerminalApplication, sanitize_environment  # noqa: E402
from nexoterminal.launcher_editor import LauncherEditor  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY"))
CONFIG = _TMP / "config" / "nexoterminal" / "preferences.json"
WORK = _TMP / "proyecto"

# Textos en español que no deben aparecer en la interfaz inglesa (salvo nombres propios).
SPANISH = re.compile(r"[áéíóúÁÉÍÓÚñÑ¿¡«»]|\b(de|del|las?|los|el|una?|para|con|sin|pestañas?|"
                     r"carpetas?|ventanas?|accesos?|atajos?|historial|buscar|copiar|pegar|"
                     r"limpiar|nuevo|nueva|cerrar|guardar|eliminar|configuración|preferencias|"
                     r"apariencia|interfaz|directorio)\b", re.I)
PROPER_NAMES = ("CMD Clásico", "Español")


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


def _po_pairs():
    """{msgid: msgstr} del catálogo español (lector mínimo, sin contexto)."""
    import ast
    pairs, cur, fields = {}, None, {}
    for line in (ROOT / "po" / "es.po").read_text(encoding="utf-8").splitlines() + [""]:
        if not line.strip():
            if fields.get("msgid") and "msgctxt" not in fields:
                pairs[fields["msgid"]] = fields.get("msgstr", fields.get("msgstr[1]", ""))
            fields, cur = {}, None
            continue
        if line.startswith("#"):
            continue
        m = re.match(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d\])?) (".*")$', line)
        if m:
            cur = m.group(1)
            fields[cur] = ast.literal_eval(m.group(2))
        elif line.startswith('"') and cur:
            fields[cur] += ast.literal_eval(line)
    return pairs


PAIRS = _po_pairs()
# Originales en inglés cuya traducción es distinta: no deben verse en español.
ENGLISH_ONLY = {k for k, v in PAIRS.items() if v != k and len(k) > 3}
UI_TEXTS = set(PAIRS) | set(PAIRS.values())


def collect(widget, out=None):
    """Todos los textos visibles o de ayuda de un árbol de widgets."""
    out = [] if out is None else out
    tip = widget.get_tooltip_text()
    if tip:
        out.append(tip)
    if isinstance(widget, Gtk.Label):
        out.append(widget.get_text())
    if isinstance(widget, Gtk.Window) and widget.get_title():
        out.append(widget.get_title())
    if isinstance(widget, Gtk.HeaderBar) and widget.get_title():
        out.append(widget.get_title())
    if isinstance(widget, Gtk.Entry) and widget.get_placeholder_text():
        out.append(widget.get_placeholder_text())
    if isinstance(widget, Gtk.ModelButton) and widget.props.text:
        out.append(widget.props.text)
    if isinstance(widget, Gtk.ComboBox) and widget.get_model() is not None:
        model = widget.get_model()
        out.extend(str(row[0]) for row in model if row[0])
    if isinstance(widget, Gtk.TreeView) and widget.get_model() is not None:
        for column in widget.get_columns():
            if column.get_title():
                out.append(column.get_title())
        for row in widget.get_model():
            out.extend(str(v) for v in row if isinstance(v, str) and v)
    if isinstance(widget, Gtk.Stack):
        for child in widget.get_children():
            title = widget.child_get_property(child, "title")
            if title:
                out.append(title)
    if isinstance(widget, Gtk.MenuItem) and widget.get_label():
        out.append(widget.get_label())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            collect(child, out)
    return out


def _strip(text):
    """Texto sin el atajo añadido («Copiar  (Ctrl+Mayús+C)») ni puntos suspensivos."""
    return re.sub(r"\s+\([^)]*\)$", "", text.split("\n")[0]).strip()


def clipped_labels(widget, out=None, data=frozenset()):
    """Etiquetas de interfaz cortadas (con «…») o con menos espacio del que piden.

    ``data``: nombres de accesos y favoritos. Son datos editables y el diseño
    aprobado los acorta con «…» si son largos (la ayuda emergente los muestra
    completos): se informa de ellos, pero no son un fallo."""
    out = [] if out is None else out
    if isinstance(widget, Gtk.Label) and widget.get_mapped() and widget.get_text():
        text = widget.get_text()
        alloc = widget.get_allocation()
        if widget.get_ellipsize() != 0:
            # Elidir es legítimo para datos (rutas, órdenes, nombres de pestaña);
            # nunca para un texto propio de la interfaz.
            if widget.get_layout().is_ellipsized() and text in UI_TEXTS:
                if text in data:
                    sys.stderr.write(f"\n[{PHASE}] dato acortado por diseño: «{text}»\n")
                else:
                    out.append(f"«{text}» cortado con …")
        else:
            minimum = widget.get_preferred_width()[0]
            height = widget.get_preferred_height_for_width(max(alloc.width, 1))[0]
            if alloc.width + 1 < minimum or alloc.height + 1 < height:
                out.append(f"«{text}» {alloc.width}x{alloc.height} < {minimum}x{height}")
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            clipped_labels(child, out, data)
    return out


def save_shot(widget, name):
    if not SHOTS:
        return
    pump(0.4)
    gdkwin = widget.get_window()
    path = Path(SHOTS) / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    pb = Gdk.pixbuf_get_from_window(gdkwin, 0, 0, gdkwin.get_width(), gdkwin.get_height())
    pb.savev(str(path), "png", [], [])


def save_screen(name):
    """Pantalla completa del servidor X privado (para menús en ventanas aparte)."""
    if not SHOTS:
        return
    pump(0.4)
    root = Gdk.get_default_root_window()
    pb = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
    pb.savev(str(Path(SHOTS) / f"{name}.png"), "png", [], [])


class _AppCase(unittest.TestCase):
    language = "en"

    @classmethod
    def setUpClass(cls):
        sanitize_environment()
        cls._orig = {n: getattr(dialogs, n) for n in ("confirm", "ask", "error", "info")}
        dialogs.confirm = dialogs.ask = lambda *_a, **_k: True
        dialogs.error = dialogs.info = lambda *_a, **_k: None
        cls.existed_before = CONFIG.exists()
        cls.app = NexoTerminalApplication(unique=False)
        cls.app.register(None)
        cls.app.hold()
        WORK.mkdir(exist_ok=True)
        cls.win = cls.app.open_window(str(WORK))
        cls.win.set_default_size(1000, 640)
        cls.win.present()
        assert wait_until(lambda: cls.win.tabs.current().readiness() is State.READY, 20)
        cls.written_at_start = CONFIG.exists() and not cls.existed_before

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

    # -- utilidades -----------------------------------------------------------
    def all_texts(self):
        """Ventana principal, menús emergentes, Preferencias (todas las páginas),
        historial y editor de accesos."""
        win = self.win
        texts = collect(win)
        for name in ("projects", "launchers", "settings"):
            win.open_popover(name)
            pump(0.3)
            popover = self.open_popover()
            self.assertIsNotNone(popover, name)
            texts += collect(popover)
            popover.popdown()
            pump(0.2)
        prefs = self.app.show_preferences(win)
        pump(0.3)
        texts += collect(prefs)
        prefs.destroy()
        editor = LauncherEditor(win, None)
        texts += collect(editor)
        editor.destroy()
        win.show_history()
        pump(0.5)
        texts += collect(win._history_window)
        win._history_window.destroy()
        texts += self.context_menu_texts()
        return [t for t in texts if t and t.strip()]

    def open_popover(self):
        for button in self.win.sidebar.buttons.values():
            if getattr(button, "popover", None) is not None:
                return button.popover
        return self.win._floating_popover

    def context_menu_texts(self, shot=None):
        """Menú contextual del terminal (el mismo código que el clic derecho)."""
        terminal = self.win.tabs.current().terminal

        class Click:                              # evento de clic derecho
            type = Gdk.EventType.BUTTON_PRESS
            button = 3

        def show(menu, _event):                   # sin puntero real: junto al terminal
            menu.popup_at_widget(terminal, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.NORTH_WEST,
                                 None)
        original = Gtk.Menu.popup_at_pointer
        Gtk.Menu.popup_at_pointer = show
        try:
            self.assertTrue(self.win._on_terminal_button(terminal, Click()))
        finally:
            Gtk.Menu.popup_at_pointer = original
        pump(0.4)
        menus = Gtk.Menu.get_for_attach_widget(terminal)
        self.assertTrue(menus, "menú contextual")
        texts = []
        for menu in menus:
            texts += collect(menu)
        self.assertGreaterEqual(len(texts), 12)
        if shot:
            save_screen(shot)
        for menu in menus:
            menu.popdown()
            menu.deactivate()
        pump(0.3)
        return texts

    def check_layout(self, toplevel, where):
        from nexoterminal import favorites, launchers
        data = {launchers.display_name(x) for x in self.app.launchers.items()}
        data |= {favorites.display_name(x) for x in self.app.favorites.directories()}
        problems = clipped_labels(toplevel, data=frozenset(data))
        self.assertEqual(problems, [], f"textos cortados en {where}")

    def preferences_pages(self, shots=()):
        """Recorre todas las páginas de Preferencias comprobando el diseño."""
        prefs = self.app.show_preferences(self.win)
        prefs.resize(760, 560)
        pump(0.5)
        try:
            for name in [child.get_name() or "" for child in prefs.stack.get_children()] or []:
                pass
            for name in ("appearance", "terminal", "shortcuts", "interface", "completion",
                         "prompt", "launchers", "favorites"):
                prefs.stack.set_visible_child_name(name)
                pump(0.3)
                self.check_layout(prefs, f"Preferencias › {name}")
                if name in shots:
                    save_shot(prefs, f"{self.language}-preferencias-{name}")
            minimum = prefs.get_preferred_size()[0]
            sys.stderr.write(f"\n[{self.language}] Preferencias: tamaño mínimo "
                             f"{minimum.width}x{minimum.height} px\n")
            self.assertLessEqual(minimum.width, 1100)
            self.assertLessEqual(minimum.height, 760)
        finally:
            prefs.destroy()
            pump(0.2)

    def terminal_locale(self):
        """Variables regionales que ve el shell de una pestaña."""
        view = self.win.tabs.current()
        out = _TMP / f"locale-{PHASE}.txt"
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, 10))
        fmt = "|".join("%s" for _v in LOCALE_VARS)
        args = " ".join(f'"${{{v}-unset}}"' for v in LOCALE_VARS)
        view.run_command(f"printf '{fmt}\\n' {args} > {out}")
        self.assertTrue(wait_until(lambda: out.exists() and out.read_text().endswith("\n"), 10))
        return dict(zip(LOCALE_VARS, out.read_text().rstrip("\n").split("|")))

    def expected_locale(self):
        return {name: ORIGINAL[name] if ORIGINAL[name] is not None else "unset"
                for name in LOCALE_VARS}


@unittest.skipUnless(HAS_DISPLAY and PHASE == "en", "fase en con sesión gráfica")
class EnglishInterfaceTest(_AppCase):
    language = "en"

    def test_01_new_install_is_english_and_writes_nothing(self):
        self.assertEqual(self.app.language, "en")
        self.assertEqual(self.app.prefs.get("interface.language"), "en")
        self.assertFalse(self.written_at_start, "una instalación nueva no escribe al iniciar")
        sys.stderr.write(f"\n[en] idioma del sistema de la prueba: LANG={ORIGINAL['LANG']} "
                         f"LANGUAGE={ORIGINAL['LANGUAGE']}\n")
        statusbar = self.win.statusbar
        self.assertEqual(statusbar.tabs.get_text(), "1 tab")
        self.win.notify("Ready")
        self.assertEqual(statusbar.text, "Ready")

    def test_02_no_spanish_text_anywhere(self):
        found = []
        for text in self.all_texts():
            cleaned = text
            for name in PROPER_NAMES + (str(WORK), str(_TMP)):
                cleaned = cleaned.replace(name, "")
            # Símbolos sueltos (p. ej. «»» como símbolo del prompt) no son texto.
            if not re.search(r"[^\W\d_]{2}", cleaned):
                continue
            if SPANISH.search(cleaned) and not cleaned.startswith("cd -- "):
                found.append(text)
        self.assertEqual(sorted(set(found)), [], "textos en español en la interfaz inglesa")

    def test_03_layout_not_clipped(self):
        self.win.new_tab(str(WORK))
        pump(0.5)
        self.check_layout(self.win, "ventana principal")
        save_shot(self.win, "en-ventana-principal")
        self.win.open_popover("launchers")
        pump(0.4)
        popover = self.open_popover()
        self.check_layout(popover, "accesos rápidos")
        save_shot(self.win, "en-accesos-rapidos")
        popover.popdown()
        pump(0.2)
        self.context_menu_texts(shot="en-menu-contextual")
        self.preferences_pages(shots=("appearance", "terminal", "interface", "prompt"))
        self.win.close_tab(self.win.tabs.current())
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == 1, 10))
        pump(0.5)

    def test_04_terminal_keeps_system_locale(self):
        self.assertEqual(os.environ.get("LANGUAGE"), "en")       # textos propios de GTK
        self.assertEqual(self.terminal_locale(), self.expected_locale())

    def test_05_choose_spanish_saves_and_asks_for_restart(self):
        view = self.win.tabs.current()
        pid = view.session.pid
        prefs = self.app.show_preferences(self.win, "interface")
        pump(0.4)
        try:
            combo = prefs._combos["interface.language"]
            ids = [row[1] for row in combo.get_model()]
            labels = [row[0] for row in combo.get_model()]
            system = i18n.language_name(i18n.resolve("system"))
            self.assertEqual(ids, ["en", "es", "system"])
            self.assertEqual(labels, ["English (Default)", "Español",
                                      f"System language ({system})"])
            self.assertIn("starts", prefs._language_note.get_text())
            self.assertFalse(prefs._language_bar.get_visible())     # nada pendiente
            save_shot(prefs, "en-preferencias-idioma")
            combo.set_active_id("es")
            pump(0.3)
            self.assertEqual(self.app.prefs.get("interface.language"), "es")
            # Aviso amarillo y botón verde, justo debajo del selector.
            self.assertTrue(prefs._language_bar.get_mapped())
            self.assertEqual(prefs._language_warning.get_text(),
                             "Restart required to apply the selected language.")
            self.assertTrue(prefs._language_restart.get_mapped())
            self.check_layout(prefs, "aviso de reinicio")
            save_shot(prefs, "en-preferencias-idioma-reinicio")
        finally:
            prefs.destroy()
        self.app.prefs.flush()
        self.assertIn('"language": "es"', CONFIG.read_text())
        # Nada se cierra ni cambia hasta reiniciar: misma sesión, misma interfaz.
        self.assertEqual(self.app.language, "en")
        self.assertIs(self.win.tabs.current(), view)
        self.assertEqual(view.session.pid, pid)
        self.assertTrue(wait_until(lambda: view.readiness() is State.READY, 5))
        self.assertEqual(self.win.statusbar.tabs.get_text(), "1 tab")


@unittest.skipUnless(HAS_DISPLAY and PHASE == "es", "fase es con sesión gráfica")
class SpanishInterfaceTest(_AppCase):
    language = "es"

    def test_01_restart_applies_spanish(self):
        self.assertEqual(self.app.language, "es")
        self.assertEqual(self.win.statusbar.tabs.get_text(), "1 pestaña")
        self.win.notify("Ready")
        self.assertEqual(self.win.statusbar.text, "Listo")
        tips = {b.get_tooltip_text().split("  (")[0]
                for b in self.win.sidebar.buttons.values() if b.get_tooltip_text()}
        for text in ("Nueva terminal", "Copiar", "Pegar", "Buscar", "Historial de comandos",
                     "Proyectos y directorios favoritos", "Accesos rápidos", "Configuración"):
            self.assertIn(text, tips)

    def test_02_everything_translated(self):
        untranslated = sorted({t for t in self.all_texts()
                               if t in ENGLISH_ONLY or _strip(t) in ENGLISH_ONLY})
        self.assertEqual(untranslated, [], "textos originales en inglés sin traducir")

    def test_03_approved_spanish_texts(self):
        texts = set(self.all_texts())
        for expected in ("Apariencia", "Atajos de teclado", "Interfaz", "Autocompletado",
                         "Esquema de colores", "Perfil tipográfico", "Restaurar valores "
                         "predeterminados…", "Importar…", "Exportar…", "Cerrar",
                         "Copiar al seleccionar", "Pegar con el botón central",
                         "Idioma de la interfaz", "Español", "English (predeterminado)",
                         "Insertar", "Historial de comandos", "Buscar…",
                         "Eliminar historial de desplazamiento", "Renombrar pestaña…",
                         "Nuevo acceso…", "Administrar…", "Tamaño del texto"):
            self.assertIn(expected, texts)

    def test_04_layout_not_clipped(self):
        self.win.new_tab(str(WORK))
        pump(0.5)
        self.check_layout(self.win, "ventana principal")
        save_shot(self.win, "es-ventana-principal")
        self.win.open_popover("launchers")
        pump(0.4)
        popover = self.open_popover()
        self.check_layout(popover, "accesos rápidos")
        save_shot(self.win, "es-accesos-rapidos")
        popover.popdown()
        pump(0.2)
        self.context_menu_texts(shot="es-menu-contextual")
        self.preferences_pages(shots=("appearance", "terminal", "interface", "prompt"))
        self.win.close_tab(self.win.tabs.current())
        self.assertTrue(wait_until(lambda: self.win.tabs.count() == 1, 10))
        pump(0.5)

    def test_05_terminal_keeps_system_locale(self):
        self.assertEqual(os.environ.get("LANGUAGE"), "es")
        self.assertEqual(self.terminal_locale(), self.expected_locale())

    def test_06_choose_system_language(self):
        prefs = self.app.show_preferences(self.win, "interface")
        pump(0.4)
        try:
            combo = prefs._combos["interface.language"]
            labels = [row[0] for row in combo.get_model()]
            self.assertEqual(labels[:2], ["English (predeterminado)", "Español"])
            self.assertTrue(labels[2].startswith("Idioma del sistema ("))
            self.assertTrue(prefs._language_note.get_text().startswith("El idioma se aplica"))
            self.assertFalse(prefs._language_bar.get_visible())
            save_shot(prefs, "es-preferencias-idioma")
            combo.set_active_id("system")
        finally:
            prefs.destroy()
        self.app.prefs.flush()
        self.assertIn('"language": "system"', CONFIG.read_text())


@unittest.skipUnless(HAS_DISPLAY and PHASE.startswith("system-"), "fase de idioma del sistema")
class SystemLanguageTest(_AppCase):
    def test_01_system_language_decides(self):
        expected = "es" if PHASE == "system-es" else "en"
        self.assertEqual(self.app.prefs.get("interface.language"), "system")
        self.assertEqual(self.app.language, expected)
        self.assertEqual(self.win.statusbar.tabs.get_text(),
                         "1 pestaña" if expected == "es" else "1 tab")
        prefs = self.app.show_preferences(self.win, "interface")
        pump(0.4)
        try:
            label = [row[0] for row in prefs._combos["interface.language"].get_model()][2]
            self.assertEqual(label, "Idioma del sistema (Español)" if expected == "es"
                             else "System language (English)")
        finally:
            prefs.destroy()

    def test_02_terminal_keeps_system_locale(self):
        locale = self.terminal_locale()
        self.assertEqual(locale, self.expected_locale())
        self.assertEqual(locale["LANG"], "es_CL.UTF-8" if PHASE == "system-es" else "de_DE.UTF-8")


@unittest.skipUnless(HAS_DISPLAY and PHASE.startswith("nueva-"), "fase de instalación nueva")
class NewInstallRestartTest(_AppCase):
    """0.3.0-beta.7: una instalación nueva que crea un acceso y cierra la ventana
    (window.json) sigue en inglés al volver a abrirse."""

    def test_01_still_english(self):
        self.assertEqual(self.app.language, "en")
        state = _TMP / "state" / "nexoterminal" / "window.json"
        if PHASE == "nueva-1":
            self.assertFalse(CONFIG.exists())
            from nexoterminal.launchers import Launcher
            self.app.launchers.add(Launcher(name="Mine", command="echo mine"))
            self.assertTrue((CONFIG.parent / "launchers.json").exists())
        else:
            self.assertTrue(state.exists(), "window.json escrito al cerrar")
            self.assertTrue(CONFIG.exists(), "constancia del idioma junto a esos datos")
            data = json.loads(CONFIG.read_text())
            self.assertNotEqual(data["preferences"].get("interface", {}).get("language"), "es")
            self.assertEqual(self.win.statusbar.tabs.get_text(), "1 tab")


if __name__ == "__main__":
    unittest.main()
