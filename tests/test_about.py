# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""1.0.0 — ventana «Acerca de», avisos legales y versión oficial.

- Contenido, traducciones, enlaces y licencias completas (sin ventanas).
- Avisos legales en el código fuente y en el ``.deb``.
- Ausencia de datos personales en los archivos publicables.
- Ventana real en inglés, en español y desde el paquete extraído (instalación
  limpia), en un servidor X privado (``integracion_acerca.py``).
"""

import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from nexoterminal import VERSION, about, i18n  # noqa: E402

FONT_DIR = ROOT / "assets/fonts/pxplus-ibm-ega-8x14"
HAS_DPKG = shutil.which("dpkg-deb") is not None
# Usuarios y equipos genéricos de entornos de CI o imágenes base: no identifican a nadie.
GENERIC_NAMES = {"runner", "runneradmin", "root", "ubuntu", "debian", "user", "admin",
                 "localhost", "docker", "builder", "build"}
HAS_XEPHYR = shutil.which("Xephyr") is not None


class LanguageMixin:
    """Permite elegir el idioma en la prueba (sin la variable que lo fuerza)."""

    def setUp(self):
        self._previous = i18n.active_language()
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(i18n.OVERRIDE_ENV, None)

    def tearDown(self):
        i18n.setup(self._previous, set_env=False)


class AboutContentTest(LanguageMixin, unittest.TestCase):
    def test_version_is_official(self):
        self.assertEqual(VERSION, "1.0.0")

    def test_credits_name_viler_and_links(self):
        for lang in ("en", "es"):
            i18n.setup(lang, set_env=False)
            sections = dict(about.credit_sections())
            font = "\n".join(sections[i18n._("Classic CMD font")])
            self.assertIn("PxPlus IBM EGA 8x14 — VileR https://int10h.org/oldschool-pc-fonts/",
                          font)
            self.assertIn("The Ultimate Oldschool PC Font Pack "
                          "https://int10h.org/oldschool-pc-fonts/readme/", font)
            self.assertIn("CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/", font)
            self.assertIn("1984", font)
            self.assertIn("IBM EGA", font)
            self.assertEqual(sections[i18n._("Source code")],
                             ["GitHub https://github.com/NexoAustral/NexoTerminal"])

    def test_translations_en_es(self):
        i18n.setup("en", set_env=False)
        self.assertEqual(i18n._("About NexoTerminal"), "About NexoTerminal")
        en = about.license_text()
        i18n.setup("es", set_env=False)
        self.assertEqual(i18n._("About NexoTerminal"), "Acerca de NexoTerminal")
        self.assertEqual(about.description(), "Un emulador de terminal nativo y ligero para Linux.")
        self.assertIn("proyecto independiente", about.independence_notice())
        es = about.license_text()
        self.assertIn("no está cubierta por la GPL", es)
        # Los textos legales completos no se traducen: idénticos en ambos idiomas.
        gpl = (ROOT / "LICENSE").read_text(encoding="utf-8").strip()
        cc = (FONT_DIR / "LICENSE.TXT").read_text(encoding="utf-8").strip()
        for text in (en, es):
            self.assertIn(gpl, text)
            self.assertIn(cc, text)

    def test_notices_are_objective(self):
        i18n.setup("en", set_env=False)
        # Solo los avisos propios (antes de los textos completos de las licencias).
        text = about.license_text().split("=" * 72)[0] + about.independence_notice()
        self.assertIn("has not been established", text)
        self.assertIn("IBM has not authorized, sponsored or endorsed NexoTerminal", text)
        self.assertIn("not affiliated with, sponsored or endorsed by IBM or by VileR", text)
        for forbidden in ("authorized by IBM", "approved by IBM", "public domain",
                          "at your own risk", "user is responsible"):
            self.assertNotIn(forbidden.lower(), text.lower())

    def test_missing_license_file_points_to_url(self):
        i18n.setup("en", set_env=False)
        with mock.patch.object(about, "GPL_FILES", (Path("/nonexistent/LICENSE"),)), \
                mock.patch.object(about, "FONT_LICENSE_FILE", Path("/nonexistent/LICENSE.TXT")):
            text = about.license_text()
        self.assertIn("https://www.gnu.org/licenses/gpl-3.0.html", text)
        self.assertIn("https://creativecommons.org/licenses/by-sa/4.0/legalcode", text)

    def test_links_only_http_with_original_language(self):
        launched = []
        with mock.patch.object(about.Gio.AppInfo, "launch_default_for_uri",
                               lambda uri, ctx: launched.append((uri, ctx))), \
                mock.patch.object(about.i18n, "child_environment",
                                  return_value={"LANGUAGE": "de"}):
            for uri in ("file:///etc/passwd", "javascript:x", "mailto:a@b.c", "ssh://h"):
                self.assertTrue(about.open_link(None, uri))
            self.assertEqual(launched, [])
            about.open_link(None, "https://nexoaustral.tech")
        self.assertEqual(launched[0][0], "https://nexoaustral.tech")
        self.assertIn("LANGUAGE=de", launched[0][1].get_environment())

    def test_settings_menu_entry(self):
        source = (ROOT / "src/nexoterminal/popovers.py").read_text(encoding="utf-8")
        self.assertIn('(_("About NexoTerminal"), "win.about")', source)
        window = (ROOT / "src/nexoterminal/window.py").read_text(encoding="utf-8")
        self.assertIn('"about": lambda: self.app.show_about(self)', window)
        # Sin icono nuevo en la barra lateral.
        sidebar = (ROOT / "src/nexoterminal/sidebar.py").read_text(encoding="utf-8")
        self.assertNotIn("about", sidebar.lower())


class SchemePreviewTextTest(LanguageMixin, unittest.TestCase):
    def test_sample_prompt_follows_interface_language(self):
        from nexoterminal import scheme_preview, schemes
        scheme = schemes.values(schemes.DEFAULT)
        for lang, expected in (("en", "user@computer:~/project$ "),
                               ("es", "usuario@equipo:~/proyecto$ ")):
            i18n.setup(lang, set_env=False)
            first = "".join(t for t, _c, _a in scheme_preview.preview_lines(scheme)[0])
            self.assertTrue(first.startswith(expected), first)


class LegalNoticesTest(unittest.TestCase):
    def test_notice_and_third_party_files(self):
        notice = " ".join((ROOT / "NOTICE.md").read_text(encoding="utf-8").split())
        third = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
        for text in (notice, third):
            for expected in ("PxPlus IBM EGA 8x14", "VileR", "The Ultimate Oldschool PC Font Pack",
                             "https://int10h.org/oldschool-pc-fonts/",
                             "https://creativecommons.org/licenses/by-sa/4.0/", "1984"):
                self.assertIn(expected, text)
        self.assertIn("https://int10h.org/oldschool-pc-fonts/readme/", notice)
        self.assertIn("not affiliated with, sponsored or endorsed by IBM or by VileR", notice)
        self.assertIn("GPL-3.0-only", notice)
        # THIRD_PARTY_LICENSES.md reproduce literalmente la licencia de la fuente.
        cc = (FONT_DIR / "LICENSE.TXT").read_text(encoding="utf-8").replace("\r", "")
        self.assertIn(cc.strip(), third)

    def test_font_files_unchanged(self):
        import hashlib
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
        self.assertEqual(digest(FONT_DIR / "PxPlus_IBM_EGA_8x14.ttf"),
                         "488b3b785230a7f402c93609201d9e6c88419de45d3c984e04a6dfa6c796cf85")
        self.assertEqual(digest(FONT_DIR / "LICENSE.TXT"),
                         "9348ddfd44da5a127c59141981954746a860ec8e03e0412cf3af7134af0f97e2")

    def test_readmes_credit_viler(self):
        for name in ("README.md", "README.es.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for expected in ("VileR", "https://int10h.org/oldschool-pc-fonts/",
                             "https://creativecommons.org/licenses/by-sa/4.0/", "IBM EGA",
                             "NOTICE.md", "THIRD_PARTY_LICENSES.md", "1.0.0"):
                self.assertIn(expected, text, name)
            self.assertNotIn("beta.7_all.deb", text, name)

    def test_debian_copyright(self):
        text = (ROOT / "packaging/debian/copyright").read_text(encoding="utf-8")
        self.assertIn("License: CC-BY-SA-4.0", text)
        self.assertIn("VileR", text)
        self.assertIn("IBM EGA character set (1984)", text)
        self.assertIn("not affiliated with, sponsored or endorsed by IBM", text)

    def test_no_internal_document_references(self):
        public = [ROOT / n for n in ("README.md", "README.es.md", "PROJECT.md", "CHANGELOG.md",
                                     "CONTRIBUTING.md", "SECURITY.md", "CREDITS.md", "NOTICE.md",
                                     "THIRD_PARTY_LICENSES.md", "packaging/README.md")]
        public += list((ROOT / "src").rglob("*.py"))
        for path in public:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"CLAUDE\.md|docs/etapa|docs/pruebas|docs/capturas|"
                                      r"docs/auditoria|\./backups/", path)

    def test_security_policy_covers_1_0(self):
        text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("1.0.x", text)
        self.assertNotIn("0.3.x (beta) | Sí", text)


class PublishableFilesTest(unittest.TestCase):
    """Ningún dato personal en los archivos que se publicarían (según .gitignore)."""

    def test_no_personal_information(self):
        if shutil.which("git") is None:
            self.skipTest("git no está instalado")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "repo"
            # Sin .git: en un clon (o tras el primer commit) los archivos ya están
            # versionados y «--others» no listaría nada. Un repositorio nuevo aplica solo
            # .gitignore, igual antes del primer commit que en un clon.
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "backups", "dist", "__pycache__", "locale", "IBM EGA 8x14 - linux"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True)
            listing = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "--others",
                                      "--exclude-standard"], cwd=copy, check=True,
                                     capture_output=True, text=True).stdout.split("\n")
            files = [f for f in listing if f]
            self.assertGreater(len(files), 100)
            # En un clon: nada versionado puede estar excluido por .gitignore (p. ej. un
            # registro interno subido por error); todo lo versionado se revisa abajo.
            if (ROOT / ".git").exists():
                tracked = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files"],
                                         cwd=ROOT, check=True, capture_output=True,
                                         text=True).stdout.split("\n")
                tracked = {f for f in tracked if f}
                self.assertEqual(tracked - set(files), set(), "versionado pero excluido")
            user = getpass.getuser()
            host = os.uname().nodename.split(".")[0]
            home = str(Path.home())
            for rel in files:
                self.assertNotRegex(rel, r"^(backups|dist|docs/pruebas|docs/capturas)/|"
                                         r"^CLAUDE\.md$|IBM EGA 8x14 - linux|bash_history|_history$|\.log$")
                data = (copy / rel).read_bytes()
                # Los nombres genéricos de las máquinas de CI («runner», «ubuntu»…) aparecen
                # legítimamente en la documentación; las rutas personales se comprueban siempre.
                names = {n for n in (user, host) if len(n) > 3 and n.lower() not in GENERIC_NAMES}
                for secret in {home, f"/home/{user}/"} | names:
                    self.assertNotIn(secret.encode(), data, rel)
                self.assertIsNone(re.search(rb"[A-Za-z0-9._%+-]+@gmail\.com", data), rel)


@unittest.skipUnless(HAS_XEPHYR, "requiere Xephyr (servidor X privado)")
class AboutWindowSuite(unittest.TestCase):
    """Ventana real en inglés, en español y desde el paquete extraído."""

    def test_integracion_acerca(self):
        read_fd, write_fd = os.pipe()
        xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen", "1280x800",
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
            base = {k: v for k, v in os.environ.items()
                    if k not in (i18n.OVERRIDE_ENV, "WAYLAND_DISPLAY", "LANGUAGE")}
            base.update(DISPLAY=display, NEXO_XEPHYR_PRIVADO=display, GDK_BACKEND="x11")
            if shutil.which("metacity"):
                wm = subprocess.Popen(["metacity", "--display", display, "--sm-disable"],
                                      env=base, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            with tempfile.TemporaryDirectory(prefix="nexoterminal-acerca-") as tmp:
                phases = [("en", {}), ("es", {})]
                if HAS_DPKG:
                    out = Path(tmp) / "deb"
                    subprocess.run(["sh", str(ROOT / "packaging/build-deb.sh"), str(out)],
                                   check=True, capture_output=True)
                    extracted = Path(tmp) / "raiz"
                    subprocess.run(["dpkg-deb", "-x", str(next(out.glob("*.deb"))),
                                    str(extracted)], check=True)
                    # Como una instalación real: los datos del paquete (icono en hicolor,
                    # entrada de menú…) en XDG_DATA_DIRS, antes que los del sistema.
                    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
                    phases.append(("paquete", {
                        "NEXO_ACERCA_SRC": str(extracted / "usr/share/nexoterminal/src"),
                        "NEXO_ACERCA_RAIZ": str(extracted),
                        "XDG_DATA_DIRS": f"{extracted / 'usr/share'}:{data_dirs}"}))
                for phase, extra in phases:
                    env = dict(base, NEXO_ACERCA_DIR=tmp, NEXO_ACERCA_FASE=phase, **extra)
                    proc = subprocess.run([sys.executable, str(ROOT / "tests/integracion_acerca.py")],
                                          env=env, capture_output=True, text=True, timeout=180)
                    result = Path(tmp) / f"resultado-{phase}.json"
                    self.assertTrue(result.exists(), f"{phase}: {proc.stderr[-2000:]}")
                    checks = json.loads(result.read_text())
                    for item in checks:
                        print(f"  [{phase}] {'OK ' if item['ok'] else 'FALLO'} {item['name']}")
                    failed = [c for c in checks if not c["ok"]]
                    self.assertEqual(failed, [], phase)
                    self.assertGreater(len(checks), 30, phase)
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
