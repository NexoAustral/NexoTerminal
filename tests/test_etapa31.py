# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3.1 — refinamiento de la experiencia de uso.

Pruebas unitarias aquí; las de VTE/Bash reales (integracion_etapa31.py) se
lanzan en un subproceso, como las de las etapas anteriores.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Pango  # noqa: E402

from nexoterminal import appearance, keybindings, preferences, prompt, statusbar  # noqa: E402
from nexoterminal import storage  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


class PromptWithoutFakePathsTest(unittest.TestCase):
    def test_no_windows_paths_anywhere(self):
        self.assertNotIn("cmd", prompt.PROFILES)
        self.assertNotIn("dos", prompt.PATH_STYLES)
        source = (ROOT / "src/nexoterminal/prompt.py").read_text()
        self.assertNotIn('"C:"', source)
        for name, spec in prompt.PRESETS.items():
            for style in prompt.PATH_STYLES:
                lines = prompt.preview(prompt.customize(spec, path_style=style), cwd="/usr/share")
                text = "".join(t for line in lines for t, _c in line)
                self.assertNotIn("C:", text, (name, style))
                self.assertNotIn("\\", text, (name, style))

    def test_migration_from_cmd_retro(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "preferences.json"
        storage.write_json_atomic(path, {"version": 2, "preferences": {
            "prompt": {"profile": "cmd", "path_style": "dos", "symbol": ">"},
            "appearance": {"font_profile": "cmd"}}})
        prefs = preferences.Preferences({}, path)
        prefs.load()
        self.assertEqual(prefs.rejected_keys, [])
        self.assertEqual(prefs.get("prompt.profile"), "original")
        self.assertEqual(prefs.get("prompt.path_style"), "short")
        self.assertEqual(prefs.get("prompt.symbol"), ">")             # se conserva
        self.assertEqual(prefs.get("appearance.font_profile"), "cmd")  # la tipografía sigue
        stored = json.loads(path.read_text())
        self.assertEqual(stored["version"], preferences.SCHEMA_VERSION)
        self.assertTrue((tmp / "preferences.json.v2.bak").exists())

    def test_invalid_values_rejected(self):
        prefs = preferences.Preferences({}, Path(tempfile.mkdtemp()) / "p.json")
        for key, value in (("prompt.profile", "cmd"), ("prompt.path_style", "dos")):
            with self.assertRaises(ValueError):
                prefs.set(key, value)


class ShortcutsTest(unittest.TestCase):
    def test_ctrl_t_default_and_new_window(self):
        table = {a: accels for a, accels, _l in keybindings.SHORTCUTS}
        self.assertEqual(table["win.new-tab"], ["<Ctrl>t", "<Ctrl><Shift>t"])
        self.assertEqual(table["win.new-window"], ["<Ctrl><Shift>n"])
        self.assertEqual(keybindings.find_conflicts(keybindings.effective()), [])

    def test_ctrl_letter_only_allowed_as_default(self):
        table = keybindings.effective()
        self.assertEqual(keybindings.check_accel("win.new-tab", "<Ctrl>t", table), "")
        self.assertIn("carácter de control",
                      keybindings.check_accel("win.find", "<Ctrl>r", table))
        self.assertNotEqual(keybindings.check_accel("win.copy", "<Ctrl>t", table), "")

    def test_control_char_detection(self):
        ctrl, shift = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK
        self.assertTrue(keybindings.is_control_char_accel(Gdk.KEY_t, ctrl))
        self.assertTrue(keybindings.is_control_char_accel(Gdk.KEY_T, ctrl))
        self.assertFalse(keybindings.is_control_char_accel(Gdk.KEY_t, ctrl | shift))
        self.assertFalse(keybindings.is_control_char_accel(Gdk.KEY_t, 0))
        self.assertFalse(keybindings.is_control_char_accel(Gdk.KEY_Page_Up, ctrl))

    def test_labels(self):
        # Etapa 3.2: SHORTCUTS guarda el original en inglés; se muestra traducido.
        labels = {a: l for a, _k, l in keybindings.effective()}
        self.assertEqual(labels["win.clear"], "Limpiar pantalla")
        self.assertEqual(labels["win.clear-scrollback"], "Eliminar historial de desplazamiento")
        self.assertEqual(keybindings.action_label("win.clear"), "Limpiar pantalla")


class PixelFontTest(unittest.TestCase):
    FONT = "PxPlus IBM EGA 8x14"

    @classmethod
    def setUpClass(cls):
        from nexoterminal import fonts
        fonts.register_bundled_fonts()

    def test_only_the_approved_font(self):
        self.assertEqual([n for n, _s in appearance.CMD_FONTS], [self.FONT])
        self.assertEqual(appearance.pixel_font_cell(self.FONT), (8, 14))
        self.assertEqual(appearance.pixel_font_cell("Liberation Mono"), (0, 0))

    def test_sizes_snap_to_whole_multiples_of_native_em(self):
        # Em de 16 px → carácter de 8×14 px; 32 px → 16×28 (ver appearance.py).
        px = appearance.pixel_font_px
        self.assertEqual(px(self.FONT, 10.5, 96), 16)      # carácter de 14 px a 96 ppp
        self.assertEqual(px(self.FONT, 21, 96), 32)        # carácter de 28 px a 96 ppp
        self.assertEqual(px(self.FONT, 11, 96), 16)
        self.assertEqual(px(self.FONT, 12, 96), 16)
        self.assertEqual(px(self.FONT, 4, 96), 16)         # nunca por debajo de 1×
        self.assertEqual(px(self.FONT, 12, 192), 32)       # 192 ppp: doble
        self.assertEqual(px(self.FONT, 36, 96), 48)
        self.assertEqual(px("Liberation Mono", 10, 96), 0)

    def test_description_absolute_and_previous_font_restored(self):
        if appearance.cmd_font()[0] != self.FONT:
            self.skipTest("fuente incluida no registrada")
        desc = appearance.font_description("DejaVu Sans Mono 13", 21, "cmd")
        self.assertEqual(desc.get_family(), self.FONT)
        self.assertTrue(desc.get_size_is_absolute())
        self.assertEqual(desc.get_size() % (16 * Pango.SCALE), 0)
        back = appearance.font_description("DejaVu Sans Mono 13", 21, "standard")
        self.assertEqual(back.get_family(), "DejaVu Sans Mono")
        self.assertEqual(back.get_size(), 21 * Pango.SCALE)
        self.assertFalse(back.get_size_is_absolute())

    def test_no_microsoft_fonts(self):
        names = " ".join(n for n, _s in appearance.CMD_FONTS).lower()
        for banned in ("consolas", "lucida console", "terminal", "fixedsys", "courier new"):
            self.assertNotIn(banned + " ", names + " ")


class BundledFontTest(unittest.TestCase):
    """Fuente incluida: archivos originales, licencia y registro solo en el proceso."""
    DIR = ROOT / "assets/fonts/pxplus-ibm-ega-8x14"

    def test_files_and_license_unmodified(self):
        import hashlib
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(digest(self.DIR / "PxPlus_IBM_EGA_8x14.ttf"),
                         "488b3b785230a7f402c93609201d9e6c88419de45d3c984e04a6dfa6c796cf85")
        self.assertEqual(digest(self.DIR / "LICENSE.TXT"),
                         "9348ddfd44da5a127c59141981954746a860ec8e03e0412cf3af7134af0f97e2")
        self.assertIn("Attribution-ShareAlike 4.0", (self.DIR / "LICENSE.TXT").read_text())
        notice = (self.DIR / "PROCEDENCIA.md").read_text()
        for text in ("VileR", "CC BY-SA 4.0", "NO está bajo la licencia GPL-3.0-only",
                     # 1.0.0: el titular decidió conservarla y documentar la incertidumbre.
                     "Procedencia histórica e incertidumbre jurídica", "IBM EGA (1984)"):
            self.assertIn(text, notice)
        credits = (ROOT / "CREDITS.md").read_text()
        self.assertIn("PxPlus IBM EGA 8x14", credits)
        copyright_ = (ROOT / "packaging/debian/copyright").read_text()
        self.assertIn("License: CC-BY-SA-4.0", copyright_)

    def test_registered_for_this_process_only(self):
        from nexoterminal import fonts
        user_fonts = Path.home() / ".local/share/fonts"
        before = sorted(user_fonts.rglob("*")) if user_fonts.exists() else []
        self.assertEqual(fonts.register_bundled_fonts(), ["PxPlus IBM EGA 8x14"])
        self.assertEqual(appearance.cmd_font()[:2], ("PxPlus IBM EGA 8x14", True))
        after = sorted(user_fonts.rglob("*")) if user_fonts.exists() else []
        self.assertEqual(before, after)                    # nada copiado al usuario

    def test_survives_fontconfig_reload(self):
        """GTK recarga fontconfig al cambiar las fuentes del sistema: la fuente
        de aplicación se pierde y debe volver a registrarse."""
        import ctypes
        from nexoterminal import fonts
        fonts.register_bundled_fonts()
        ctypes.CDLL("libfontconfig.so.1").FcInitReinitialize()
        gi.require_version("PangoCairo", "1.0")
        gi.require_version("PangoFc", "1.0")
        from gi.repository import PangoCairo, PangoFc
        PangoFc.FontMap.config_changed(PangoCairo.FontMap.get_default())
        self.assertEqual(appearance.cmd_font()[:2], ("PxPlus IBM EGA 8x14", True))


class StatusMessagesTest(unittest.TestCase):
    def test_new_messages_declared(self):
        for text in (statusbar.CLEAR_UNAVAILABLE, statusbar.WINDOW_OPENED):
            self.assertIn(text, statusbar.MESSAGES)
        self.assertIn(statusbar.CLEAR_UNAVAILABLE, statusbar.WARNINGS)


@unittest.skipUnless(shutil.which("msgfmt") and shutil.which("msgcmp"), "requiere gettext")
class TranslationStructureTest(unittest.TestCase):
    """Estructura EN/ES (Etapa 3.2): el inglés es el original (msgid) y el catálogo
    español es válido y cubre toda la plantilla. Sustituye a la comprobación del
    catálogo inglés parcial de la Etapa 3.1."""

    def test_spanish_catalog_valid_and_complete_for_template(self):
        po = ROOT / "po/es.po"
        self.assertEqual((ROOT / "po/LINGUAS").read_text().split(), ["es"])
        self.assertFalse((ROOT / "po/en.po").exists())
        out = Path(tempfile.mkdtemp()) / "es/LC_MESSAGES"
        out.mkdir(parents=True)
        subprocess.run(["msgfmt", "--check", "-o", str(out / "nexoterminal.mo"), str(po)],
                       check=True, capture_output=True)
        subprocess.run(["msgcmp", str(po), str(ROOT / "po/nexoterminal.pot")],
                       check=True, capture_output=True)
        import gettext
        t = gettext.translation("nexoterminal", str(out.parent.parent), languages=["es"])
        self.assertEqual(statusbar.READY, "Ready")
        self.assertEqual(t.gettext(statusbar.READY), "Listo")
        self.assertEqual(t.ngettext("{n} tab", "{n} tabs", 2).format(n=2), "2 pestañas")
        self.assertNotIn("PARTIAL", po.read_text())


class PackageMetadataTest(unittest.TestCase):
    def test_version_and_cairo_dependency(self):
        from nexoterminal import VERSION
        self.assertEqual(VERSION, "1.0.0")
        control = (ROOT / "packaging/debian/control.in").read_text()
        self.assertIn("python3-gi-cairo", control)
        changelog = (ROOT / "packaging/debian/changelog").read_text()
        self.assertTrue(changelog.startswith("nexoterminal (1.0.0)"))
        self.assertIn("nexoterminal (0.3.0~beta.5)", changelog)      # historial conservado


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa31IntegrationSuite(unittest.TestCase):
    def test_integracion_etapa31(self):
        proc = subprocess.run([sys.executable, "-m", "unittest", "-v", "integracion_etapa31"],
                              cwd=HERE, capture_output=True, text=True, timeout=900)
        report = "\n".join(line for line in proc.stderr.splitlines()
                           if "Gtk-WARNING" not in line and line.strip())
        sys.stderr.write("\n" + report + "\n" + proc.stdout)
        self.assertNotIn("CRITICAL", proc.stderr, "avisos críticos de GTK/GLib")
        self.assertEqual(proc.returncode, 0, "fallaron pruebas de la Etapa 3.1")


if __name__ == "__main__":
    unittest.main()
