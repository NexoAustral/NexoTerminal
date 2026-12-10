# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Pruebas unitarias de la lógica sin interfaz."""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from nexoterminal import keybindings, paths, procinfo  # noqa: E402
from nexoterminal.config import Config  # noqa: E402
from nexoterminal.session import logical_directory  # noqa: E402
from nexoterminal.theme import Theme  # noqa: E402


class PathsTest(unittest.TestCase):
    def test_xdg_defaults_and_override(self):
        old = os.environ.pop("XDG_CONFIG_HOME", None)
        try:
            self.assertEqual(paths.config_dir(), paths.Path.home() / ".config" / "nexoterminal")
            os.environ["XDG_CONFIG_HOME"] = "/tmp/xdgtest"
            self.assertEqual(str(paths.config_dir()), "/tmp/xdgtest/nexoterminal")
            os.environ["XDG_CONFIG_HOME"] = "relativa"   # inválida según la especificación
            self.assertEqual(paths.config_dir(), paths.Path.home() / ".config" / "nexoterminal")
        finally:
            os.environ.pop("XDG_CONFIG_HOME", None)
            if old is not None:
                os.environ["XDG_CONFIG_HOME"] = old
        self.assertEqual(paths.data_dir().name, "nexoterminal")
        self.assertEqual(paths.cache_dir().name, "nexoterminal")

    def test_display_path(self):
        home = str(paths.Path.home())
        self.assertEqual(paths.display_path(home), "~")
        self.assertEqual(paths.display_path(home + "/x/y"), "~/x/y")
        self.assertEqual(paths.display_path(home + "x"), home + "x")
        self.assertEqual(paths.display_path("/proyectos"), "/proyectos")


class ConfigTest(unittest.TestCase):
    def test_defaults_file(self):
        cfg = Config.load_defaults()
        self.assertEqual(cfg.get("appearance.theme"), "dark")
        self.assertEqual(cfg.get("sidebar.position"), "left")
        self.assertIsNone(cfg.get("no.existe"))
        favs = cfg.favorites()
        self.assertIn("/proyectos", [f.path for f in favs])
        self.assertIn(str(paths.Path.home()), [f.path for f in favs])

    def test_malformed_favorites_ignored(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"favorites": [{"name": "ok", "path": "/tmp"}, {"name": "sin ruta"}, 3]}, fh)
        try:
            favs = Config.load_defaults(fh.name).favorites()
            self.assertEqual([f.path for f in favs], ["/tmp"])
        finally:
            os.unlink(fh.name)

    def test_get_returns_copy(self):
        cfg = Config.load_defaults()
        cfg.get("appearance")["theme"] = "x"
        self.assertEqual(cfg.get("appearance.theme"), "dark")


class ThemeTest(unittest.TestCase):
    def test_dark_theme(self):
        theme = Theme.load("dark")
        self.assertEqual(len(theme.terminal["palette"]), 16)
        css = theme.css()
        self.assertNotIn("$", css)          # todas las variables sustituidas
        self.assertIn(".nexo-sidebar", css)


class KeybindingsTest(unittest.TestCase):
    def test_gnome_terminal_defaults(self):
        table = {a: accels for a, accels, _ in keybindings.SHORTCUTS}
        self.assertEqual(table["win.copy"], ["<Ctrl><Shift>c"])
        self.assertEqual(table["win.paste"], ["<Ctrl><Shift>v"])
        # Etapa 3.1: Ctrl+T pedido por el usuario, además del de GNOME Terminal.
        self.assertEqual(table["win.new-tab"], ["<Ctrl>t", "<Ctrl><Shift>t"])
        self.assertEqual(table["win.close-tab"], ["<Ctrl><Shift>w"])
        self.assertEqual(table["win.find"], ["<Ctrl><Shift>f"])
        self.assertEqual(table["win.switch-tab(1)"], ["<Alt>1"])

    def test_no_duplicate_accels(self):
        seen = {}
        for action, accels, _ in keybindings.SHORTCUTS:
            for accel in accels:
                self.assertNotIn(accel.lower(), seen, f"{accel} repetido en {action}")
                seen[accel.lower()] = action


class LogicalDirectoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.real = os.path.join(self.tmp, "real")
        os.makedirs(os.path.join(self.real, "sub"))
        self.link = os.path.join(self.tmp, "enlace")
        os.symlink(self.real, self.link)

    def test_title_validated_against_proc(self):
        title = f"user@host: {self.link}"
        self.assertEqual(logical_directory(self.real, title, ""), self.link)
        # Un título que no corresponde al directorio real se ignora
        self.assertEqual(logical_directory(self.real, "user@host: /usr", ""), self.real)

    def test_previous_logical_prefix(self):
        physical = os.path.join(self.real, "sub")
        self.assertEqual(logical_directory(physical, "", self.link), os.path.join(self.link, "sub"))

    def test_fallback_physical(self):
        self.assertEqual(logical_directory(self.real, "vim", ""), self.real)
        self.assertEqual(logical_directory("", "", "/prev"), "/prev")


class ProcinfoTest(unittest.TestCase):
    def test_self(self):
        self.assertTrue(procinfo.is_alive(os.getpid()))
        self.assertFalse(procinfo.is_alive(0))
        self.assertEqual(procinfo.process_cwd(os.getpid()), os.getcwd())
        self.assertTrue(procinfo.process_name(os.getpid()))
        self.assertEqual(procinfo.process_name(-5), "")


if __name__ == "__main__":
    unittest.main()
