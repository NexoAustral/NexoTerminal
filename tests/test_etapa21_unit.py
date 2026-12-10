# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 2.1 — pruebas unitarias: integración con Bash, prompt, autocompletado,
perfil tipográfico, barra de estado, empaquetado y salida.

No necesitan sesión gráfica salvo las marcadas. Usan XDG e HISTFILE temporales.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import configparser
import json
import os
import shutil
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

_TMP = tempfile.mkdtemp(prefix="nexoterminal-21u-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_STATE_HOME"] = os.path.join(_TMP, "state")
os.environ["XDG_RUNTIME_DIR"] = os.path.join(_TMP, "run")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
os.environ["HISTFILE"] = os.path.join(_TMP, "hist")

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402

from nexoterminal import (appearance, completion, preferences, prompt,  # noqa: E402
                          readiness, shell_integration, storage)
from nexoterminal.config import Config  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402

HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
BASH = shutil.which("bash")


def new_prefs(name):
    return preferences.Preferences(Config.load_defaults().tree(), Path(_TMP, name))


def history_file(lines):
    path = Path(tempfile.mkstemp(dir=_TMP, suffix="_history")[1])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def pump(seconds=0.05):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        time.sleep(0.005)


# ============================================================== integración Bash
class ShellIntegrationParsing(unittest.TestCase):
    def test_visible_prompt_strips_invisible_regions_and_escapes(self):
        raw = "\x01\x1b]0;u@h: ~\x07\x02\x01\x1b[38;2;1;2;3m\x02u@h\x01\x1b[0m\x02:~$ "
        self.assertEqual(shell_integration.visible_prompt(raw), "u@h:~$ ")
        self.assertEqual(shell_integration.visible_prompt("línea 1\n❯ "), "❯ ")
        self.assertEqual(shell_integration.visible_prompt("a\x07b\x7fc"), "abc")

    def test_history_entry_formats(self):
        self.assertEqual(shell_integration.parse_history_entry("  12  ls -la\n"), (12, "ls -la"))
        self.assertEqual(shell_integration.parse_history_entry(" 7* git st"), (7, "git st"))
        self.assertIsNone(shell_integration.parse_history_entry("basura"))

    def test_channel_records(self):
        ch = shell_integration.ShellChannel()
        got = []
        ch.connect("prompt", lambda _c, t: got.append(("P", t)))
        ch.connect("command-started", lambda _c: got.append(("C",)))
        ch.connect("history-entry", lambda _c, e: got.append(("H", e)))
        ch.connect("names", lambda _c: got.append(("N",)))
        sep = shell_integration.FIELD_SEP
        ch.feed_record(f"P{sep}u@h:~$ ")
        ch.feed_record(f"H{sep}    5  primera")      # referencia inicial: no se emite
        ch.feed_record(f"H{sep}    5  primera")
        ch.feed_record("C")
        ch.feed_record(f"H{sep}    6  segunda")
        ch.feed_record(f"H{sep}    6  segunda")      # repetido (Intro vacío): se ignora
        ch.feed_record(f"A{sep}ll\nla\n\x1bmal")
        ch.feed_record(f"A{sep}ll\nla\n\x1bmal")     # sin cambios: no se emite otra vez
        self.assertEqual(got, [("P", "u@h:~$ "), ("C",), ("H", "segunda"), ("N",)])
        self.assertEqual(ch.aliases, ["ll", "la"])

    def test_spawn_argv_uses_own_rcfile(self):
        argv = shell_integration.spawn_argv("/bin/bash")
        self.assertEqual(argv[:2], ["/bin/bash", "--rcfile"])
        self.assertTrue(Path(argv[2]).is_file())
        self.assertTrue(shell_integration.is_bash("/usr/bin/bash"))
        self.assertFalse(shell_integration.is_bash("/usr/bin/zsh"))

    @unittest.skipUnless(BASH, "requiere bash")
    def test_rcfile_syntax(self):
        subprocess.run([BASH, "-n", str(shell_integration.RCFILE)], check=True)

    def test_channel_fifo_permissions_and_cleanup(self):
        ch = shell_integration.ShellChannel()
        path = ch.open()
        folder = os.path.dirname(path)
        self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)
        self.assertTrue(Path(path).is_fifo())
        ch.close()
        self.assertFalse(os.path.exists(path))
        stale = Path(folder) / "sesion-999999999-abcd"
        os.mkfifo(stale)
        shell_integration.cleanup_stale()
        self.assertFalse(stale.exists())

    @unittest.skipUnless(BASH, "requiere bash")
    def test_rcfile_does_not_touch_user_files(self):
        """Arranque real con HOME temporal: .bashrc se lee y no se modifica."""
        home = tempfile.mkdtemp(dir=_TMP)
        bashrc = Path(home, ".bashrc")
        bashrc.write_text("alias propio='echo hola'\nPS1='original> '\n")
        before = bashrc.read_bytes()
        ch = shell_integration.ShellChannel()
        records = []
        ch.connect("prompt", lambda _c, t: records.append(t))
        path = ch.open()
        env = dict(os.environ, HOME=home, NEXOTERMINAL_CHANNEL=path, HISTFILE=f"{home}/h")
        proc = subprocess.Popen([BASH, "--rcfile", str(shell_integration.RCFILE), "-i"],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=env)
        proc.stdin.write(b"true\nexit\n")
        proc.stdin.close()
        end = time.monotonic() + 5
        while proc.poll() is None and time.monotonic() < end:
            pump(0.05)
        pump(0.2)
        ch.close()
        self.assertEqual(bashrc.read_bytes(), before)
        self.assertIn("propio", ch.aliases)
        self.assertTrue(records and records[0] == "original> ")


# ================================================================ disponibilidad
class ReadinessWithIntegration(unittest.TestCase):
    RL = 0

    def c(self, before, after="", at_prompt=True, text="u@h:~$ ", lflag=0, fg=100):
        state = SimpleNamespace(at_prompt=at_prompt, text=text)
        return readiness.classify(fg, 100, lflag, before, after, state)

    def test_states(self):
        self.assertIs(self.c("u@h:~$"), State.READY)
        self.assertIs(self.c("u@h:~$ ls"), State.EDITING)
        self.assertIs(self.c("u@h:~$", after="x"), State.EDITING)
        self.assertIs(self.c("u@h:~$", at_prompt=False), State.SHELL_BUSY)
        self.assertIs(self.c("u@h:~$", fg=200), State.PROGRAM)
        self.assertIs(self.c("Contraseña:", lflag=termios.ICANON), State.PASSWORD)

    def test_prompt_after_output_without_newline(self):
        """«Contraseña: u@h:~$» (read -s no deja salto de línea): listo solo en el ancla."""
        def c(at_anchor, after=""):
            state = SimpleNamespace(at_prompt=True, text="u@h:~$ ", at_anchor=at_anchor)
            return readiness.classify(100, 100, 0, "Contraseña: u@h:~$", after, state)
        self.assertIs(c(True), State.READY)
        self.assertIs(c(False), State.EDITING)          # cursor movido: texto escrito
        self.assertIs(c(True, after="x"), State.EDITING)

    def test_unconventional_prompt_is_recognised(self):
        """Con integración se reconoce cualquier prompt, aunque no termine en $ # > ❯."""
        self.assertIs(self.c("[proyecto] ->", text="[proyecto] -> "), State.READY)
        # Un texto que parece prompt pero no es el comunicado por Bash no es READY.
        self.assertIs(self.c("otro$", text="[proyecto] -> "), State.EDITING)


# ======================================================================= prompt
class PromptTests(unittest.TestCase):
    def test_validation_rejects_code_and_control(self):
        for bad in ("$(touch x)", "`id`", "a\\nb", "${HOME}", "!!", "a\x1b[31m", "a\u202eb",
                    "x" * 40):
            with self.assertRaises(prompt.PromptError, msg=repr(bad)):
                prompt.validate_text(bad)
        self.assertEqual(prompt.validate_text("NexoAustral ñ ü 漢"), "NexoAustral ñ ü 漢")
        with self.assertRaises(prompt.PromptError):
            prompt.validate_symbol("$(x)")
        with self.assertRaises(prompt.PromptError):
            prompt.validate_symbol("")
        self.assertEqual(prompt.validate_symbol("❯"), "❯")

    def test_preferences_reject_invalid_prompt_text(self):
        prefs = new_prefs("p-prompt.json")
        with self.assertRaises(ValueError):
            prefs.set("prompt.user_text", "$(rm -rf ~)")
        self.assertEqual(prefs.get("prompt.user_text"), "")
        prefs.set("prompt.user_text", "Nexo")
        self.assertEqual(prefs.get("prompt.user_text"), "Nexo")

    def test_original_profile_keeps_user_prompt(self):
        prefs = new_prefs("p-orig.json")
        self.assertEqual(prefs.get("prompt.profile"), "original")
        self.assertIsNone(prompt.spec_from_prefs(prefs))

    def test_presets_build(self):
        for name, spec in prompt.PRESETS.items():
            ps1 = prompt.build_ps1(spec)
            self.assertTrue(ps1.endswith(" "), name)
            self.assertIn(r"\[\e]0;", ps1)            # título conservado (detección de cwd)

    def test_preview(self):
        spec = prompt.customize(prompt.PRESETS["linux"], user_text="ana", host_text="pc")
        lines = prompt.preview(spec, cwd=os.path.expanduser("~/x"))
        text = "".join(t for t, _c in lines[0])
        self.assertEqual(text, "ana@pc:~/x$ ")
        # Etapa 3.1: el perfil «CMD retro» (rutas «C:\\…») se retiró a petición del
        # usuario; ningún estilo muestra rutas que no sean las reales de Linux.
        self.assertNotIn("cmd", prompt.PRESETS)
        for style in prompt.PATH_STYLES:
            full = prompt.preview(prompt.customize(prompt.PRESETS["linux"], path_style=style),
                                  cwd="/usr/share")
            self.assertNotIn("C:", "".join(t for t, _c in full[0]))

    @unittest.skipUnless(BASH, "requiere bash")
    def test_ps1_is_never_executed_by_bash(self):
        """Un directorio con nombre malicioso no ejecuta nada en ningún estilo de ruta."""
        base = tempfile.mkdtemp(dir=_TMP)
        evil = Path(base, "$(touch PWNED)`touch PWNED2`")
        evil.mkdir()
        for style in prompt.PATH_STYLES:
            for two in (False, True):
                spec = prompt.customize(prompt.PRESETS["linux"], path_style=style,
                                        two_lines=two, user_text="u", host_text="h")
                ps1 = prompt.build_ps1(spec)
                out = subprocess.run(
                    [BASH, "--norc", "--noprofile", "-c", 'PS1=$P; printf "%s" "${PS1@P}"'],
                    cwd=evil, env=dict(os.environ, P=ps1, PWD=str(evil)),
                    capture_output=True, text=True, timeout=10).stdout
                visible = shell_integration.visible_prompt(out.replace("\n", " "))
                self.assertFalse(Path(evil, "PWNED").exists(), style)
                self.assertFalse(Path(evil, "PWNED2").exists(), style)
                self.assertFalse(Path(base, "PWNED").exists(), style)
                self.assertNotIn("C:\\", visible)


# ================================================================ autocompletado
class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.engine = completion.CompletionEngine()
        self.engine.load_history(history_file([
            "git status", "ls -la", "git log --oneline", "export API_TOKEN=abc123",
            "mysql -pSecreto1"]))
        self.dir = Path(tempfile.mkdtemp(dir=_TMP))
        (self.dir / "carpeta con espacios").mkdir()
        (self.dir / "archivo$raro.txt").write_text("")
        (self.dir / ".oculto").write_text("")

    def test_history_inline(self):
        s = self.engine.suggest("git l", str(self.dir))
        self.assertEqual(s.inline, "og --oneline")
        self.assertEqual(s.items[0].display, "git log --oneline")
        self.assertEqual(s.items[0].insert, "og --oneline")       # solo el sufijo

    def test_sensitive_and_multiline_history_excluded(self):
        entries = self.engine.history_entries()
        self.assertFalse(any("TOKEN" in e or "Secreto" in e for e in entries))
        self.engine.add_history("echo uno\necho dos")
        self.assertFalse(any("\n" in e for e in self.engine.history_entries()))
        self.engine.add_history("curl -H 'Authorization: Bearer xyz'")
        self.assertFalse(any("Bearer" in e for e in self.engine.history_entries()))
        self.assertFalse(self.engine.suggest("export A", str(self.dir)))

    def test_commands_aliases_functions(self):
        s = self.engine.suggest("mifun", str(self.dir), aliases=["mialias"],
                                functions=["mifuncion"], use_history=False)
        self.assertEqual([c.display for c in s.items], ["mifuncion"])
        self.assertEqual(s.items[0].insert.strip(), "cion")
        self.assertEqual(s.items[0].kind, "function")
        s = self.engine.suggest("sudo mial", str(self.dir), aliases=["mialias"])
        self.assertEqual(s.items[0].insert.strip(), "ias")

    def test_files_are_escaped(self):
        s = self.engine.suggest("ls carp", str(self.dir), use_history=False)
        self.assertEqual(s.items[0].insert, "eta\\ con\\ espacios/")
        self.assertEqual(s.inline, "eta\\ con\\ espacios/")
        s = self.engine.suggest("cat arch", str(self.dir), use_history=False)
        self.assertEqual(s.items[0].insert.strip(), "ivo\\$raro.txt")
        hidden = self.engine.suggest("cat .", str(self.dir), use_history=False)
        self.assertIn(".oculto", [c.display for c in hidden.items])
        visible = self.engine.suggest("cat ", str(self.dir), use_history=False)
        self.assertNotIn(".oculto", [c.display for c in visible.items])

    def test_no_suggestions_for_quoting_or_empty(self):
        for line in ("", "   ", "echo \"ab", "echo $(ls", "x" * 600):
            self.assertFalse(self.engine.suggest(line, str(self.dir)), repr(line))

    def test_limits_and_speed(self):
        self.engine.load_history(history_file([f"orden-{i} --opcion" for i in range(6000)]))
        self.assertLessEqual(len(self.engine.history_entries()), completion.MAX_HISTORY)
        self.engine.suggest("orden-1", str(self.dir), limit=8)          # calienta la caché
        start = time.perf_counter()
        for _ in range(50):
            s = self.engine.suggest("orden-1", str(self.dir), limit=8)
        per_call = (time.perf_counter() - start) / 50
        self.assertLessEqual(len(s.items), 8)
        self.assertLess(per_call, 0.02, f"{per_call * 1000:.1f} ms por sugerencia")

    def test_suggestions_never_execute(self):
        """Generar sugerencias no lanza procesos (solo lee directorios)."""
        before = set(os.listdir("/proc"))
        marker = self.dir / "NO_EJECUTADO"
        self.engine.add_history(f"touch {marker}")
        self.engine.suggest("touch", str(self.dir))
        self.assertFalse(marker.exists())
        children = subprocess.run(["ps", "--ppid", str(os.getpid()), "-o", "pid="],
                                  capture_output=True, text=True).stdout.split()
        self.assertLessEqual(len(children), 1)        # solo el propio «ps»
        del before


# ============================================================ preferencias 2.1
class PreferencesTests(unittest.TestCase):
    def test_new_keys_in_schema_and_defaults(self):
        defaults = json.loads((ROOT / "config" / "defaults.json").read_text())
        for key in preferences.SCHEMA:
            node = defaults
            for part in key.split("."):
                self.assertIn(part, node, key)
                node = node[part]
        for key in ("completion.enabled", "completion.inline", "completion.menu",
                    "prompt.profile", "statusbar.visible", "statusbar.duration",
                    "appearance.font_profile"):
            self.assertIn(key, preferences.SCHEMA)

    def test_font_profile_and_statusbar_validation(self):
        prefs = new_prefs("p-font.json")
        self.assertEqual(prefs.get("appearance.font_profile"), "standard")
        prefs.set("appearance.font_profile", "cmd")
        self.assertEqual(prefs.get("appearance.font_profile"), "cmd")
        with self.assertRaises(ValueError):
            prefs.set("appearance.font_profile", "windows")
        self.assertEqual(prefs.get("appearance.font_profile"), "cmd")
        self.assertEqual(prefs.get("statusbar.duration"), 3)
        with self.assertRaises(ValueError):
            prefs.set("statusbar.duration", 99)
        self.assertEqual(prefs.get("statusbar.duration"), 3)

    def test_version_020_file_loads_with_new_defaults(self):
        """Un archivo de la 0.2.0 se lee sin perder valores y con las claves nuevas."""
        path = Path(_TMP, "p-020.json")
        storage.write_json_atomic(path, {"version": preferences.SCHEMA_VERSION,
                                         "preferences": {"appearance": {"font_size": 14}}})
        prefs = preferences.Preferences(Config.load_defaults().tree(), path)
        prefs.load()
        self.assertEqual(prefs.get("appearance.font_size"), 14)
        self.assertEqual(prefs.rejected_keys, [])
        self.assertTrue(prefs.get("completion.enabled"))
        self.assertEqual(prefs.get("prompt.profile"), "original")

    def test_cmd_font_is_free_and_never_microsoft(self):
        names = [name for name, _src in appearance.CMD_FONTS]
        for forbidden in ("Consolas", "Lucida Console", "Terminal", "Fixedsys"):
            self.assertNotIn(forbidden, names)
        for _name, source in appearance.CMD_FONTS:
            self.assertRegex(source, r"CC BY-SA|OFL")
        family, pixel, _source = appearance.cmd_font()
        self.assertTrue(family)
        self.assertIsInstance(pixel, bool)
        desc = appearance.font_description("Ubuntu Mono", 12, "cmd")
        self.assertEqual(desc.get_family(), family)
        self.assertEqual(appearance.font_description("Ubuntu Mono", 12).get_family(), "Ubuntu Mono")

    def test_gtk_theme_variant(self):
        variant = appearance.gtk_theme_variant("Mint-Y-Dark-Aqua", want_dark=False)
        if appearance.gtk_theme_exists("Mint-Y-Aqua"):
            self.assertEqual(variant, "Mint-Y-Aqua")
        self.assertEqual(appearance.gtk_theme_variant("TemaInexistente", want_dark=True), "")
        self.assertEqual(appearance.gtk_theme_variant("Mint-Y-Dark-Aqua", want_dark=True), "")


# ============================================================== barra de estado
@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class StatusBarTests(unittest.TestCase):
    def setUp(self):
        from nexoterminal import statusbar
        self.mod = statusbar
        self.bar = statusbar.StatusBar(1)

    def tearDown(self):
        self.bar.destroy()

    def test_messages_and_one_shot_timer(self):
        self.bar.show_message(self.mod.COPIED)
        self.assertEqual(self.bar.text, "Texto copiado")
        self.assertTrue(self.bar.timer_active)
        self.bar.show_message(self.mod.PASTED)               # reemplaza y reprograma
        self.assertEqual(self.bar.text, "Texto pegado")
        pump(2.2)                 # timeout_add_seconds agrupa disparos: hasta +1 s
        self.assertEqual(self.bar.text, "")
        self.assertFalse(self.bar.timer_active)

    def test_unknown_or_sensitive_text_is_rejected(self):
        with self.assertRaises(ValueError):
            self.bar.show_message("contraseña: hunter2")
        from nexoterminal.i18n import _
        for message in self.mod.MESSAGES:
            # Etapa 3.2: las constantes son el original en inglés; se muestra su traducción.
            self.assertNotRegex(message.lower(), r"successful|completed|finished")
            self.assertNotRegex(_(message).lower(), r"correctamente|éxito|terminó")
        self.assertEqual(_(self.mod.SENT), "Comando enviado a la terminal")

    def test_detail_is_truncated_and_single_line(self):
        self.bar.show_message(self.mod.BLOCKED, "x" * 300 + "\nsecreto")
        from nexoterminal.i18n import _
        self.assertLessEqual(len(self.bar.text),
                             len(_(self.mod.BLOCKED)) + 2 + self.mod.MAX_DETAIL + 1)
        self.assertNotIn("\n", self.bar.text)

    def test_destroy_cancels_timer(self):
        self.bar.show_message(self.mod.READY)
        source = self.bar._timer
        self.bar.destroy()
        self.assertIsNone(GLib.main_context_default().find_source_by_id(source))
        self.bar = self.mod.StatusBar(1)

    def test_info(self):
        self.bar.set_info("bash", 3, None)
        self.assertEqual(self.bar.tabs.get_text(), "3 pestañas")
        self.assertFalse(self.bar.busy.get_visible())
        self.bar.set_info("bash", 1, True)
        self.assertEqual(self.bar.tabs.get_text(), "1 pestaña")


# ======================================================== empaquetado y Nemo
class PackagingTests(unittest.TestCase):
    PKG = ROOT / "packaging"

    def test_desktop_entry_validates(self):
        desktop = self.PKG / "applications" / "tech.nexoaustral.NexoTerminal.desktop"
        tool = shutil.which("desktop-file-validate")
        if tool:
            result = subprocess.run([tool, str(desktop)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read(desktop, encoding="utf-8")
        entry = cp["Desktop Entry"]
        self.assertIn("TerminalEmulator", entry["Categories"])
        self.assertEqual(entry["Icon"], "tech.nexoaustral.NexoTerminal")
        self.assertTrue((self.PKG / "icons/hicolor/scalable/apps/"
                         "tech.nexoaustral.NexoTerminal.svg").is_file())
        self.assertNotIn("/home/", desktop.read_text())

    def test_nemo_actions(self):
        actions = sorted((self.PKG / "nemo" / "actions").glob("*.nemo_action"))
        self.assertEqual(len(actions), 2)
        seen = {}
        for path in actions:
            cp = configparser.ConfigParser(interpolation=None)
            cp.optionxform = str
            cp.read(path, encoding="utf-8")
            action = cp["Nemo Action"]
            self.assertEqual(action["UriScheme"], "file")
            self.assertEqual(action["Dependencies"], "nexoterminal;")
            self.assertTrue(action["Exec"].startswith("nexoterminal -d "))
            self.assertNotIn("Quote", action)
            # Etapa 3.2: inglés original y traducción al español.
            self.assertEqual(action["Name"], "Open in NexoTerminal")
            self.assertEqual(action["Name[es]"], "Abrir en NexoTerminal")
            self.assertTrue(action["Comment"].startswith("Open a NexoTerminal terminal in"))
            self.assertTrue(action["Comment[es]"].startswith("Abre una terminal de NexoTerminal"))
            seen[action["Selection"]] = action["Exec"]
        self.assertEqual(seen, {"s": "nexoterminal -d %F", "none": "nexoterminal -d %P"})

    def test_paths_with_special_characters_survive_argv(self):
        """Nemo entrega la ruta escapada; al separar argumentos llega intacta."""
        for name in ("con espacios", "comillas \"dobles\" y 'simples'", "dólar $HOME `id`",
                     "ñandú 漢字", "punto;coma&y|tubería"):
            quoted = GLib.shell_quote(f"/tmp/{name}")
            ok, argv = GLib.shell_parse_argv(f"nexoterminal -d {quoted}")
            self.assertTrue(ok)
            self.assertEqual(argv, ["nexoterminal", "-d", f"/tmp/{name}"])

    def test_no_personal_paths_in_sources(self):
        user = os.environ.get("USER") or ""
        for path in list((ROOT / "src").rglob("*.py")) + list((ROOT / "config").glob("*.json")) \
                + list((ROOT / "assets" / "shell").glob("*")):
            text = path.read_text(encoding="utf-8")
            # «/home/usuario» y «/home/user» son ejemplos de la interfaz (español e inglés).
            self.assertNotIn("/home/", text.replace("/home/usuario", "").replace("/home/user/", ""),
                             path)
            if user and len(user) > 3:
                self.assertNotIn(user, text, path)

    def test_gitignore_excludes_private_data(self):
        text = (ROOT / ".gitignore").read_text()
        for pattern in ("backups/", "__pycache__/", ".env", "*_history", "preferences*.json"):
            self.assertIn(pattern, text)


# ============================================================ guardar la salida
class OutputTests(unittest.TestCase):
    def test_write_bytes_atomic(self):
        path = Path(_TMP, "salida.txt")
        storage.write_bytes_atomic(path, "línea ñ\n".encode())
        self.assertEqual(path.read_text(encoding="utf-8"), "línea ñ\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([p for p in Path(_TMP).iterdir() if p.name.startswith(".salida")], [])


if __name__ == "__main__":
    unittest.main()
