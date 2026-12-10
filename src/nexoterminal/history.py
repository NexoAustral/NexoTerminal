# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Historial de comandos del shell (solo lectura).

- Se lee el archivo de historial que el propio shell mantiene (``$HISTFILE``
  o ``~/.bash_history``; ``~/.zsh_history`` para zsh). Nunca se escribe,
  trunca ni copia: NexoTerminal no guarda su propio historial de comandos.
- No se capturan pulsaciones: solo existe lo que el shell decidió guardar
  (``HISTCONTROL``, ``HISTIGNORE`` y la orden ``history -d`` se respetan).
- Por defecto se ocultan las líneas que parecen contener secretos
  (contraseñas, tokens, cabeceras de autorización…).
- Se lee únicamente al abrir la ventana del historial (sin sondeo) y solo
  el final del archivo (``MAX_BYTES``).

Limitación (documentada): Bash escribe el historial al **salir** del shell,
salvo que el usuario configure ``PROMPT_COMMAND='history -a'``. Los comandos
de sesiones abiertas (de NexoTerminal u otras terminales) aparecen cuando
esas sesiones terminan.
"""

import os
import re
from pathlib import Path

from .i18n import _

MAX_BYTES = 4 * 1024 * 1024
MAX_ENTRIES = 5000

_TIMESTAMP = re.compile(r"^#\d{9,11}$")
_ZSH_EXTENDED = re.compile(r"^: \d+:\d+;")
SENSITIVE = re.compile(
    r"(?ix)"
    r"(pass(word|wd)?|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
    r"client[_-]?secret|auth)\w*\s*[=:]\s*\S"           # CLAVE=valor
    r"|authorization:\s*\S"                              # cabecera HTTP
    r"|bearer\s+[A-Za-z0-9._~+/=-]{8,}"
    r"|://[^/\s:@]+:[^/\s@]+@"                           # usuario:clave@ en URL
    r"|\b(mysql|mariadb|mysqldump)\b.*\s(-p\S|--password=\S)"     # clave en la orden
    r"|\bsshpass\b.*\s-p\s*\S"
    r"|\b(gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-\S{10,})"
)


def history_file(shell: str = None, environ=None) -> Path:
    """Archivo de historial del shell del usuario, o None si está desactivado."""
    environ = os.environ if environ is None else environ
    shell = os.path.basename(shell or environ.get("SHELL", "bash"))
    if "HISTFILE" in environ:
        value = environ["HISTFILE"]
        if not value or value == "/dev/null":
            return None                     # el usuario desactivó el historial
        return Path(os.path.expanduser(value))
    home = Path.home()
    if shell == "zsh":
        return home / ".zsh_history"
    return home / ".bash_history"


def parse_bash(text: str) -> list:
    return [line for line in text.splitlines()
            if line.strip() and not _TIMESTAMP.match(line)]


def parse_zsh(text: str) -> list:
    entries, pending = [], ""
    for line in text.splitlines():
        if not pending:
            line = _ZSH_EXTENDED.sub("", line, count=1)
        if line.endswith("\\"):
            pending += line[:-1] + "\n"
            continue
        entries.append(pending + line)
        pending = ""
    return [e for e in entries if e.strip()]


def read_tail(path: Path, max_bytes: int = MAX_BYTES) -> str:
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        start = max(0, size - max_bytes)
        fh.seek(start)
        data = fh.read()
    if start:                              # se descarta la primera línea, incompleta
        data = data.split(b"\n", 1)[1] if b"\n" in data else b""
    return data.decode("utf-8", "replace")


def unique_newest_first(entries: list, limit: int = MAX_ENTRIES) -> list:
    seen, result = set(), []
    for entry in reversed(entries):
        if entry not in seen:
            seen.add(entry)
            result.append(entry)
            if len(result) >= limit:
                break
    return result


def looks_sensitive(command: str) -> bool:
    return bool(SENSITIVE.search(command))


def load(path: Path = None, shell: str = None, hide_sensitive: bool = True) -> tuple:
    """Devuelve ``(entradas_más_recientes_primero, ruta, ocultas, error)``."""
    path = path if path is not None else history_file(shell)
    if path is None:
        return [], None, 0, _("Shell history is turned off (HISTFILE is empty).")
    try:
        text = read_tail(path)
    except FileNotFoundError:
        return [], path, 0, _("There is no history file yet.")
    except OSError as exc:
        return [], path, 0, _("Could not read the history: {error}").format(error=exc.strerror or exc)
    parse = parse_zsh if path.name.endswith("zsh_history") else parse_bash
    entries = unique_newest_first(parse(text))
    hidden = 0
    if hide_sensitive:
        visible = [e for e in entries if not looks_sensitive(e)]
        hidden = len(entries) - len(visible)
        entries = visible
    return entries, path, hidden, ""


def matches(command: str, query: str) -> bool:
    """Todas las palabras de la búsqueda aparecen (sin distinguir mayúsculas)."""
    text = command.lower()
    return all(word in text for word in query.lower().split())
