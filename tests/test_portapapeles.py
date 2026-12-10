# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""0.3.0-beta.5 — corrección final del portapapeles.

Unitarias aquí. La integración con el portapapeles X11 real
(``integracion_portapapeles.py``) corre en un servidor X **privado** (Xephyr)
que esta prueba crea y destruye, con un gestor de portapapeles de prueba: así
nunca toca el portapapeles del escritorio del usuario ni su csd-clipboard.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402

from nexoterminal import preferences, storage  # noqa: E402


def _report(proc):
    return "\n".join(line for line in (proc.stderr + proc.stdout).splitlines()
                     if line.strip() and "Gtk-WARNING" not in line and "dbind-WARNING" not in line)


class DirectPasteTest(unittest.TestCase):
    def test_confirmation_option_removed(self):
        self.assertNotIn("clipboard.confirm_multiline_paste", preferences.SCHEMA)
        defaults = json.loads((ROOT / "config/defaults.json").read_text())
        self.assertNotIn("confirm_multiline_paste", defaults["clipboard"])
        for name in ("window.py", "prefs_window.py"):
            text = (ROOT / "src/nexoterminal" / name).read_text()
            self.assertNotIn("confirm_multiline_paste", text)
            self.assertNotIn("líneas en el shell", text)

    def test_old_files_with_the_option_still_load(self):
        tmp = Path(tempfile.mkdtemp(prefix="nexoterminal-porta-u-"))
        path = tmp / "preferences.json"
        storage.write_json_atomic(path, {"version": preferences.SCHEMA_VERSION, "preferences": {
            "clipboard": {"confirm_multiline_paste": True, "copy_on_select": True}}})
        prefs = preferences.Preferences({}, path)
        prefs.load()
        self.assertEqual(prefs.rejected_keys, [])
        self.assertTrue(prefs.get("clipboard.copy_on_select"))       # el resto se conserva
        prefs.set("clipboard.middle_click_paste", False)
        prefs.flush()
        saved = json.loads(path.read_text())["preferences"]["clipboard"]
        self.assertNotIn("confirm_multiline_paste", saved)          # desaparece al guardar

    def test_paste_goes_straight_to_vte_clipboard(self):
        window = (ROOT / "src/nexoterminal/window.py").read_text()
        body = re.search(r"    def paste\(self\) -> None:\n(.*?)\n    def ", window, re.S).group(1)
        self.assertIn("view.paste()", body)
        self.assertNotIn("dialogs.", body)
        self.assertNotIn("request_text", body)
        view = (ROOT / "src/nexoterminal/terminal_view.py").read_text()
        paste = re.search(r"    def paste\(self\) -> None:\n(.*?)\n\n", view, re.S).group(1)
        self.assertIn("paste_clipboard()", paste)                   # CLIPBOARD, no PRIMARY
        self.assertNotIn("paste_primary", view)
        self.assertNotIn("copy_primary", view)                     # PRIMARY lo gestiona VTE
        self.assertNotIn("feed_child(text", view)

    def test_no_private_clipboard_or_history(self):
        for path in (ROOT / "src/nexoterminal").glob("*.py"):
            text = path.read_text()
            self.assertNotIn("set_can_store", text, path.name)      # GTK y VTE ya lo hacen
            self.assertNotRegex(text, r"clipboard[^\n]*(write_json|open\()", path.name)


def _xephyr_available():
    if not os.environ.get("DISPLAY") or not shutil.which("Xephyr"):
        return False
    try:
        import Xlib.ext.xtest  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(_xephyr_available(), "requiere sesión X, Xephyr y python3-xlib (solo pruebas)")
class ClipboardSuite(unittest.TestCase):
    """Portapapeles X11 real en un servidor X privado; nunca en el escritorio."""

    def test_portapapeles_x11_real(self):
        read_fd, write_fd = os.pipe()
        xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen", "1280x900",
                                   "-nolisten", "tcp", "-noreset"],
                                  pass_fds=(write_fd,), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        os.close(write_fd)
        helpers = []
        try:
            with os.fdopen(read_fd) as pipe:
                number = pipe.readline().strip()
            self.assertTrue(number.isdigit(), "Xephyr no arrancó")
            display = f":{number}"
            env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"}
            env.update(DISPLAY=display, NEXO_XEPHYR_PRIVADO=display, GDK_BACKEND="x11")
            if shutil.which("metacity"):
                helpers.append(subprocess.Popen(["metacity", "--display", display, "--sm-disable"],
                                                env=env, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL))
            with tempfile.TemporaryDirectory(prefix="nexoterminal-porta-") as tmp:
                log = Path(tmp) / "gestor.log"
                helpers.append(subprocess.Popen([sys.executable, str(HERE / "apoyo_portapapeles.py"),
                                                 "gestor", str(log)], env=env))
                env["NEXO_PORTA_DIR"] = tmp
                for phase in ("1", "salida", "2"):
                    env["NEXO_PORTA_FASE"] = phase
                    argv = ([sys.executable, "integracion_portapapeles.py"] if phase == "salida"
                            else [sys.executable, "-m", "unittest", "-v",
                                  "integracion_portapapeles"])
                    proc = subprocess.run(argv, cwd=HERE, env=env, capture_output=True,
                                          text=True, timeout=900)
                    sys.stderr.write(f"\n[fase {phase}]\n" + _report(proc) + "\n")
                    self.assertNotIn("CRITICAL", proc.stderr)
                    self.assertEqual(proc.returncode, 0, f"fase {phase} del portapapeles")
                    if phase == "salida":
                        record = log.read_text(encoding="utf-8")
                        sys.stderr.write("[gestor de prueba]\n" + record)
                        self.assertIn("SAVE_TARGETS", record)        # GTK lo entregó al salir
                        self.assertIn('guardado "PERSISTE tras cerrar \\u00f1\\tfin"', record)
        finally:
            for process in reversed(helpers + [xephyr]):
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    unittest.main()
