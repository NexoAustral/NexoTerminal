# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Motor de sugerencias del autocompletado (lógica pura, sin interfaz).

Fuentes, todas locales y consultadas bajo demanda:

- historial: el archivo de historial del shell y las órdenes que Bash añade a
  su historial durante la sesión (respeta HISTCONTROL/HISTIGNORE). Siempre
  se excluyen las líneas que parecen contener secretos (filtro heurístico);
- órdenes: alias y funciones de la sesión, órdenes internas de Bash y
  ejecutables del PATH (lista en memoria, revalidada con el mtime de cada
  directorio del PATH);
- archivos y directorios del directorio actual o de la ruta escrita.

Toda sugerencia **prolonga** lo escrito: aceptarla solo añade texto al final de
la línea (nunca borra ni ejecuta). Las consultas tienen límites de tamaño para
no bloquear el hilo de la interfaz.
"""

import os
from dataclasses import dataclass, field

from . import history

MAX_HISTORY = 5000
MAX_DIR_ENTRIES = 3000        # entradas leídas como máximo por directorio
MAX_LINE = 512                # no se sugiere sobre líneas más largas

BASH_BUILTINS = (
    "alias", "bg", "bind", "break", "builtin", "caller", "cd", "command", "compgen",
    "complete", "compopt", "continue", "declare", "dirs", "disown", "echo", "enable",
    "eval", "exec", "exit", "export", "false", "fc", "fg", "getopts", "hash", "help",
    "history", "jobs", "kill", "let", "local", "logout", "mapfile", "popd", "printf",
    "pushd", "pwd", "read", "readarray", "readonly", "return", "set", "shift", "shopt",
    "source", "suspend", "test", "times", "trap", "true", "type", "typeset", "ulimit",
    "umask", "unalias", "unset", "wait", "if", "then", "else", "elif", "fi", "case",
    "esac", "for", "select", "while", "until", "do", "done", "function", "time",
)

# Tras estas órdenes, la palabra siguiente vuelve a ser una orden.
COMMAND_PREFIXES = ("sudo", "time", "env", "nohup", "exec", "command", "builtin", "xargs",
                    "nice", "watch", "which", "type", "man", "timeout", "strace")

# Caracteres que hay que escapar al insertar un nombre de archivo.
_SHELL_SPECIAL = set(" \t\n\"'\\|&;()<>$`*?[]#!{}~=%^")
# Si lo escrito contiene comillas o escapes, la palabra no se completa con
# archivos (habría que reinterpretar el entrecomillado: se deja a Tab).
_QUOTING = set("\"'\\`$")


@dataclass
class Candidate:
    display: str              # lo que se muestra en el menú
    insert: str               # texto que se añadiría al final de la línea
    kind: str                 # history | command | alias | function | dir | file


@dataclass
class Suggestions:
    inline: str = ""                          # texto predictivo (sufijo)
    items: list = field(default_factory=list)  # menú

    def __bool__(self):
        return bool(self.inline or self.items)


def shell_escape(name: str) -> str:
    return "".join("\\" + ch if ch in _SHELL_SPECIAL else ch for ch in name)


class PathCommands:
    """Ejecutables del PATH: se leen al primer uso y se revalidan por mtime."""

    def __init__(self):
        self._dirs = ()
        self._mtimes = ()
        self._names = []

    def names(self, path_var: str = None) -> list:
        dirs = tuple(d for d in (path_var or os.environ.get("PATH", "")).split(":")
                     if d and os.path.isabs(d))
        mtimes = []
        for d in dirs:
            try:
                mtimes.append(os.stat(d).st_mtime_ns)
            except OSError:
                mtimes.append(0)
        mtimes = tuple(mtimes)
        if dirs != self._dirs or mtimes != self._mtimes:
            self._dirs, self._mtimes = dirs, mtimes
            found = set()
            for d in dirs:
                try:
                    with os.scandir(d) as it:
                        for count, entry in enumerate(it):
                            if count >= 20000:
                                break
                            try:
                                if entry.is_file() and os.access(entry.path, os.X_OK):
                                    found.add(entry.name)
                            except OSError:
                                pass
                except OSError:
                    pass
            self._names = sorted(found)
        return self._names


class CompletionEngine:
    """Calcula sugerencias. Una instancia por aplicación (el historial se
    comparte entre pestañas, como lo comparte Bash al cerrar cada sesión)."""

    def __init__(self):
        self._history = []          # más reciente primero, sin duplicados
        self._history_loaded = False
        self._history_source = None
        self.path_commands = PathCommands()

    # -- historial ---------------------------------------------------------
    def load_history(self, source=None) -> None:
        """Lee el archivo de historial del shell (solo lectura, al primer uso)."""
        self._history_source = source
        entries, _path, _hidden, _error = history.load(source, hide_sensitive=True)
        known = set(self._history)
        self._history += [e for e in entries if e not in known and "\n" not in e]
        del self._history[MAX_HISTORY:]
        self._history_loaded = True

    def add_history(self, command: str) -> None:
        command = command.strip()
        if not command or "\n" in command or history.looks_sensitive(command):
            return
        if command in self._history:
            self._history.remove(command)
        self._history.insert(0, command)
        del self._history[MAX_HISTORY:]

    def history_entries(self) -> list:
        if not self._history_loaded:
            self.load_history(self._history_source)
        return self._history

    # -- sugerencias -------------------------------------------------------
    def suggest(self, line: str, cwd: str, aliases=(), functions=(), *, use_history=True,
                use_commands=True, use_files=True, limit: int = 8) -> Suggestions:
        result = Suggestions()
        if not line.strip() or len(line) > MAX_LINE or "\n" in line:
            return result
        seen = set()

        def add(candidate):
            if candidate.insert and candidate.display not in seen and len(result.items) < limit:
                seen.add(candidate.display)
                result.items.append(candidate)

        history_matches = []
        if use_history:
            for entry in self.history_entries():
                if entry.startswith(line) and len(entry) > len(line):
                    history_matches.append(entry)
                    if len(history_matches) >= limit:
                        break
            if history_matches:
                result.inline = history_matches[0][len(line):]

        # Las líneas del historial más recientes van primero en el menú.
        for entry in history_matches[:3]:
            add(Candidate(entry, entry[len(line):], "history"))

        word, first_word = _current_word(line)
        if word is not None and not (_QUOTING & set(word)):
            if first_word and "/" not in word:
                if use_commands:
                    for kind, names in (("alias", aliases), ("function", functions),
                                        ("command", BASH_BUILTINS),
                                        ("command", self.path_commands.names())):
                        for name in names:
                            if name.startswith(word) and name != word:
                                add(Candidate(name, name[len(word):] + " ", kind))
                        if len(result.items) >= limit:
                            break
            elif use_files and word:
                for candidate in _file_candidates(word, cwd, limit):
                    add(candidate)
        # El historial completa el resto del menú (líneas completas).
        for entry in history_matches:
            add(Candidate(entry, entry[len(line):], "history"))
        # Sin historial, el texto predictivo solo aparece si no hay ambigüedad.
        if not result.inline and len(result.items) == 1:
            result.inline = result.items[0].insert.rstrip(" ")
        return result


def _current_word(line: str):
    """Palabra que se está escribiendo y si es la primera de la orden.

    Devuelve ``(None, False)`` si la línea termina en un espacio (palabra
    nueva sin texto) y ``("", …)`` no se usa: sin texto no se sugieren archivos.
    """
    if line.endswith((" ", "\t")):
        return None, False
    head, _sep, word = line.rpartition(" ")
    stripped = head.strip()
    first = (not stripped or stripped.endswith(("|", "&&", "||", ";", "(", "&", "$(", "`"))
             or stripped.split()[-1] in COMMAND_PREFIXES)
    return word, first


def _file_candidates(word: str, cwd: str, limit: int) -> list:
    directory, _sep, prefix = word.rpartition("/")
    if word.startswith("~") and "/" not in word:
        return []                      # «~usuario»: lo resuelve Tab
    if directory or word.startswith("/"):
        base = os.path.expanduser(directory or "/")
        if not os.path.isabs(base):
            base = os.path.join(cwd or "/", base)
    else:
        base = cwd
    if not base or not os.path.isdir(base):
        return []
    show_hidden = prefix.startswith(".")
    found = []
    try:
        with os.scandir(base) as it:
            for count, entry in enumerate(it):
                if count >= MAX_DIR_ENTRIES:
                    break
                name = entry.name
                if not name.startswith(prefix) or name == prefix and not _is_dir(entry):
                    continue
                if name.startswith(".") and not show_hidden:
                    continue
                found.append((not _is_dir(entry), name, _is_dir(entry)))
    except OSError:
        return []
    found.sort()
    result = []
    for _order, name, is_dir in found[:limit]:
        rest = shell_escape(name[len(prefix):]) + ("/" if is_dir else " ")
        display = name + ("/" if is_dir else "")
        result.append(Candidate(display, rest, "dir" if is_dir else "file"))
    return result


def _is_dir(entry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False

