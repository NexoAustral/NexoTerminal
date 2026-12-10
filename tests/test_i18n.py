# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3.2 — internacionalización: inglés original, español como traducción.

Unitarias (catálogos, resolución del idioma, migración, accesos y favoritos,
paquete) y, en procesos propios con GTK, VTE y Bash reales, la interfaz completa
en ambos idiomas (``integracion_i18n.py``, varias fases con reinicio).
"""

import ast
import gettext
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from nexoterminal import i18n  # noqa: E402

SRC = ROOT / "src" / "nexoterminal"
PO = ROOT / "po"
LOCALE = ROOT / "locale"
HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
HAS_GETTEXT = all(shutil.which(t) for t in ("msgfmt", "xgettext", "msgcmp"))

# Textos que no se traducen (nombres propios, identificadores, rutas, CSS,
# expresiones regulares, órdenes de ejemplo). Cualquier otro literal con
# aspecto de texto de interfaz debe pasar por gettext.
ALLOWED = re.compile(
    r"^(Gtk|Gdk|GLib|Gio|Vte|Pango|PangoCairo|PangoFc|GdkPixbuf|Config|Theme|Dark|English|"
    r"Ctrl|Shift|Alt|Super|Aa|Adwaita|Monospace|Monospace 11|Git|NexoAustral|NexoTerminal|"
    r"Claude Code|Git Status|git status|sudo apt update|README\.md|Tango|Solarized|\(\?.*|"
    r"Nexo Dark|Nexo Light|Dracula|Solarized Dark|Solarized Light|Nord|Retro Green|CMD Clásico|"
    r"PxPlus IBM EGA 8x14|Liberation Mono|Nimbus Mono PS|DejaVu Sans Mono|"
    r"The Ultimate Oldschool PC Font Pack v2\.2 \(VileR\) — CC BY-SA 4\.0|"
    # 1.0.0 («Acerca de»): nombre propio de la colección, nombre de archivo y título de
    # la licencia, que acompaña a su texto completo sin traducir.
    r"The Ultimate Oldschool PC Font Pack|LICENSE\.TXT|"
    r"GNU General Public License, version 3 — NexoTerminal|"
    r"[\w.-]+\.(json|css|desktop|bash|so\.1|ttf|md)|[a-z0-9_]+\.[a-z0-9_.]+|win\.[\w-]+\(?|"
    r"notify::[\w-]+|org\.[\w.]+|tech\.nexoaustral\.\w+|https?://\S+|.*\{.*\}.*|.*<span.*)$",
    re.S)


def _bare_literals(path: Path) -> list:
    """Literales de texto fuera de _(), N_(), NC_(), ngettext() y pgettext()."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        parent = parents.get(node)
        if isinstance(parent, ast.Expr) or isinstance(parent, ast.JoinedStr):
            continue                                        # docstring / f-string interna
        up, wrapped = parent, False
        while up is not None:
            if isinstance(up, ast.Call) and isinstance(up.func, ast.Name) \
                    and up.func.id in ("_", "N_", "NC_", "ngettext", "pgettext"):
                wrapped = True
                break
            up = parents.get(up)
        value = node.value
        if wrapped or ALLOWED.match(value) or len(value) < 3:
            continue
        # Error de programación o cadena interna que nunca se muestra.
        if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) \
                and parent.func.id in ("require_version",):
            continue
        if re.search(r"[A-Za-zÁ-ú]{3,}[ .,:;!?…]+[A-Za-zÁ-ú]|^[A-ZÁÉÍÓÚ][a-záéíóúñ]+$|"
                     r"[áéíóúñ¿¡«»]", value):
            found.append(f"{path.name}:{node.lineno}: {value!r}")
    return found


def _po_entries(path: Path) -> dict:
    """{(contexto, msgid): msgstr | [msgstr...]} de un .po o .pot (lector mínimo)."""
    entries, cur, fields = {}, None, {}

    def flush():
        if "msgid" in fields and fields["msgid"]:
            key = (fields.get("msgctxt"), fields["msgid"])
            if "msgid_plural" in fields:
                entries[key] = [fields.get(f"msgstr[{i}]", "") for i in range(2)]
            else:
                entries[key] = fields.get("msgstr", "")

    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        if not line.strip():
            flush()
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
    return entries


class _LanguageState(unittest.TestCase):
    """Cada prueba parte del inglés, sin idioma forzado, y deja el estado como estaba."""

    def setUp(self):
        self._forced = os.environ.pop(i18n.OVERRIDE_ENV, None)
        self._language = os.environ.get("LANGUAGE")
        self._active = i18n.active_language()

    def tearDown(self):
        if self._forced is not None:
            os.environ[i18n.OVERRIDE_ENV] = self._forced
        if self._language is None:
            os.environ.pop("LANGUAGE", None)
        else:
            os.environ["LANGUAGE"] = self._language
        i18n.setup(self._forced or self._active, set_env=False)


# ---------------------------------------------------------------- catálogos
@unittest.skipUnless(HAS_GETTEXT, "necesita GNU gettext (msgfmt, xgettext, msgcmp)")
class CatalogTest(unittest.TestCase):
    LINGUAS = (PO / "LINGUAS").read_text().split()

    def test_every_catalog_is_complete_and_valid(self):
        """Cada idioma de po/LINGUAS (hoy, el español) está completo y es válido."""
        for lang in self.LINGUAS:
            po = PO / f"{lang}.po"
            out = subprocess.run(["msgfmt", "--check", "--statistics", "-o", os.devnull,
                                  str(po)], capture_output=True, text=True,
                                 env=dict(os.environ, LC_ALL="C"))
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertRegex(out.stderr, r"^\d+ translated messages\.\n$", lang)  # sin difusas ni vacías
            self.assertEqual(subprocess.run(["msgcmp", str(po), str(PO / "nexoterminal.pot")],
                                            capture_output=True).returncode, 0, lang)
            self.assertRegex(po.read_text(encoding="utf-8"),
                             r'(?m)^"X-Language-Name: \S.*\\n"$', lang)

    def test_every_entry_has_translation_and_same_placeholders(self):
        for lang in self.LINGUAS:
            entries = _po_entries(PO / f"{lang}.po")
            self.assertGreater(len(entries), 400, lang)
            for (ctx, msgid), msgstr in entries.items():
                for text in (msgstr if isinstance(msgstr, list) else [msgstr]):
                    self.assertTrue(text, f"{lang}: sin traducir: {msgid!r}")
                    self.assertEqual(sorted(re.findall(r"\{\w*[^}]*\}", msgid)),
                                     sorted(re.findall(r"\{\w*[^}]*\}", text)), f"{lang}: {msgid}")

    def test_template_matches_sources(self):
        """La plantilla incluye exactamente los textos marcados en el código."""
        with tempfile.TemporaryDirectory() as tmp:
            pot = Path(tmp) / "t.pot"
            subprocess.run(["xgettext", "--language=Python", "--from-code=UTF-8",
                            "--keyword=_", "--keyword=N_", "--keyword=NC_:1c,2",
                            "--keyword=ngettext:1,2", "--keyword=pgettext:1c,2",
                            "-o", str(pot)] + sorted(str(p) for p in SRC.glob("*.py")),
                           check=True)
            self.assertEqual(set(_po_entries(pot)), set(_po_entries(PO / "nexoterminal.pot")))

    def test_compiled_catalog_matches_po(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["sh", str(PO / "compile.sh"), tmp], check=True)
            for lang in self.LINGUAS:
                with open(Path(tmp) / f"{lang}/LC_MESSAGES/nexoterminal.mo", "rb") as fh:
                    fresh = gettext.GNUTranslations(fh)
                mo = LOCALE / lang / "LC_MESSAGES" / "nexoterminal.mo"
                self.assertTrue(mo.is_file(), "falta compilar: sh po/compile.sh")
                with open(mo, "rb") as fh:
                    current = gettext.GNUTranslations(fh)
                self.assertEqual(current._catalog, fresh._catalog, lang)

    def test_linguas_lists_every_po(self):
        linguas = (PO / "LINGUAS").read_text().split()
        self.assertEqual(sorted(linguas), sorted(p.stem for p in PO.glob("*.po")))
        self.assertIn("es", linguas)
        self.assertNotIn("en", linguas)          # el inglés es el original, no una traducción

    def test_no_untranslatable_ui_text_in_sources(self):
        found = []
        for path in sorted(SRC.glob("*.py")):
            found += _bare_literals(path)
        self.assertEqual(found, [], "textos sin marcar con gettext")

    def test_language_name_header(self):
        self.assertEqual(i18n.language_name("es"), "Español")
        self.assertEqual(i18n.language_name("en"), "English")


# ------------------------------------------------------- idioma en uso
class LanguageTest(_LanguageState):
    def test_english_is_the_default_and_fallback(self):
        self.assertEqual(i18n.setup("en", set_env=False), "en")
        self.assertEqual(i18n._("Copy"), "Copy")
        self.assertEqual(i18n.setup("xx", set_env=False), "en")       # sin catálogo
        self.assertEqual(i18n._("Copy"), "Copy")
        self.assertEqual(i18n._("Text that has no translation"), "Text that has no translation")

    def test_spanish_catalog_loads(self):
        self.assertIn("es", i18n.available_languages())
        self.assertEqual(i18n.setup("es", set_env=False), "es")
        self.assertEqual(i18n._("Copy"), "Copiar")
        self.assertEqual(i18n._("Preferences"), "Preferencias")
        self.assertEqual(i18n.ngettext("{n} tab", "{n} tabs", 1).format(n=1), "1 pestaña")
        self.assertEqual(i18n.ngettext("{n} tab", "{n} tabs", 3).format(n=3), "3 pestañas")
        self.assertEqual(i18n.pgettext("launcher icon", "Settings"), "Ajustes")
        self.assertEqual(i18n._("Settings"), "Configuración")
        self.assertEqual(i18n._("Unicode: ñ € 日本"), "Unicode: ñ € 日本")    # sin traducción

    def test_switching_languages(self):
        for code, expected in (("es", "Pegar"), ("en", "Paste"), ("es", "Pegar"),
                               ("system", None)):
            i18n.setup(code, environ={"LANG": "es_CL.UTF-8"}, set_env=False)
            self.assertEqual(i18n._("Paste"), expected or "Pegar")

    def test_system_language_detection(self):
        cases = [
            ({"LANG": "es_CL.UTF-8"}, ["es_CL", "es"], "es"),
            ({"LANG": "es_ES.UTF-8@euro"}, ["es_ES", "es"], "es"),
            ({"LC_ALL": "es_MX.UTF-8", "LANG": "en_US.UTF-8"}, ["es_MX", "es"], "es"),
            ({"LC_MESSAGES": "es_AR.UTF-8", "LANG": "de_DE.UTF-8"}, ["es_AR", "es"], "es"),
            ({"LANGUAGE": "fr:es", "LANG": "fr_FR.UTF-8"}, ["fr", "es", "fr_FR"], "es"),
            ({"LANGUAGE": "es", "LANG": "C"}, ["en"], "en"),     # glibc ignora LANGUAGE con C
            ({"LANG": "de_DE.UTF-8"}, ["de_DE", "de"], "en"),    # sin catálogo: inglés
            ({"LANG": "en_GB.UTF-8"}, ["en_GB", "en"], "en"),
            ({}, ["en"], "en"),
        ]
        for env, languages, resolved in cases:
            self.assertEqual(i18n.system_languages(env), languages, env)
            self.assertEqual(i18n.resolve("system", env), resolved, env)

    def test_override_variable_wins(self):
        os.environ[i18n.OVERRIDE_ENV] = "es"
        try:
            self.assertEqual(i18n.setup("en", set_env=False), "es")
        finally:
            del os.environ[i18n.OVERRIDE_ENV]
        self.assertEqual(i18n.setup("en", set_env=False), "en")

    def test_child_environment_keeps_original_locale(self):
        original = i18n._ORIGINAL_LANGUAGE
        i18n.setup("es")                            # ajusta LANGUAGE para GTK
        self.assertEqual(os.environ["LANGUAGE"], "es")
        env = i18n.child_environment()
        self.assertEqual(env.get("LANGUAGE"), original)
        for name in ("LANG", "LC_ALL", "LC_MESSAGES", "LC_CTYPE"):
            self.assertEqual(env.get(name), os.environ.get(name))
        base = {"LANGUAGE": "es", "LANG": "en_US.UTF-8", "PATH": "/bin"}
        child = i18n.child_environment(base)
        self.assertEqual(child.get("LANGUAGE"), original)
        self.assertEqual(child["LANG"], "en_US.UTF-8")
        # Durante el lanzamiento de un hijo (VTE copia el entorno del proceso),
        # LANGUAGE vuelve a ser el original; después, otra vez el de la interfaz.
        with i18n.original_language_environment():
            self.assertEqual(os.environ.get("LANGUAGE"), original)
        self.assertEqual(os.environ["LANGUAGE"], "es")

    def test_builtin_texts_follow_language_custom_ones_do_not(self):
        i18n.setup("en", set_env=False)
        self.assertEqual(i18n.builtin_text("Proyectos", "Projects"), "Projects")
        self.assertEqual(i18n.builtin_text("Projects", "Projects"), "Projects")
        self.assertEqual(i18n.builtin_text("Mis proyectos", "Projects"), "Mis proyectos")
        i18n.setup("es", set_env=False)
        self.assertEqual(i18n.builtin_text("Projects", "Projects"), "Proyectos")
        self.assertEqual(i18n.builtin_text("Proyectos", "Projects"), "Proyectos")
        self.assertEqual(i18n.builtin_text("My projects", "Projects"), "My projects")


# --------------------------------------------- preferencias y migración
def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class PreferencesLanguageTest(_LanguageState):
    def setUp(self):
        super().setUp()
        from nexoterminal import config, preferences
        self.preferences = preferences
        self.defaults = config.Config.load_defaults().tree()
        self.tmp = Path(tempfile.mkdtemp(prefix="nexoterminal-i18n-"))
        self.cfg, self.state = self.tmp / "config", self.tmp / "state"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().tearDown()

    def load(self):
        prefs = self.preferences.Preferences(self.defaults, self.cfg / "preferences.json")
        prefs.load()
        if self.preferences.is_previous_install(self.cfg, self.state):
            prefs.adopt_previous_language()
        return prefs

    def test_new_install_is_english_and_writes_nothing(self):
        prefs = self.load()
        self.assertEqual(prefs.get("interface.language"), "en")
        self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "en")
        prefs.flush()
        self.assertFalse(self.cfg.exists())
        self.assertEqual(self.defaults["interface"]["language"], "en")

    def _write_window_json(self):
        """Lo que hace NexoTerminal al cerrar la ventana (geometría)."""
        from nexoterminal import geometry
        geometry.save(self.state / "window.json", geometry.Geometry(800, 500, 10, 10, False))

    def test_new_install_stays_english_after_closing_the_window(self):
        """0.3.0-beta.7: window.json (o accesos/favoritos) sin preferences.json no
        debe hacer creer al siguiente arranque que es una instalación anterior."""
        prefs = self.load()
        self.assertEqual(prefs.get("interface.language"), "en")
        self._write_window_json()
        prefs.persist_language_choice()            # app.save_geometry lo llama
        self.assertTrue((self.cfg / "preferences.json").exists())
        self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "en")
        self.assertEqual(self.load().get("interface.language"), "en")

    def test_previous_install_keeps_spanish_once_recorded(self):
        self._write_window_json()                  # datos de una versión anterior
        prefs = self.load()
        self.assertEqual(prefs.get("interface.language"), "es")
        self.assertFalse((self.cfg / "preferences.json").exists())   # nada al iniciar
        prefs.persist_language_choice()
        data = json.loads((self.cfg / "preferences.json").read_text())
        self.assertEqual(data["preferences"]["interface"]["language"], "es")
        self.assertEqual(self.load().get("interface.language"), "es")

    def test_persist_never_rewrites_an_existing_file(self):
        prefs = self.load()
        prefs.set("terminal.scrollback_lines", 4321)
        prefs.flush()
        path = self.cfg / "preferences.json"
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        prefs.persist_language_choice()
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)

    def test_stores_record_language_when_saved(self):
        """La aplicación conecta accesos y favoritos a persist_language_choice."""
        source = (SRC / "application.py").read_text()
        self.assertRegex(source, r"for store in \(self\.launchers, self\.favorites\):\s+"
                                 r"store\.connect\(\"changed\".*persist_language_choice")
        self.assertRegex(source, r"window\.json\", geom\)\s+except OSError:\s+return\s+"
                                 r"self\.prefs\.persist_language_choice\(\)")

    def test_new_install_ignores_system_language(self):
        env = dict(os.environ, LANG="es_CL.UTF-8", LC_ALL="es_CL.UTF-8")
        out = subprocess.run([sys.executable, "-c",
                              "import sys; sys.path.insert(0, 'src');"
                              "from pathlib import Path; from nexoterminal import preferences as p;"
                              f"print(p.startup_language(Path({str(self.cfg)!r}), "
                              f"Path({str(self.state)!r})))"],
                             cwd=ROOT, env={k: v for k, v in env.items()
                                            if k != i18n.OVERRIDE_ENV},
                             capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "en", out.stderr)

    def test_choice_persists(self):
        prefs = self.load()
        self.assertTrue(prefs.set("interface.language", "es"))
        prefs.flush()
        stored = json.loads((self.cfg / "preferences.json").read_text())
        self.assertEqual(stored["version"], 5)
        self.assertEqual(stored["preferences"]["interface"]["language"], "es")
        self.assertEqual(self.load().get("interface.language"), "es")
        self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "es")
        prefs = self.load()
        prefs.set("interface.language", "system")
        prefs.flush()
        self.assertEqual(self.load().get("interface.language"), "system")
        prefs = self.load()
        prefs.set("interface.language", "en")            # predeterminado: deja de guardarse
        prefs.flush()
        self.assertEqual(self.load().get("interface.language"), "en")

    def test_invalid_values_are_rejected(self):
        prefs = self.load()
        for bad in ("", "español", "es-ES", "../es", 5, None, ["es"]):
            with self.assertRaises((ValueError, TypeError)):
                prefs.set("interface.language", bad)
        for good in ("en", "es", "system", "pt_BR", "fr"):
            prefs.set("interface.language", good)
            self.assertEqual(prefs.get("interface.language"), good)

    def test_every_previous_format_keeps_spanish(self):
        old = {"appearance": {"font_profile": "cmd"}, "sidebar": {"position": "right"}}
        for version in (2, 3, 4):
            with self.subTest(version=version):
                shutil.rmtree(self.cfg, ignore_errors=True)
                _write(self.cfg / "preferences.json", {"version": version, "preferences": old})
                self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "es")
                prefs = self.load()
                self.assertEqual(prefs.migrated_from, version)
                self.assertEqual(prefs.get("interface.language"), "es")
                self.assertEqual(prefs.get("appearance.font_profile"), "cmd")
                self.assertEqual(prefs.get("sidebar.position"), "right")
                stored = json.loads((self.cfg / "preferences.json").read_text())
                self.assertEqual(stored["version"], 5)
                self.assertTrue((self.cfg / f"preferences.json.v{version}.bak").exists())
        shutil.rmtree(self.cfg)
        _write(self.cfg / "preferences.json", {"window_width": 900})          # formato 1
        self.assertEqual(self.load().get("interface.language"), "es")

    def test_previous_install_without_preferences_file(self):
        """Quien usó una beta sin cambiar preferencias conserva el español, sin escribir."""
        _write(self.state / "window.json", {"width": 900})
        self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "es")
        prefs = self.load()
        self.assertEqual(prefs.get("interface.language"), "es")
        prefs.flush()
        self.assertFalse((self.cfg / "preferences.json").exists())
        prefs.set("tabs.always_show", True)       # el primer cambio guarda también el idioma
        prefs.flush()
        stored = json.loads((self.cfg / "preferences.json").read_text())
        self.assertEqual(stored["preferences"]["interface"]["language"], "es")

    def test_version5_file_is_not_migrated(self):
        _write(self.cfg / "preferences.json",
               {"version": 5, "preferences": {"tabs": {"always_show": True}}})
        prefs = self.load()
        self.assertIsNone(prefs.migrated_from)
        self.assertEqual(prefs.get("interface.language"), "en")

    def test_unreadable_or_corrupt_file_falls_back_to_english(self):
        self.cfg.mkdir(parents=True)
        (self.cfg / "preferences.json").write_text("{dañado", encoding="utf-8")
        self.assertEqual(self.preferences.startup_language(self.cfg, self.state), "en")
        self.assertEqual((self.cfg / "preferences.json").read_text(encoding="utf-8"), "{dañado")


class ExchangeLanguageTest(PreferencesLanguageTest):
    def test_import_keeps_language_unless_export_has_one(self):
        from nexoterminal import exchange
        prefs = self.load()
        prefs.set("interface.language", "es")
        old = {"format": exchange.FORMAT, "version": 1,
               "preferences": {"version": 4, "preferences": {"tabs": {"always_show": True}}}}
        bundle = exchange.parse(old)
        self.assertNotIn("interface.language", bundle.preferences)
        exchange.apply(bundle, prefs, _NoStore(), _NoStore(), True, False, False)
        self.assertEqual(prefs.get("interface.language"), "es")
        self.assertTrue(prefs.get("tabs.always_show"))
        prefs.set("interface.language", "en")
        new = {"format": exchange.FORMAT, "version": 1,
               "preferences": {"version": 5, "preferences": {"interface": {"language": "es"}}}}
        exchange.apply(exchange.parse(new), prefs, _NoStore(), _NoStore(), True, False, False)
        self.assertEqual(prefs.get("interface.language"), "es")


class _NoStore:
    def items(self):
        return []


# ----------------------------------------- accesos rápidos y favoritos
class CustomDataTest(_LanguageState):
    def test_custom_launchers_and_names_are_never_translated(self):
        from nexoterminal import launchers
        tmp = Path(tempfile.mkdtemp(prefix="nexoterminal-i18n-"))
        try:
            data = {"version": 1, "launchers": [
                # ejemplos guardados por la beta.5 (en español) sin cambios
                {"id": "ejemplo1", "name": "Proyectos", "command": "cd -- /proyectos",
                 "description": "Ir a la carpeta de proyectos", "icon": "folder"},
                # ejemplo renombrado por el usuario
                {"id": "ejemplo5", "name": "Borrar todo", "command": "clear",
                 "description": "Mi descripción", "icon": "eraser"},
                # acceso propio con texto Unicode y una orden que no se toca
                {"id": "propio", "name": "Compilar ñandú", "command": "make -j8 && echo 'listo ✓'",
                 "description": "Proyecto «Ñandú»", "icon": "code", "mode": "insert"},
            ]}
            _write(tmp / "launchers.json", data)
            before = (tmp / "launchers.json").read_bytes()
            store = launchers.LauncherStore(tmp / "launchers.json")
            store.load()
            for code, example in (("en", ("Projects", "Go to the projects folder")),
                                  ("es", ("Proyectos", "Ir a la carpeta de proyectos"))):
                i18n.setup(code, set_env=False)
                first, renamed, own = store.items()
                self.assertEqual((launchers.display_name(first),
                                  launchers.display_description(first)), example)
                self.assertEqual(launchers.display_name(renamed), "Borrar todo")
                self.assertEqual(launchers.display_description(renamed), "Mi descripción")
                self.assertEqual(launchers.display_name(own), "Compilar ñandú")
                self.assertEqual(own.command, "make -j8 && echo 'listo ✓'")
            self.assertEqual((tmp / "launchers.json").read_bytes(), before)   # nada se reescribe
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_examples_for_new_install_follow_language(self):
        from nexoterminal import launchers
        i18n.setup("en", set_env=False)
        names = [launchers.display_name(x) for x in launchers.default_launchers()]
        self.assertEqual(names[0], "Projects")
        self.assertIn("Claude Code", names)
        i18n.setup("es", set_env=False)
        names = [launchers.display_name(x) for x in launchers.default_launchers()]
        self.assertEqual(names[:2], ["Proyectos", "Carpeta personal"])
        self.assertEqual([x.command for x in launchers.default_launchers()][:2],
                         ["cd -- /proyectos", "cd ~"])

    def test_favorites_defaults_translated_custom_kept(self):
        from nexoterminal import favorites
        for code, expected in (("en", ["Projects", "Home folder", "Mi carpeta"]),
                               ("es", ["Proyectos", "Carpeta personal", "Mi carpeta"])):
            i18n.setup(code, set_env=False)
            items = [favorites.FavoriteDirectory("Proyectos", "/proyectos"),
                     favorites.FavoriteDirectory("Home folder", "~"),
                     favorites.FavoriteDirectory("Mi carpeta", "/proyectos")]
            self.assertEqual([favorites.display_name(f) for f in items], expected)


# ------------------------------------------------------------- reinicio
class RelaunchCommandTest(unittest.TestCase):
    """«Restart now»: mismo intérprete y argumentos, entorno regional original."""

    def test_same_command_and_original_language_environment(self):
        from nexoterminal import application
        original = i18n._ORIGINAL_LANGUAGE
        try:
            i18n.setup("es")                      # LANGUAGE=es dentro del proceso
            executable, argv, env = application.relaunch_command()
        finally:
            i18n.setup("en", set_env=False)
            if original is None:
                os.environ.pop("LANGUAGE", None)
            else:
                os.environ["LANGUAGE"] = original
        self.assertEqual(executable, sys.executable)
        self.assertEqual(argv, list(sys.orig_argv))
        self.assertEqual(env.get("LANGUAGE"), original)
        for name in ("LANG", "LC_ALL", "LC_MESSAGES", "PATH", "HOME"):
            self.assertEqual(env.get(name), os.environ.get(name), name)

    def test_restart_text_is_translated(self):
        i18n.setup("es", set_env=False)
        try:
            self.assertEqual(i18n._("Restart required to apply the selected language."),
                             "Es necesario reiniciar para aplicar el idioma seleccionado.")
            self.assertEqual(i18n._("Restart now"), "Reiniciar ahora")
        finally:
            i18n.setup("en", set_env=False)


# ------------------------------------------------------- línea de órdenes
class CommandLineHelpTest(unittest.TestCase):
    """``--help`` en un solo idioma (textos de NexoTerminal y de GLib), sin
    escribir nada en la configuración."""

    def help_text(self, xdg, locale="es_CL.UTF-8"):
        env = {k: v for k, v in os.environ.items()
               if k not in (i18n.OVERRIDE_ENV, "LANGUAGE", "PYTHONPATH")}
        env.update(LANG=locale, LC_ALL=locale, XDG_CONFIG_HOME=str(xdg / "config"),
                   XDG_STATE_HOME=str(xdg / "state"))
        return subprocess.run([str(ROOT / "bin" / "nexoterminal"), "--help"], env=env,
                              capture_output=True, text=True, timeout=30).stdout

    def test_new_install_help_is_english_on_a_spanish_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.help_text(Path(tmp))
            self.assertIn("Show the version", out)
            self.assertNotIn("Mostrar la versión", out)
            if subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout.count("es_CL"):
                self.assertIn("Usage:", out)              # GLib, mismo idioma
            self.assertEqual(list(Path(tmp).iterdir()), [])  # nada escrito

    @unittest.skipUnless((LOCALE / "es").is_dir(), "falta compilar: sh po/compile.sh")
    def test_spanish_choice_applies_to_help(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config" / "nexoterminal"
            config.mkdir(parents=True)
            prefs = config / "preferences.json"
            prefs.write_text('{"version": 5, "preferences": {"interface": {"language": "es"}}}')
            before = prefs.read_bytes()
            out = self.help_text(Path(tmp), locale="C.UTF-8")
            self.assertIn("Mostrar la versión", out)
            self.assertEqual(prefs.read_bytes(), before)


# ------------------------------------------------------------- paquete
class PackageTest(unittest.TestCase):
    def test_build_script_installs_every_catalog(self):
        script = (ROOT / "packaging" / "build-deb.sh").read_text()
        self.assertIn("po/compile.sh", script)
        self.assertIn("usr/share/nexoterminal/locale", script.replace("$SHARE", "usr/share/nexoterminal"))

    def test_locale_dir_resolves_in_source_and_package(self):
        self.assertEqual(Path(i18n.LOCALE_DIR), ROOT / "locale")
        # En el paquete: /usr/share/nexoterminal/src/nexoterminal → /usr/share/nexoterminal/locale
        rel = os.path.normpath(os.path.join("/usr/share/nexoterminal/src/nexoterminal",
                                            "..", "..", "locale"))
        self.assertEqual(rel, "/usr/share/nexoterminal/locale")


# ------------------------------------------------- integración (procesos)
def _xephyr_available() -> bool:
    return bool(os.environ.get("DISPLAY")) and bool(shutil.which("Xephyr"))


@unittest.skipUnless(_xephyr_available(), "requiere sesión X y Xephyr (solo pruebas)")
class InterfaceLanguageSuite(unittest.TestCase):
    """Interfaz real en inglés y en español, cambio de idioma con reinicio,
    idioma del sistema e independencia del entorno de la terminal. En un
    servidor X privado: nunca en el escritorio del usuario."""

    def test_integracion_i18n_fases(self):
        read_fd, write_fd = os.pipe()
        xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen", "1280x800",
                                   "-nolisten", "tcp", "-noreset"],
                                  pass_fds=(write_fd,), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        os.close(write_fd)
        wm = None
        shots = os.environ.get("NEXO_I18N_CAPTURAS") or tempfile.mkdtemp(prefix="nexo-i18n-shots-")
        try:
            with os.fdopen(read_fd) as pipe:
                number = pipe.readline().strip()
            self.assertTrue(number.isdigit(), "Xephyr no arrancó")
            display = f":{number}"
            base = {k: v for k, v in os.environ.items()
                    if k not in (i18n.OVERRIDE_ENV, "WAYLAND_DISPLAY")}
            base.update(DISPLAY=display, NEXO_XEPHYR_PRIVADO=display, GDK_BACKEND="x11",
                        NEXO_I18N_SHOTS=shots)
            if shutil.which("metacity"):
                wm = subprocess.Popen(["metacity", "--display", display, "--sm-disable"],
                                      env=base, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            with tempfile.TemporaryDirectory(prefix="nexoterminal-i18n-") as tmp:
                phases = [("en", {}), ("es", {}),
                          ("system-es", {"LANG": "es_CL.UTF-8", "LC_ALL": "es_CL.UTF-8"}),
                          ("system-de", {"LANG": "de_DE.UTF-8", "LC_ALL": "de_DE.UTF-8"})]
                classes = {"en": "EnglishInterfaceTest", "es": "SpanishInterfaceTest",
                           "system-es": "SystemLanguageTest", "system-de": "SystemLanguageTest",
                           "nueva-1": "NewInstallRestartTest",
                           "nueva-2": "NewInstallRestartTest"}
                # Instalación nueva en su propia configuración: acceso creado y ventana
                # cerrada; al reabrir sigue en inglés (aunque el sistema esté en español).
                fresh = Path(tmp) / "nueva"
                fresh.mkdir()
                es_system = {"LANG": "es_CL.UTF-8", "LC_ALL": "es_CL.UTF-8"}
                phases += [("nueva-1", es_system), ("nueva-2", es_system)]
                for phase, extra in phases:
                    env = dict(base, NEXO_I18N_DIR=str(fresh) if phase.startswith("nueva-")
                               else tmp, NEXO_I18N_PHASE=phase, **extra)
                    # Sistema simulado completo: sin el LANGUAGE de quien ejecuta las pruebas
                    # (gettext lo antepone a LANG).
                    env.pop("LANGUAGE", None)
                    proc = subprocess.run([sys.executable, "-m", "unittest", "-v",
                                           f"tests.integracion_i18n.{classes[phase]}"], cwd=ROOT, env=env,
                                          capture_output=True, text=True, timeout=900)
                    report = "\n".join(line for line in proc.stderr.splitlines()
                                       if "Gtk-WARNING" not in line and line.strip())
                    sys.stderr.write(f"\n--- fase {phase} ---\n{report}\n")
                    self.assertEqual(proc.returncode, 0, f"fase {phase}")
                    self.assertNotIn("skipped", proc.stderr.split("\nRan ")[-1], phase)
                    self.assertRegex(proc.stderr, r"\nRan [1-9]\d* tests?", phase)
                    self.assertNotIn("CRITICAL", proc.stderr, f"avisos críticos en {phase}")
                # 0.3.0-beta.7: «Restart now» de extremo a extremo con main() real (exec).
                restart_dir = Path(tmp) / "reinicio"
                restart_dir.mkdir()
                env = dict(base, NEXO_REINICIO_DIR=str(restart_dir), LANG="es_CL.UTF-8",
                           LC_ALL="es_CL.UTF-8")
                env.pop("LANGUAGE", None)
                proc = subprocess.run([sys.executable, str(ROOT / "tests" / "integracion_reinicio.py")],
                                      cwd=ROOT, env=env, capture_output=True, text=True,
                                      timeout=300)
                result = restart_dir / "resultado.json"
                self.assertTrue(result.exists(), proc.stderr[-3000:])
                checks = json.loads(result.read_text())
                sys.stderr.write("\n--- reinicio ---\n" + "\n".join(
                    f"{'ok   ' if c['ok'] else 'FALLO'} {c['name']}"
                    + ("" if c["ok"] else f": {c['detail']}") for c in checks) + "\n")
                self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
                self.assertGreaterEqual(len(checks), 25)
                self.assertEqual([c["name"] for c in checks if not c["ok"]], [])
                self.assertNotIn("CRITICAL", proc.stderr, "avisos críticos en el reinicio")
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
