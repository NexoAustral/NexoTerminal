# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.5 — prompt en sesiones abiertas, paletas ANSI y selectores.

Pruebas unitarias aquí. Las de VTE/Bash reales (integracion_beta5.py, en dos
fases para comprobar la persistencia tras reiniciar) y las de clics reales en
los selectores (integracion_desplegables.py, dentro de un Xephyr privado que
se crea y se destruye aquí) se lanzan en subprocesos.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402

from nexoterminal import exchange, palettes, preferences, prompt, schemes, shell_integration  # noqa: E402
from nexoterminal import storage  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _report(proc):
    return "\n".join(line for line in (proc.stderr + proc.stdout).splitlines()
                     if line.strip() and "Gtk-WARNING" not in line and "dbind-WARNING" not in line)


class PromptChannelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nexoterminal-b5u-")
        self._old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self.tmp
        self.channel = shell_integration.ShellChannel()
        self.channel.open()

    def tearDown(self):
        self.channel.close()
        if self._old is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def read_prompt_fifo(self):
        fd = os.open(self.channel.prompt_path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            return os.read(fd, 65536).decode()
        finally:
            os.close(fd)

    def test_prompt_fifo_is_private(self):
        info = os.lstat(self.channel.prompt_path)
        self.assertTrue(stat.S_ISFIFO(info.st_mode))
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(Path(self.channel.prompt_path).parent).st_mode),
                         0o700)

    def test_messages(self):
        ps1 = prompt.build_ps1(prompt.PRESETS["minimal"])
        self.assertTrue(self.channel.send_prompt(ps1))
        self.assertTrue(self.channel.send_prompt(None))
        self.assertEqual(self.read_prompt_fifo(), "S" + ps1 + "\nO\n")

    def test_multiline_is_refused(self):
        self.assertFalse(self.channel.send_prompt("a\nb"))
        self.assertFalse(self.channel.send_prompt("a\rb"))

    def test_every_preset_is_one_line(self):
        for name, spec in prompt.PRESETS.items():
            self.assertNotIn("\n", prompt.build_ps1(spec), name)

    def test_close_removes_both_fifos(self):
        paths = (self.channel.path, self.channel.prompt_path)
        self.channel.close()
        for path in paths:
            self.assertFalse(os.path.exists(path))
        self.assertFalse(self.channel.send_prompt(None))

    def test_rcfile_reads_prompt_without_eval_or_blocking(self):
        rc = (ROOT / "assets/shell/nexoterminal.bash").read_text()
        self.assertIn("NEXOTERMINAL_PROMPT_FIFO", rc)
        self.assertIn('exec {__nexo_fd}<>"$__nexo_prompt_in"', rc)   # «<>»: nunca bloquea
        self.assertIn("read -r -t 0", rc)
        self.assertNotIn("eval", rc.replace("evalúa", ""))
        proc = subprocess.run(["bash", "-n", str(ROOT / "assets/shell/nexoterminal.bash")],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class PaletteDataTest(unittest.TestCase):
    def test_each_palette_has_16_distinct_valid_colors(self):
        seen = set()
        for name, colors in palettes.PALETTES.items():
            self.assertEqual(len(colors), 16, name)
            for color in colors:
                preferences._color(color)
            self.assertNotIn(tuple(colors), seen, name)
            seen.add(tuple(colors))
        self.assertEqual(set(palettes.PALETTES) | {"theme", "custom"}, set(palettes.LABELS))


class SchemeTest(unittest.TestCase):
    def prefs(self, **values):
        prefs = preferences.Preferences({}, Path(tempfile.mkdtemp()) / "p.json")
        for key, value in values.items():
            prefs.set(key.replace("__", "."), value)
        return prefs

    def test_nine_choices_and_labels(self):
        self.assertEqual(schemes.IDS, ("nexo-dark", "nexo-light", "dracula", "solarized-dark",
                                       "solarized-light", "nord", "retro-green", "cmd", "custom"))
        self.assertEqual(schemes.LABELS["cmd"], "CMD Clásico")
        self.assertEqual(preferences.SCHEMA["appearance.color_scheme"][0], "nexo-dark")

    def test_nexo_dark_keeps_previous_default_look(self):
        dark = json.loads((ROOT / "assets/themes/dark.json").read_text())["terminal"]
        scheme = schemes.SCHEMES["nexo-dark"]
        for field in ("foreground", "background", "cursor", "cursor_foreground",
                      "selection_background", "palette"):
            self.assertEqual(scheme[field], dark[field], field)
        self.assertEqual(prompt.preset_spec("linux", self.prefs()), prompt.PRESETS["linux"])

    def test_complete_fills_missing_or_invalid(self):
        result = schemes.complete({"background": "#101010", "foreground": "rojo",
                                   "palette": ["#000000"] * 3})
        self.assertEqual(result["background"], "#101010")
        self.assertEqual(result["foreground"], schemes.SCHEMES["nexo-dark"]["foreground"])
        self.assertEqual(result["palette"], schemes.SCHEMES["nexo-dark"]["palette"])
        prefs = self.prefs()
        with self.assertRaises(ValueError):
            prefs.set("appearance.custom_scheme", {"background": "#101010"})
        with self.assertRaises(ValueError):
            prefs.set("appearance.color_scheme", "tango")

    def test_prompt_presets_follow_scheme_custom_keeps_own(self):
        prefs = self.prefs(appearance__color_scheme="dracula", prompt__profile="minimal")
        spec = prompt.spec_from_prefs(prefs)
        self.assertEqual(spec.color_path, schemes.SCHEMES["dracula"]["prompt_path"])
        self.assertEqual(spec.symbol, "❯")                       # la forma, del perfil
        prefs.set("prompt.profile", "custom")
        prefs.set("prompt.color_path", "#123456")
        self.assertEqual(prompt.spec_from_prefs(prefs).color_path, "#123456")

    def load_v3(self, appearance):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "preferences.json"
        storage.write_json_atomic(path, {"version": 3, "preferences": {"appearance": appearance}})
        prefs = preferences.Preferences({}, path)
        prefs.load()
        return prefs, tmp

    def test_migration_defaults_stay_nexo_dark(self):
        prefs, tmp = self.load_v3({"theme": "dark", "use_theme_colors": True, "palette": "theme"})
        self.assertEqual(prefs.get("appearance.color_scheme"), "nexo-dark")
        self.assertTrue(prefs.is_default("appearance.color_scheme"))
        self.assertTrue((tmp / "preferences.json.v3.bak").exists())

    def test_migration_light_theme_becomes_nexo_light(self):
        prefs, _ = self.load_v3({"theme": "light"})
        self.assertEqual(prefs.get("appearance.color_scheme"), "nexo-light")
        self.assertEqual(prefs.get("appearance.theme"), "light")

    def test_migration_own_colors_become_custom(self):
        prefs, _ = self.load_v3({"use_theme_colors": False, "foreground": "#AABBCC",
                                 "background": "#102030", "palette": "tango",
                                 "cursor_color": "#ff0000"})
        self.assertEqual(prefs.rejected_keys, [])
        self.assertEqual(prefs.get("appearance.color_scheme"), "custom")
        custom = prefs.get("appearance.custom_scheme")
        self.assertEqual((custom["foreground"], custom["background"], custom["cursor"]),
                         ("#aabbcc", "#102030", "#ff0000"))
        self.assertEqual(custom["cursor_foreground"], "#102030")
        self.assertEqual(custom["palette"], palettes.PALETTES["tango"])
        prefs, _ = self.load_v3({"palette": "custom", "custom_palette": ["#010203"] * 16})
        self.assertEqual(prefs.get("appearance.custom_scheme")["palette"], ["#010203"] * 16)
        self.assertEqual(prefs.get("appearance.custom_scheme")["background"],
                         schemes.SCHEMES["nexo-dark"]["background"])

    def test_export_import_keeps_scheme(self):
        prefs = self.prefs(appearance__color_scheme="nord")
        data = exchange.build_export(prefs, _Empty(), _Empty())
        self.assertEqual(data["preferences"]["version"], preferences.SCHEMA_VERSION)
        bundle = exchange.parse(json.loads(json.dumps(data)))
        self.assertEqual(bundle.preferences.get("appearance.color_scheme"), "nord")
        old = {"format": exchange.FORMAT, "version": 1,
               "preferences": {"version": 2, "preferences": {"appearance": {"opacity": 90}}}}
        self.assertNotIn("appearance.color_scheme", exchange.parse(old).preferences)


class _Empty:
    """Almacenes vacíos de accesos y favoritos para exportar solo preferencias."""
    def items(self):
        return []

    def to_dict(self):
        return {"version": 1, "favorites": []}


class RefreshTest(unittest.TestCase):
    def test_refresh_record(self):
        channel = shell_integration.ShellChannel()
        self.assertFalse(channel.refresh_supported)
        channel.feed_record("R\x1f1")
        self.assertTrue(channel.refresh_supported)
        channel.feed_record("R\x1f0")
        self.assertFalse(channel.refresh_supported)

    def test_rcfile_binds_the_same_key_and_never_executes_text(self):
        rc = (ROOT / "assets/shell/nexoterminal.bash").read_text()
        key = shell_integration.REFRESH_KEY.decode().replace("\x1b", "\\e")
        self.assertIn(f'"{key}": "\\e[99001~\\e[99003~\\e[99002~"', rc)
        self.assertIn('"\\e[99003~": accept-line', rc)          # acepta una línea VACÍA
        self.assertIn("READLINE_LINE=\n", rc)
        for keymap in ("emacs", "vi-insert", "vi-command"):
            self.assertIn(keymap, rc)


class VersionTest(unittest.TestCase):
    def test_version(self):
        from nexoterminal import VERSION
        # La 1.0.0 parte de la beta.7 aprobada (y esta, de la beta.5).
        self.assertEqual(VERSION, "1.0.0")
        changelog = (Path(__file__).resolve().parent.parent / "packaging/debian/changelog").read_text()
        self.assertIn("nexoterminal (0.3.0~beta.5)", changelog)


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Beta5IntegrationSuite(unittest.TestCase):
    def test_integracion_beta5_dos_fases(self):
        with tempfile.TemporaryDirectory(prefix="nexoterminal-b5-") as tmp:
            env = dict(os.environ, NEXO_BETA5_DIR=tmp)
            for phase in ("1", "2"):
                env["NEXO_BETA5_PHASE"] = phase
                proc = subprocess.run([sys.executable, "-m", "unittest", "-v",
                                       "integracion_beta5"], cwd=HERE, env=env,
                                      capture_output=True, text=True, timeout=600)
                sys.stderr.write(f"\n[fase {phase}]\n" + _report(proc) + "\n")
                self.assertNotIn("CRITICAL", proc.stderr)
                self.assertEqual(proc.returncode, 0, f"fase {phase} de la beta.5")


def _xephyr_available():
    # Xephyr se muestra como ventana dentro de una sesión X existente.
    if not os.environ.get("DISPLAY") or not shutil.which("Xephyr"):
        return False
    try:
        import Xlib.ext.xtest  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(_xephyr_available(), "requiere sesión X, Xephyr y python3-xlib (solo pruebas)")
class RealClickSuite(unittest.TestCase):
    """Clics reales en un servidor X privado; nunca en el escritorio."""

    def test_desplegables_con_clic_real(self):
        read_fd, write_fd = os.pipe()
        xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen", "1400x1000",
                                   "-nolisten", "tcp", "-noreset"],
                                  pass_fds=(write_fd,), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        os.close(write_fd)
        wm = None
        try:
            with os.fdopen(read_fd) as pipe:
                number = pipe.readline().strip()
            self.assertTrue(number.isdigit(), "Xephyr no arrancó")
            display = f":{number}"
            env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"}
            env.update(DISPLAY=display, NEXO_XEPHYR_PRIVADO=display, GDK_BACKEND="x11")
            if shutil.which("metacity"):
                wm = subprocess.Popen(["metacity", "--display", display, "--sm-disable"],
                                      env=env, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            proc = subprocess.run([sys.executable, "-m", "unittest", "-v",
                                   "integracion_desplegables"], cwd=HERE, env=env,
                                  capture_output=True, text=True, timeout=600)
            sys.stderr.write("\n" + _report(proc) + "\n")
            self.assertEqual(proc.returncode, 0, "selectores con clic real")
        finally:
            for process in (wm, xephyr):
                if process is not None:
                    process.terminate()
                    try:
                        process.wait(10)
                    except subprocess.TimeoutExpired:
                        process.kill()


if __name__ == "__main__":
    unittest.main()
