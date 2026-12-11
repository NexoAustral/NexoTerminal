# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3 — auditoría, licencia, paquete .deb y validación funcional.

Las pruebas de VTE/Bash reales (integracion_etapa3.py) se lanzan en un
subproceso, como las de las etapas anteriores.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import getpass
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import termios
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from nexoterminal import APP_ID, VERSION, readiness, shell_integration  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HERE = Path(__file__).resolve().parent
HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
DEB_VERSION = VERSION.replace("-", "~", 1)
HAS_DPKG = bool(shutil.which("dpkg-deb"))


class AuditFixesTest(unittest.TestCase):
    def test_password_prompt_of_raw_mode_program(self):
        """sudo 1.9 lee la contraseña en modo raw sin eco: debe ser PASSWORD."""
        c = lambda before, lflag=0, fg=200: readiness.classify(fg, 100, lflag, before, "")  # noqa
        for text in ("[sudo] contraseña para ana: ", "[sudo] password for ana:",
                     "Enter passphrase for key '/x/id_ed25519': ", "Enter PIN: "):
            self.assertIs(c(text), State.PASSWORD, text)
            self.assertEqual(readiness.insert_policy(c(text)), readiness.BLOCK)
        self.assertIs(c("vim nota.txt"), State.PROGRAM)
        self.assertIs(c("password:", lflag=termios.ECHO), State.PROGRAM)    # con eco
        self.assertIs(c("u@h:~$ echo password:", fg=100), State.EDITING)     # el propio shell

    def test_private_runtime_dir_rejects_foreign_or_symlink(self):
        base = Path(tempfile.mkdtemp())
        real = base / "real"
        real.mkdir()
        link = base / "enlace"
        link.symlink_to(real)
        with self.assertRaises(PermissionError):
            shell_integration._private_dir(link, create=True)
        loose = base / "abierto"
        loose.mkdir(mode=0o777)
        os.chmod(loose, 0o777)
        shell_integration._private_dir(loose, create=True)
        self.assertEqual(loose.stat().st_mode & 0o777, 0o700)
        with mock.patch("os.getuid", return_value=os.getuid() + 1):
            with self.assertRaises(PermissionError):
                shell_integration._private_dir(real, create=False)

    def test_refuses_to_run_as_root(self):
        from nexoterminal import application
        with mock.patch("os.geteuid", return_value=0), \
                mock.patch.object(application, "NexoTerminalApplication") as app:
            self.assertEqual(application.main(["nexoterminal"]), 1)
            app.assert_not_called()

    def test_no_network_telemetry_or_threads(self):
        forbidden = re.compile(r"\b(import (socket|urllib|http|requests|threading)|"
                               r"from (urllib|http|requests|threading)|Gio\.Socket|"
                               r"SoupSession|subprocess\.Popen|os\.system)\b")
        for path in (ROOT / "src" / "nexoterminal").glob("*.py"):
            for match in forbidden.finditer(path.read_text(encoding="utf-8")):
                # prompt.py usa socket solo para gethostname() (vista previa local).
                if path.name == "prompt.py" and match.group(0) == "import socket":
                    continue
                self.fail(f"{path.name}: {match.group(0)}")

    def test_feed_child_only_for_control_keys(self):
        text = (ROOT / "src" / "nexoterminal" / "terminal_view.py").read_text()
        calls = re.findall(r"feed_child\(([^)]*)\)", text)
        self.assertTrue(calls)
        # REFRESH_KEY (0.3.0-beta.5): secuencia fija y privada que redibuja el
        # prompt; solo se envía con Bash en su prompt principal.
        for arg in calls:
            self.assertIn(arg, ("CTRL_L", "ENTER", "shell_integration.REFRESH_KEY"),
                          "feed_child con texto del usuario")


class LicenseTest(unittest.TestCase):
    def test_official_gpl3_text(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("GNU GENERAL PUBLIC LICENSE", text)
        self.assertIn("Version 3, 29 June 2007", text)
        official = Path("/usr/share/common-licenses/GPL-3")
        if official.exists():
            self.assertEqual(hashlib.sha256(official.read_bytes()).hexdigest(),
                             hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest())

    def test_no_contradicting_notices(self):
        for path in [ROOT / "README.md", ROOT / "README.es.md", ROOT / "CREDITS.md",
                     ROOT / "LICENSE"] + list((ROOT / "src").rglob("*.py")):
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("todos los derechos reservados", text, path)
            self.assertNotIn("all rights reserved", text, path)

    def test_spdx_headers(self):
        files = list((ROOT / "src").rglob("*.py")) + [ROOT / "bin" / "nexoterminal",
                                                       ROOT / "assets/shell/nexoterminal.bash",
                                                       ROOT / "packaging/build-deb.sh"]
        # 1.0.0: también iconos, estilos, metadatos, acciones de Nemo, avisos y CI.
        files += list((ROOT / "assets/icons").glob("*.svg")) + list(
            (ROOT / "packaging/nemo/actions").glob("*.nemo_action")) + list(
            (ROOT / ".github").rglob("*.yml")) + [
            ROOT / "assets/themes/nexo.css", ROOT / "NOTICE.md", ROOT / "THIRD_PARTY_LICENSES.md",
            ROOT / "packaging/applications/tech.nexoaustral.NexoTerminal.desktop",
            ROOT / "packaging/icons/hicolor/scalable/apps/tech.nexoaustral.NexoTerminal.svg",
            ROOT / "tests/test_about.py",
            ROOT / "tests/integracion_acerca.py", ROOT / "tests/capturas_publicas.py"]
        for path in files:
            head = path.read_text(encoding="utf-8")[:400]
            self.assertIn("SPDX-License-Identifier: GPL-3.0-only", head, path)

    def test_metadata_consistency(self):
        changelog = (ROOT / "packaging/debian/changelog").read_text()
        self.assertTrue(changelog.startswith(f"nexoterminal ({DEB_VERSION})"))
        meta = (ROOT / "packaging/metainfo/tech.nexoaustral.NexoTerminal.metainfo.xml").read_text()
        self.assertIn("<project_license>GPL-3.0-only</project_license>", meta)
        self.assertIn(f'version="{DEB_VERSION}"', meta)
        desktop = (ROOT / "packaging/applications/tech.nexoaustral.NexoTerminal.desktop").read_text()
        self.assertIn(f"StartupWMClass={APP_ID}", desktop)
        self.assertIn(f"Icon={APP_ID}", desktop)
        self.assertNotIn("Classic", desktop)


@unittest.skipUnless(HAS_DPKG, "requiere dpkg-deb")
class DebianPackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out1 = Path(tempfile.mkdtemp())
        cls.out2 = Path(tempfile.mkdtemp())
        for out in (cls.out1, cls.out2):
            subprocess.run(["sh", str(ROOT / "packaging/build-deb.sh"), str(out)],
                           check=True, capture_output=True)
        cls.deb = cls.out1 / f"nexoterminal_{DEB_VERSION}_all.deb"

    def test_reproducible(self):
        a = hashlib.sha256(self.deb.read_bytes()).hexdigest()
        b = hashlib.sha256((self.out2 / self.deb.name).read_bytes()).hexdigest()
        self.assertEqual(a, b)
        self.assertIn(a, (self.out1 / (self.deb.name + ".sha256")).read_text())

    def test_control(self):
        info = subprocess.run(["dpkg-deb", "-f", str(self.deb)], capture_output=True,
                              text=True, check=True).stdout
        self.assertIn("Architecture: all", info)
        self.assertIn(f"Version: {DEB_VERSION}", info)
        # librsvg2-common: cargador SVG de GdkPixbuf para los iconos (en GTK solo es
        # «Recommends»; sin él los iconos no se dibujan).
        for dep in ("python3", "python3-gi", "gir1.2-gtk-3.0", "gir1.2-vte-2.91", "bash",
                    "librsvg2-common"):
            self.assertRegex(info, rf"Depends:.*\b{re.escape(dep)}\b")
        self.assertNotRegex(info, r"(?m)^(Pre-Depends|Conflicts|Replaces|Breaks|Provides):")

    def test_contents_are_only_own_files(self):
        listing = subprocess.run(["dpkg-deb", "-c", str(self.deb)], capture_output=True,
                                 text=True, check=True).stdout.splitlines()
        paths = [line.split()[5] for line in listing]
        owners = {line.split()[1] for line in listing}
        self.assertEqual(owners, {"root/root"})
        allowed = ("./usr/bin/", "./usr/share/nexoterminal/", "./usr/share/doc/nexoterminal/",
                   "./usr/share/applications/tech.nexoaustral.NexoTerminal.desktop",
                   "./usr/share/icons/hicolor/scalable/apps/tech.nexoaustral.NexoTerminal.svg",
                   "./usr/share/metainfo/tech.nexoaustral.NexoTerminal.metainfo.xml",
                   "./usr/share/nemo/actions/nexoterminal-", "./usr/share/man/man1/nexoterminal.1.gz")
        for path in paths:
            if path.endswith("/") and allowed[0].startswith(path) or path.endswith("/") and any(
                    a.startswith(path) for a in allowed):
                continue
            self.assertTrue(path.startswith(allowed), path)
            # Ni respaldos, pruebas, cachés, ni datos personales (configuración del
            # usuario, historiales); los módulos history.py/preferences.py sí son código.
            self.assertNotRegex(path, r"backups|/tests?/|__pycache__|\.pyc$|\.git|dist/|"
                                      r"bash_history|_history$|preferences[^/]*\.json|"
                                      r"launchers\.json|favorites\.json|window[^/]*\.json|"
                                      r"[Cc]lassic", path)
            # Ni el nombre de quien construye el paquete (sin nombres fijos en el código).
            self.assertNotIn(f"/{getpass.getuser()}/", path)
        self.assertIn("./usr/bin/nexoterminal", paths)
        self.assertIn("./usr/share/doc/nexoterminal/copyright", paths)
        # 0.3.0-beta.3: la fuente de «CMD clásico» con su licencia original, solo
        # en el directorio propio (nada en /usr/share/fonts) y sin el resto del pack.
        font_dir = "./usr/share/nexoterminal/assets/fonts/pxplus-ibm-ega-8x14/"
        for name in ("PxPlus_IBM_EGA_8x14.ttf", "LICENSE.TXT", "README.TXT", "PROCEDENCIA.md"):
            self.assertIn(font_dir + name, paths)
        fonts = [p for p in paths if p.lower().endswith((".ttf", ".otf", ".otb", ".fon"))]
        self.assertEqual(fonts, [font_dir + "PxPlus_IBM_EGA_8x14.ttf"])
        self.assertFalse([p for p in paths if p.startswith("./usr/share/fonts")])
        # Etapa 3.2: un catálogo compilado por idioma de po/LINGUAS, sin fuentes .po/.pot
        # ni el locale/ del código fuente; README en inglés (principal) y en español.
        linguas = (ROOT / "po/LINGUAS").read_text().split()
        catalogs = sorted(p for p in paths if p.endswith(".mo"))
        self.assertEqual(catalogs, sorted(f"./usr/share/nexoterminal/locale/{lang}/LC_MESSAGES/"
                                          "nexoterminal.mo" for lang in linguas))
        self.assertFalse([p for p in paths if p.endswith((".po", ".pot", ".sh"))
                          and "/po/" in p])
        for name in ("README.md", "README.es.md"):
            self.assertIn(f"./usr/share/doc/nexoterminal/{name}", paths)
        # 1.0.0: licencias completas y avisos (GPL-3.0 y CC BY-SA 4.0 de la fuente); la
        # GPL también junto al programa para la ventana «Acerca de».
        for name in ("LICENSE", "NOTICE.md", "THIRD_PARTY_LICENSES.md", "CREDITS.md", "copyright"):
            self.assertIn(f"./usr/share/doc/nexoterminal/{name}", paths)
        self.assertIn("./usr/share/nexoterminal/LICENSE", paths)
        self.assertIn("./usr/share/nexoterminal/src/nexoterminal/about.py", paths)

    def test_legal_notices_inside_package(self):
        root = Path(tempfile.mkdtemp())
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(root)], check=True)
        doc = root / "usr/share/doc/nexoterminal"
        share = root / "usr/share/nexoterminal"
        for path in (doc / "LICENSE", share / "LICENSE"):
            self.assertEqual(path.read_bytes(), (ROOT / "LICENSE").read_bytes())
        for name in ("NOTICE.md", "THIRD_PARTY_LICENSES.md", "CREDITS.md"):
            self.assertEqual((doc / name).read_bytes(), (ROOT / name).read_bytes(), name)
        font = share / "assets/fonts/pxplus-ibm-ega-8x14"
        self.assertEqual((font / "LICENSE.TXT").read_bytes(),
                         (ROOT / "assets/fonts/pxplus-ibm-ega-8x14/LICENSE.TXT").read_bytes())
        copyright_text = (doc / "copyright").read_text(encoding="utf-8")
        for expected in ("License: GPL-3.0-only", "License: CC-BY-SA-4.0", "VileR",
                         "IBM EGA character set (1984)", "/usr/share/doc/nexoterminal/LICENSE"):
            self.assertIn(expected, copyright_text)

    def test_runs_from_extracted_package(self):
        root = Path(tempfile.mkdtemp())
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(root)], check=True)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        proc = subprocess.run([str(root / "usr/bin/nexoterminal"), "--version"], cwd="/",
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.stdout.strip(), f"NexoTerminal {VERSION}")
        # Las traducciones instaladas se cargan desde el paquete extraído.
        check = ("import sys; sys.path.insert(0, sys.argv[1]);"
                 "from nexoterminal import i18n;"
                 "print(i18n.LOCALE_DIR, i18n.available_languages(), i18n.setup('es', set_env=False),"
                 " i18n._('Copy'), i18n.setup('en', set_env=False), i18n._('Copy'))")
        env.pop("NEXOTERMINAL_LANGUAGE", None)
        out = subprocess.run([sys.executable, "-c", check,
                              str(root / "usr/share/nexoterminal/src")], cwd="/",
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.stdout.split(), [str(root / "usr/share/nexoterminal/locale"),
                                              "['es']", "es", "Copiar", "en", "Copy"], out.stderr)
        tool = shutil.which("desktop-file-validate")
        if tool:
            desktop = root / "usr/share/applications/tech.nexoaustral.NexoTerminal.desktop"
            self.assertEqual(subprocess.run([tool, str(desktop)]).returncode, 0)


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa3IntegrationSuite(unittest.TestCase):
    def test_integracion_etapa3(self):
        proc = subprocess.run([sys.executable, "-m", "unittest", "-v", "integracion_etapa3"],
                              cwd=HERE, capture_output=True, text=True, timeout=900)
        report = "\n".join(line for line in proc.stderr.splitlines()
                           if "Gtk-WARNING" not in line and line.strip())
        sys.stderr.write("\n" + report + "\n" + proc.stdout)
        self.assertNotIn("CRITICAL", proc.stderr, "avisos críticos de GTK/GLib")
        self.assertEqual(proc.returncode, 0, "fallaron pruebas de validación de la Etapa 3")


if __name__ == "__main__":
    unittest.main()
