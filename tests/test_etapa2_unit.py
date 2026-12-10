# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 2 — pruebas unitarias (sin interfaz): persistencia, validación,
migración, accesos rápidos, favoritos, historial, disponibilidad de la sesión,
atajos e importación/exportación."""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import json
import os
import stat
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from nexoterminal import (exchange, favorites, geometry, history, keybindings,  # noqa: E402
                          launchers, preferences, readiness, storage)
from nexoterminal.config import Config  # noqa: E402
from nexoterminal.readiness import State  # noqa: E402


def defaults_tree():
    return Config.load_defaults().tree()


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nexo-e2-"))

    def mode(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)


# ------------------------------------------------------------------ storage
class StorageTest(TempDirTest):
    def test_atomic_write_permissions_and_no_leftovers(self):
        target = self.tmp / "app" / "datos.json"
        storage.write_json_atomic(target, {"a": 1, "texto": "ñ €"})
        self.assertEqual(json.loads(target.read_text("utf-8")), {"a": 1, "texto": "ñ €"})
        self.assertEqual(self.mode(target), 0o600)
        self.assertEqual(self.mode(target.parent), 0o700)
        storage.write_json_atomic(target, {"a": 2})
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ["datos.json"])

    def test_failed_write_keeps_previous_file(self):
        target = self.tmp / "datos.json"
        storage.write_json_atomic(target, {"bueno": True})
        with self.assertRaises(TypeError):
            storage.write_json_atomic(target, {"malo": object()})   # no serializable
        self.assertEqual(json.loads(target.read_text()), {"bueno": True})
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["datos.json"])

    def test_corrupt_file_is_quarantined_not_deleted(self):
        target = self.tmp / "preferences.json"
        target.write_text('{"version": 2, "preferences": {', "utf-8")
        result = storage.read_json(target)
        self.assertEqual(result.status, "corrupt")
        self.assertFalse(target.exists())
        self.assertTrue(Path(result.backup).exists())
        self.assertIn(".corrupto-", result.backup)
        self.assertEqual(Path(result.backup).read_text("utf-8"), '{"version": 2, "preferences": {')

    def test_non_object_and_binary_are_corrupt(self):
        for content in (b"[1, 2, 3]", b"\xff\xfe\x00basura", b""):
            target = self.tmp / "x.json"
            target.write_bytes(content)
            self.assertEqual(storage.read_json(target).status, "corrupt", content)

    def test_missing_and_unreadable(self):
        self.assertEqual(storage.read_json(self.tmp / "no.json").status, "missing")
        if os.geteuid() != 0:
            target = self.tmp / "privado.json"
            target.write_text("{}")
            target.chmod(0)
            try:
                result = storage.read_json(target)
                self.assertEqual(result.status, "unreadable")
                self.assertTrue(target.exists())            # nunca se aparta ni se borra
            finally:
                target.chmod(0o600)


# -------------------------------------------------------------- preferences
class PreferencesTest(TempDirTest):
    def make(self):
        prefs = preferences.Preferences(defaults_tree(), self.tmp / "preferences.json")
        prefs.load()
        return prefs

    def test_defaults_and_validation(self):
        prefs = self.make()
        self.assertEqual(prefs.get("appearance.theme"), "dark")
        self.assertEqual(prefs.get("terminal.scrollback_lines"), 10000)
        self.assertEqual(len(prefs.get("sidebar.tools")), len(preferences.TOOL_IDS))
        for key, bad in (("appearance.theme", "rosa"), ("terminal.scrollback_lines", -5),
                         ("appearance.opacity", 10), ("appearance.color_scheme", "rojo"),
                         ("sidebar.icon_size", 19), ("terminal.confirm_close", "sí")):
            with self.assertRaises(ValueError, msg=key):
                prefs.set(key, bad)
        self.assertFalse((self.tmp / "preferences.json").exists())   # nada escrito

    def test_only_differences_are_stored_and_persist(self):
        prefs = self.make()
        changes = []
        prefs.connect("changed", lambda _p, key: changes.append(key))
        self.assertTrue(prefs.set("appearance.theme", "light"))
        self.assertFalse(prefs.set("appearance.theme", "light"))          # sin cambio
        prefs.set("appearance.font_size", 13)
        prefs.set("sidebar.position", "right")
        prefs.set("sidebar.position", "left")                               # vuelve al predeterminado
        prefs.flush()
        stored = json.loads((self.tmp / "preferences.json").read_text())
        self.assertEqual(stored["version"], preferences.SCHEMA_VERSION)
        self.assertEqual(stored["preferences"], {"appearance": {"font_size": 13.0,
                                                                "theme": "light"}})
        self.assertEqual(changes, ["appearance.theme", "appearance.font_size",
                                   "sidebar.position", "sidebar.position"])
        reopened = self.make()
        self.assertEqual(reopened.get("appearance.theme"), "light")
        self.assertEqual(reopened.get("appearance.font_size"), 13.0)

    def test_invalid_values_in_file_fall_back_individually(self):
        (self.tmp / "preferences.json").write_text(json.dumps({
            "version": 2,
            "preferences": {"appearance": {"theme": "light", "opacity": 5,
                                           "cursor_shape": "triangulo"},
                            "terminal": {"scrollback_lines": "muchas"},
                            "desconocida": {"x": 1}}}))
        prefs = self.make()
        self.assertEqual(prefs.get("appearance.theme"), "light")
        self.assertEqual(prefs.get("appearance.opacity"), 100)
        self.assertEqual(prefs.get("appearance.cursor_shape"), "block")
        self.assertEqual(prefs.get("terminal.scrollback_lines"), 10000)
        self.assertEqual(sorted(prefs.rejected_keys), ["appearance.cursor_shape",
                                                       "appearance.opacity",
                                                       "terminal.scrollback_lines"])

    def test_corrupt_preferences_use_defaults(self):
        (self.tmp / "preferences.json").write_text("esto no es JSON")
        prefs = self.make()
        self.assertEqual(prefs.load_result.status, "corrupt")
        self.assertEqual(prefs.get("appearance.theme"), "dark")
        self.assertEqual(len(list(self.tmp.glob("preferences.json.corrupto-*"))), 1)

    def test_migration_from_stage1_format(self):
        v1 = {"version": 1,
              "appearance": {"theme": "dark", "font": "DejaVu Sans Mono 13",
                             "scrollback_lines": 5000, "audible_bell": True},
              "sidebar": {"visible": False, "position": "right"},
              "startup": {"working_directory": "/proyectos"},
              "favorites": [{"name": "Proyectos", "path": "/proyectos"}]}
        (self.tmp / "preferences.json").write_text(json.dumps(v1))
        prefs = self.make()
        self.assertEqual(prefs.migrated_from, 1)
        self.assertEqual(prefs.get("appearance.font"), "DejaVu Sans Mono")
        self.assertEqual(prefs.get("appearance.font_size"), 13.0)
        self.assertEqual(prefs.get("terminal.scrollback_lines"), 5000)
        self.assertTrue(prefs.get("terminal.audible_bell"))
        self.assertFalse(prefs.get("sidebar.visible"))
        self.assertEqual(prefs.get("sidebar.position"), "right")
        self.assertEqual(prefs.get("startup.directory_mode"), "custom")
        self.assertEqual(prefs.get("startup.directory"), "/proyectos")
        self.assertEqual(prefs.migrated_favorites, v1["favorites"])
        migrated = json.loads((self.tmp / "preferences.json").read_text())
        self.assertEqual(migrated["version"], preferences.SCHEMA_VERSION)   # 3 desde la 0.3.0-beta.2
        backup = self.tmp / "preferences.json.v1.bak"
        self.assertEqual(json.loads(backup.read_text()), v1)
        self.assertEqual(self.mode(backup), 0o600)

    def test_newer_file_version_is_kept(self):
        (self.tmp / "preferences.json").write_text(json.dumps(
            {"version": 9, "preferences": {"appearance": {"theme": "light"}}}))
        prefs = self.make()
        prefs.set("appearance.font_size", 12)
        prefs.flush()
        self.assertEqual(json.loads((self.tmp / "preferences.json").read_text())["version"], 9)

    def test_reset_and_replace(self):
        prefs = self.make()
        prefs.set("appearance.theme", "light")
        prefs.set("tabs.always_show", True)
        changed = prefs.reset()
        self.assertEqual(sorted(changed), ["appearance.theme", "tabs.always_show"])
        self.assertEqual(prefs.overrides(), {})
        changed = prefs.replace_overrides({"appearance.opacity": 80})
        self.assertEqual(changed, ["appearance.opacity"])

    def test_tools_normalized(self):
        prefs = self.make()
        prefs.set("sidebar.tools", [{"id": "find", "visible": False}, {"id": "nada"},
                                    {"id": "find"}, {"id": "copy", "visible": True}])
        tools = prefs.get("sidebar.tools")
        self.assertEqual([t["id"] for t in tools][:2], ["find", "copy"])
        self.assertEqual(sorted(t["id"] for t in tools), sorted(preferences.TOOL_IDS))
        self.assertFalse(tools[0]["visible"])

    def test_shortcuts_validation(self):
        prefs = self.make()
        prefs.set("shortcuts", {"win.new-tab": ["<Ctrl><Shift>y"], "win.inexistente": ["F2"],
                                "win.copy": [3]})
        self.assertEqual(prefs.get("shortcuts"), {"win.new-tab": ["<Ctrl><Shift>y"]})


# ---------------------------------------------------------------- launchers
class LauncherTest(TempDirTest):
    def test_examples(self):
        items = launchers.default_launchers()
        names = [i.name for i in items]
        for expected in ("Proyectos", "Carpeta personal", "Claude Code", "Git Status",
                         "Limpiar pantalla", "Actualizar información de repositorios",
                         "Estado del sistema"):
            self.assertIn(expected, names)
        self.assertTrue(all(i.mode == "insert" for i in items))
        commands = {i.name: i.command for i in items}
        self.assertEqual(commands["Git Status"], "git status")
        self.assertEqual(commands["Actualizar información de repositorios"], "sudo apt update")
        self.assertEqual(commands["Estado del sistema"], "free -h")
        self.assertEqual(commands["Claude Code"], "claude")

    def test_validation(self):
        ok = launchers.validate({"name": "  Hola  ", "command": "echo hola\n"})
        self.assertEqual((ok.name, ok.command, ok.mode), ("Hola", "echo hola", "insert"))
        bad = [
            {"command": "ls"},
            {"name": "x", "command": ""},
            {"name": "x", "command": "rm -rf /tmp/x\x03"},
            {"name": "x", "command": "a\x1b[200~b"},
            {"name": "x", "command": "uno\ndos", "mode": "insert"},
            {"name": "x", "command": "ls", "mode": "ejecutar-todo"},
            {"name": "x", "mode": "new-tab-dir"},
            {"name": "x" * 61, "command": "ls"},
        ]
        for data in bad:
            with self.assertRaises(ValueError, msg=data):
                launchers.validate(data)
        multi = launchers.validate({"name": "x", "command": "uno\ndos", "mode": "run"})
        self.assertEqual(multi.command, "uno\ndos")
        self.assertEqual(launchers.validate({"name": "x", "mode": "new-tab-dir",
                                             "directory": "/tmp"}).command, "")

    def test_special_characters_preserved_and_compose(self):
        command = """printf '%s\\n' "a b" 'c"d' $'e\\tf' \\$HOME ñandú `echo x` | cat"""
        item = launchers.validate({"name": "Especial", "command": command, "mode": "run",
                                   "directory": "/tmp/con espacios/y'comilla"})
        self.assertEqual(item.command, command)
        self.assertEqual(launchers.compose(item),
                         "cd -- '/tmp/con espacios/y'\"'\"'comilla' && " + command)
        item.mode = "new-tab-run"
        self.assertEqual(launchers.compose(item), command)

    def test_store_crud_persistence(self):
        file = self.tmp / "launchers.json"
        store = launchers.LauncherStore(file)
        store.load()
        self.assertEqual(len(store.items()), 7)
        self.assertFalse(file.exists())                       # sin escritura al cargar
        events = []
        store.connect("changed", lambda *_: events.append(1))
        new = store.add(launchers.Launcher(name="Pruebas", command="make test", mode="run",
                                           confirm=True))
        self.assertEqual(self.mode(file), 0o600)
        edited = store.get(new.id)
        edited.command = "make check"
        store.update(edited)
        copy = store.duplicate(new.id)
        self.assertEqual(copy.name, "Pruebas (copia)")
        self.assertNotEqual(copy.id, new.id)
        self.assertTrue(store.move(copy.id, -8))
        self.assertEqual(store.items()[0].id, copy.id)
        self.assertFalse(store.move(copy.id, -1))
        store.remove(store.items()[1].id)
        self.assertEqual(len(events), 5)
        again = launchers.LauncherStore(file)
        again.load()
        self.assertEqual([(i.id, i.command) for i in again.items()],
                         [(i.id, i.command) for i in store.items()])
        self.assertEqual(again.get(new.id).command, "make check")
        self.assertTrue(again.get(new.id).confirm)

    def test_store_rejects_invalid_entries(self):
        file = self.tmp / "launchers.json"
        file.write_text(json.dumps({"version": 1, "launchers": [
            {"name": "bueno", "command": "ls", "id": "abc"},
            {"name": "malo", "command": "x\x07"},
            {"name": "duplicado", "command": "pwd", "id": "abc"},
            "texto"]}))
        store = launchers.LauncherStore(file)
        store.load()
        self.assertEqual([i.name for i in store.items()], ["bueno", "duplicado"])
        self.assertEqual(store.rejected, 2)
        self.assertNotEqual(store.items()[0].id, store.items()[1].id)

    def test_corrupt_launchers_keep_examples(self):
        file = self.tmp / "launchers.json"
        file.write_text("{roto")
        store = launchers.LauncherStore(file)
        store.load()
        self.assertEqual(store.load_result.status, "corrupt")
        self.assertEqual(len(store.items()), 7)


# ---------------------------------------------------------------- favoritos
class FavoritesTest(TempDirTest):
    def test_path_status(self):
        real = self.tmp / "real"
        real.mkdir()
        link = self.tmp / "enlace"
        link.symlink_to(real)
        (self.tmp / "archivo").write_text("x")
        self.assertEqual(favorites.path_status(str(link)), "ok")
        self.assertEqual(favorites.path_status(str(self.tmp / "no-existe")), "missing")
        self.assertEqual(favorites.path_status(str(self.tmp / "archivo")), "not-dir")
        self.assertEqual(favorites.path_status("/media/nadie/DISCO_NEXO/x"), "unmounted")
        self.assertEqual(favorites.path_status("~"), "ok")
        if os.geteuid() != 0:
            locked = self.tmp / "cerrado"
            locked.mkdir()
            locked.chmod(0)
            try:
                self.assertEqual(favorites.path_status(str(locked)), "no-access")
            finally:
                locked.chmod(0o700)
        self.assertFalse((self.tmp / "no-existe").exists())   # nunca se crea

    def test_store_keeps_logical_paths(self):
        file = self.tmp / "favorites.json"
        store = favorites.FavoritesStore(file, seed=[{"name": "Proyectos", "path": "/proyectos"},
                                                     {"name": "mal", "path": "relativa"}])
        store.load()
        self.assertEqual([d.path for d in store.directories()], ["/proyectos"])
        store.add_directory("~/no/existe/todavía")
        store.add_directory("/tmp", name="Temporal")
        store.update_directory(1, "Futuro", "~/no/existe/todavía")
        self.assertTrue(store.move_directory(2, -2))
        self.assertEqual([d.name for d in store.directories()], ["Temporal", "Proyectos", "Futuro"])
        self.assertTrue(store.toggle_command("git status"))
        self.assertTrue(store.is_favorite_command("git status"))
        again = favorites.FavoritesStore(file)
        again.load()
        self.assertEqual([d.path for d in again.directories()],
                         ["/tmp", "/proyectos", "~/no/existe/todavía"])
        self.assertEqual(again.commands(), ["git status"])
        self.assertFalse(os.path.exists(os.path.expanduser("~/no/existe")))
        self.assertFalse(again.toggle_command("git status"))
        again.remove_directory(0)
        self.assertEqual(len(again.directories()), 2)
        with self.assertRaises(ValueError):
            again.add_directory("relativa/sin/barra")


# ---------------------------------------------------------------- historial
class HistoryTest(TempDirTest):
    def test_parse_bash_with_timestamps(self):
        text = "#1700000000\nls -la\n#1700000001\ngit status\nls -la\n\n"
        self.assertEqual(history.parse_bash(text), ["ls -la", "git status", "ls -la"])
        self.assertEqual(history.unique_newest_first(history.parse_bash(text)),
                         ["ls -la", "git status"])

    def test_parse_zsh_extended(self):
        text = ": 1700000000:0;echo uno\n: 1700000001:0;for i in 1 2; do\\\necho $i\\\ndone\n"
        self.assertEqual(history.parse_zsh(text), ["echo uno", "for i in 1 2; do\necho $i\ndone"])

    def test_sensitive_lines(self):
        for line in ("export API_TOKEN=abc123", "curl -H 'Authorization: Bearer abcdefghijk'",
                     "mysql -u root -pSecreto db", "git clone https://user:clave@host/repo",
                     "PASSWORD=hunter2 ./run", "echo ghp_abcdefghijklmnopqrstuvwxyz0123",
                     "sshpass -p clave ssh host"):
            self.assertTrue(history.looks_sensitive(line), line)
        for line in ("git status", "passwd", "ls ~/tokens", "grep password README.md",
                     "sudo apt update"):
            self.assertFalse(history.looks_sensitive(line), line)

    def test_load_is_read_only_and_respects_histfile(self):
        hist = self.tmp / "hist"
        hist.write_text("ls\nexport TOKEN=xyz\ngit status\nls\n")
        before = (hist.stat().st_mtime_ns, hist.read_bytes())
        entries, path, hidden, error = history.load(hist)
        self.assertEqual((entries, hidden, error), (["ls", "git status"], 1, ""))
        entries, *_ = history.load(hist, hide_sensitive=False)
        self.assertEqual(entries, ["ls", "git status", "export TOKEN=xyz"])
        self.assertEqual((hist.stat().st_mtime_ns, hist.read_bytes()), before)
        self.assertIsNone(history.history_file("bash", {"HISTFILE": ""}))
        self.assertIsNone(history.history_file("bash", {"HISTFILE": "/dev/null"}))
        self.assertEqual(history.history_file("bash", {"HISTFILE": str(hist)}), hist)
        self.assertEqual(history.history_file("zsh", {}).name, ".zsh_history")
        self.assertEqual(history.load(self.tmp / "no")[3],
                         "Todavía no existe un archivo de historial.")

    def test_tail_and_matches(self):
        hist = self.tmp / "grande"
        hist.write_text("".join(f"comando {i}\n" for i in range(2000)))
        text = history.read_tail(hist, max_bytes=100)
        self.assertTrue(text.startswith("comando "))
        self.assertTrue(text.rstrip().endswith("comando 1999"))
        self.assertTrue(history.matches("git commit -m 'x'", "GIT  commit"))
        self.assertFalse(history.matches("git status", "git push"))


# ------------------------------------------------------------- disponibilidad
class ReadinessTest(unittest.TestCase):
    RL = 0                                   # readline: sin ICANON ni ECHO
    CANON = termios.ICANON | termios.ECHO
    SECRET = termios.ICANON                  # canónico sin eco

    def c(self, lflag, before="usuario@equipo:~$", after="", fg=100, shell=100):
        return readiness.classify(fg, shell, lflag, before, after)

    def test_states(self):
        self.assertIs(self.c(self.RL), State.READY)
        self.assertIs(self.c(self.RL, "~/proyectos ❯"), State.READY)
        self.assertIs(self.c(self.RL, "root@equipo:/#"), State.READY)
        self.assertIs(self.c(self.RL, "usuario@equipo:~$ git sta"), State.EDITING)
        self.assertIs(self.c(self.RL, "usuario@equipo:~$ echo $"), State.EDITING)
        self.assertIs(self.c(self.RL, "usuario@equipo:~$", after="texto"), State.EDITING)
        self.assertIs(self.c(self.RL, ">"), State.EDITING)              # prompt secundario
        self.assertIs(self.c(self.RL, ""), State.EDITING)
        self.assertIs(self.c(self.SECRET, "Clave:"), State.PASSWORD)    # read -s / sudo
        self.assertIs(self.c(self.SECRET, "[sudo] contraseña:", fg=200), State.PASSWORD)
        self.assertIs(self.c(self.CANON, ""), State.SHELL_BUSY)          # función con read
        self.assertIs(self.c(self.CANON, "", fg=200), State.PROGRAM)     # sleep
        self.assertIs(self.c(self.RL, "", fg=200), State.PROGRAM)        # vim, ssh, claude
        self.assertIs(self.c(None), State.UNKNOWN)
        self.assertIs(self.c(self.RL, shell=-1), State.UNKNOWN)
        self.assertIs(self.c(self.RL, fg=-1), State.UNKNOWN)

    def test_policies(self):
        allow, confirm, block = readiness.ALLOW, readiness.CONFIRM, readiness.BLOCK
        expected_insert = {State.READY: allow, State.EDITING: allow, State.SHELL_BUSY: confirm,
                           State.PROGRAM: confirm, State.PASSWORD: block, State.UNKNOWN: block}
        for state, policy in expected_insert.items():
            self.assertEqual(readiness.insert_policy(state), policy, state)
            self.assertEqual(readiness.run_policy(state),
                             allow if state is State.READY else block, state)


# ------------------------------------------------------------------- atajos
class ShortcutConflictTest(unittest.TestCase):
    def setUp(self):
        self.table = keybindings.effective({})

    def test_rejections(self):
        check = keybindings.check_accel
        self.assertIn("Nueva pestaña", check("win.find", "<Ctrl><Shift>t", self.table))
        self.assertIn("control", check("win.find", "<Ctrl>c", self.table))
        self.assertIn("control", check("win.find", "<Ctrl>r", self.table))
        self.assertTrue(check("win.find", "a", self.table))
        self.assertTrue(check("win.find", "<Shift>a", self.table))
        self.assertTrue(check("win.find", "<Alt>b", self.table))
        self.assertTrue(check("win.find", "Return", self.table))
        self.assertTrue(check("win.find", "sin-sentido", self.table))
        self.assertEqual(check("win.find", "<Ctrl><Shift>y", self.table), "")
        self.assertEqual(check("win.find", "F12", self.table), "")
        self.assertEqual(check("win.find", "<Ctrl><Shift>f", self.table), "")   # su propio atajo
        self.assertEqual(check("win.history", "<Ctrl><Alt>h", self.table), "")

    def test_effective_and_conflicts(self):
        self.assertEqual(keybindings.find_conflicts(self.table), [])
        table = keybindings.effective({"win.find": ["<Ctrl><Shift>t"], "win.copy": []})
        conflicts = keybindings.find_conflicts(table)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(dict((a, k) for a, k, _l in table)["win.copy"], [])
        self.assertEqual(keybindings.accel_label("win.preferences", {}), "Ctrl+,")


# ------------------------------------------------------- importar / exportar
class ExchangeTest(TempDirTest):
    def stores(self, sub):
        base = self.tmp / sub
        prefs = preferences.Preferences(defaults_tree(), base / "preferences.json")
        prefs.load()
        store = launchers.LauncherStore(base / "launchers.json")
        store.load()
        favs = favorites.FavoritesStore(base / "favorites.json",
                                        seed=Config.load_defaults().get("favorites"))
        favs.load()
        return prefs, store, favs

    def test_roundtrip(self):
        prefs, store, favs = self.stores("origen")
        prefs.set("appearance.theme", "light")
        prefs.set("sidebar.position", "right")
        store.add(launchers.Launcher(name="Desplegar", command="./deploy.sh 'prod env'",
                                     mode="new-tab-run", confirm=True))
        favs.add_directory("/tmp", "Temporal")
        favs.toggle_command("git log")
        file = self.tmp / "export.json"
        exchange.export_to_file(file, prefs, store, favs)
        self.assertEqual(self.mode(file), 0o600)
        bundle = exchange.read_file(file)
        prefs2, store2, favs2 = self.stores("destino")
        exchange.apply(bundle, prefs2, store2, favs2)
        self.assertEqual(prefs2.get("appearance.theme"), "light")
        self.assertEqual(prefs2.get("sidebar.position"), "right")
        self.assertEqual([i.command for i in store2.items()], [i.command for i in store.items()])
        self.assertEqual([d.path for d in favs2.directories()], ["/proyectos", "~", "/tmp"])
        self.assertEqual(favs2.commands(), ["git log"])

    def test_import_forces_confirmation_and_validates(self):
        data = {"format": exchange.FORMAT, "version": 1,
                "launchers": [{"name": "Peligro", "command": "rm -rf ~/basura", "mode": "run"},
                              {"name": "Escape", "command": "x\x1b", "mode": "insert"},
                              {"name": "Insertar", "command": "ls", "mode": "insert"}],
                "preferences": {"version": 2, "preferences": {"appearance": {"opacity": 1}}}}
        bundle = exchange.parse(data)
        self.assertEqual([i.name for i in bundle.launchers], ["Peligro", "Insertar"])
        self.assertTrue(bundle.launchers[0].confirm)
        self.assertFalse(bundle.launchers[1].confirm)
        self.assertEqual(bundle.forced_confirmation, 1)
        self.assertEqual(bundle.rejected, 2)
        self.assertEqual(bundle.preferences, {})

    def test_merge_and_invalid_files(self):
        prefs, store, favs = self.stores("mezcla")
        bundle = exchange.parse({"format": exchange.FORMAT, "version": 1, "launchers": [
            {"name": "Git Status", "command": "git status", "mode": "insert", "id": "ejemplo4"},
            {"name": "Nuevo", "command": "uptime", "id": "ejemplo1"}]})
        exchange.apply(bundle, prefs, store, favs, merge_launchers=True)
        items = store.items()
        self.assertEqual(len(items), 8)
        self.assertEqual(len({i.id for i in items}), 8)
        for bad in ({"format": "otro"}, {"format": exchange.FORMAT, "version": 99},
                    {"format": exchange.FORMAT, "version": 1}, []):
            with self.assertRaises(ValueError):
                exchange.parse(bad)
        junk = self.tmp / "basura.json"
        junk.write_text("no es json")
        with self.assertRaises(ValueError):
            exchange.read_file(junk)


# ------------------------------------------------------------------ ventana
class GeometryTest(TempDirTest):
    def test_save_load_and_no_rewrite(self):
        file = self.tmp / "window.json"
        self.assertIsNone(geometry.load(file))
        geom = geometry.Geometry(1200, 800, 40, 50, True)
        geometry.save(file, geom)
        self.assertEqual(geometry.load(file), geom)
        mtime = file.stat().st_mtime_ns
        time.sleep(0.01)
        geometry.save(file, geom)                          # sin cambios: no se escribe
        self.assertEqual(file.stat().st_mtime_ns, mtime)
        file.write_text(json.dumps({"width": 10, "height": 10}))
        self.assertIsNone(geometry.load(file))            # valores absurdos: se ignoran


if __name__ == "__main__":
    unittest.main()
