# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Integración con Bash: canal privado de avisos del shell a NexoTerminal.

Solo para las sesiones de NexoTerminal y solo si el shell del usuario es Bash:
se inicia ``bash --rcfile assets/shell/nexoterminal.bash -i``. Ese archivo lee
el ``~/.bashrc`` del usuario (sin modificarlo) y después avisa, a través de
una FIFO privada, de:

- ``P``: se va a mostrar el prompt (con el texto visible de su última línea);
- ``C``: empieza a ejecutarse una orden;
- ``H``: última entrada del historial de Bash (lo que Bash decide guardar);
- ``A`` / ``F``: nombres de alias y de funciones (para el autocompletado);
- ``R``: una vez por sesión, ``1`` si Bash pudo crear los enlaces de readline
  que redibujan el prompt al instante (ver ``REFRESH_KEY``), ``0`` si no.

La FIFO se crea en ``$XDG_RUNTIME_DIR/nexoterminal`` (0700) y se lee con un
vigilante de E/S de GLib: sin hilos, sin sondeo. Cada registro termina en
0x1E y sus campos se separan con 0x1F.

En sentido contrario, una segunda FIFO privada de la misma sesión lleva el
prompt elegido en Preferencias (0.3.0-beta.5): Bash la lee, sin bloquear y
solo con órdenes internas, justo antes de mostrar cada prompt. Así un cambio
de prompt llega también a las pestañas ya abiertas, en su siguiente prompt,
sin enviar teclas ni interrumpir nada. Mensajes, uno por línea:
``S<PS1>`` (asignar ese PS1) y ``O`` (volver al prompt original del usuario).

Los datos recibidos se tratan siempre como texto: nunca se ejecutan.
"""

import os
import re
import secrets
import stat
from pathlib import Path

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib, GObject  # noqa: E402

from . import paths  # noqa: E402

RCFILE = paths.ASSETS_DIR / "shell" / "nexoterminal.bash"
RECORD_END = "\x1e"
FIELD_SEP = "\x1f"
MAX_BUFFER = 256 * 1024          # un registro anómalo no puede crecer sin límite
MAX_NAMES = 2000
# Secuencia privada enlazada en nexoterminal.bash a la macro que redibuja el
# prompt (guarda la línea, acepta una línea vacía, la restaura). Solo se envía
# con Bash en su prompt principal y si Bash confirmó los enlaces (aviso R1).
REFRESH_KEY = b"\x1b[99000~"

# Secuencias que readline usa para marcar zonas invisibles del prompt (\[ \])
# y secuencias de escape ANSI (colores, título de la ventana…).
_INVISIBLE = re.compile(r"\x01[^\x02]*\x02")
_ESCAPES = re.compile(r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])")
_HISTORY_ENTRY = re.compile(r"^\s*(\d+)[* ] (.*)$", re.S)


def is_bash(shell: str) -> bool:
    return os.path.basename(shell or "") == "bash"


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if not base or not os.path.isabs(base) or not os.path.isdir(base):
        base = os.path.join("/tmp", f"nexoterminal-{os.getuid()}")
    return Path(base) / "nexoterminal"


def _private_dir(folder: Path, create: bool) -> None:
    """Exige un directorio propio, real (no enlace) y sin acceso de otros.

    Protege el respaldo en /tmp (sin $XDG_RUNTIME_DIR) frente a un
    directorio creado de antemano por otro usuario. Si no se cumple, se
    lanza OSError y la pestaña se abre sin integración. (Auditoría Etapa 3.)
    """
    if create:
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise PermissionError(f"{folder}: not a private directory")   # interno (no se muestra)
    if create and info.st_mode & 0o077:
        os.chmod(folder, 0o700)


def visible_prompt(text: str) -> str:
    """Texto que el usuario ve de la última línea del prompt."""
    text = _INVISIBLE.sub("", text)
    text = _ESCAPES.sub("", text)
    text = text.split("\n")[-1].split("\r")[-1]
    return "".join(ch for ch in text if ch >= " " and ch != "\x7f")


def parse_history_entry(text: str):
    """«  123  orden» → (123, "orden"). None si no tiene ese formato."""
    match = _HISTORY_ENTRY.match(text.rstrip("\n"))
    if not match:
        return None
    return int(match.group(1)), match.group(2)


class ShellChannel(GObject.Object):
    """FIFO de una sesión. Emite señales con los avisos ya interpretados."""

    __gsignals__ = {
        "prompt": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "command-started": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "history-entry": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "names": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__()
        self.path = None
        self.prompt_path = None
        self._prompt_fd = -1
        self._fd = -1
        self._watch = 0
        self._buffer = b""
        self._last_history = None
        self._history_baseline = False   # la primera entrada es anterior a la sesión
        self._keepalive = -1
        self._raw_names = {}
        self.aliases = []
        self.functions = []
        self.refresh_supported = False

    # -- ciclo de vida -------------------------------------------------------
    def open(self) -> str:
        """Crea la FIFO y abre el extremo de lectura (no bloqueante)."""
        folder = runtime_dir()
        _private_dir(folder.parent, create=folder.parent.name.startswith("nexoterminal-"))
        _private_dir(folder, create=True)
        path = folder / f"sesion-{os.getpid()}-{secrets.token_hex(8)}"
        os.mkfifo(path, 0o600)
        self.path = str(path)
        self._fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        # Un segundo descriptor de escritura propio evita que, entre una
        # escritura del shell y la siguiente, la FIFO quede «sin escritores»
        # (el vigilante recibiría HUP continuamente).
        self._keepalive = os.open(self.path, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self._watch = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self._fd,
                                            GLib.IOCondition.IN | GLib.IOCondition.HUP,
                                            self._on_readable)
        # FIFO del prompt (NexoTerminal → Bash). Se abre en lectura y escritura:
        # escribir nunca bloquea ni falla aunque Bash aún no la haya abierto.
        prompt_path = folder / (path.name + "-prompt")
        os.mkfifo(prompt_path, 0o600)
        self.prompt_path = str(prompt_path)
        self._prompt_fd = os.open(self.prompt_path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        return self.path

    def send_prompt(self, ps1) -> bool:
        """Envía a Bash el prompt que debe usar desde su siguiente prompt.

        ``ps1``: cadena PS1 (ya construida y validada por ``prompt.build_ps1``)
        o None para volver al prompt original del usuario. Devuelve False si
        no se pudo enviar (sin canal, o FIFO llena: no se bloquea nunca)."""
        if self._prompt_fd < 0:
            return False
        if ps1 is None:
            message = "O\n"
        else:
            if "\n" in ps1 or "\r" in ps1:
                return False             # un PS1 es siempre una sola línea
            message = "S" + ps1 + "\n"
        try:
            os.write(self._prompt_fd, message.encode("utf-8"))
        except OSError:
            return False
        return True

    def close(self) -> None:
        if self._watch:
            GLib.source_remove(self._watch)
            self._watch = 0
        for attr in ("path", "prompt_path"):
            target = getattr(self, attr)
            if target:
                try:
                    os.unlink(target)     # primero la ruta: el shell deja de usarla
                except OSError:
                    pass
                setattr(self, attr, None)
        for name in ("_fd", "_keepalive", "_prompt_fd"):
            fd = getattr(self, name, -1)
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
                setattr(self, name, -1)

    # -- lectura -------------------------------------------------------------
    def _on_readable(self, fd, _condition) -> bool:
        while True:
            try:
                chunk = os.read(fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                self._watch = 0
                return GLib.SOURCE_REMOVE
            if not chunk:
                break
            self._buffer += chunk
            if len(self._buffer) > MAX_BUFFER:
                self._buffer = self._buffer[-MAX_BUFFER:]
        *records, self._buffer = self._buffer.split(RECORD_END.encode())
        for raw in records:
            self.feed_record(raw.decode("utf-8", "replace"))
        return GLib.SOURCE_CONTINUE

    def feed_record(self, record: str) -> None:
        """Interpreta un registro (público para las pruebas)."""
        kind, _, data = record.partition(FIELD_SEP)
        if kind == "P":
            self.emit("prompt", visible_prompt(data))
        elif kind == "C":
            self.emit("command-started")
        elif kind == "H":
            entry = parse_history_entry(data)
            if not self._history_baseline:
                self._history_baseline = True
                self._last_history = entry
            elif entry and entry != self._last_history:
                self._last_history = entry
                self.emit("history-entry", entry[1])
        elif kind == "R":
            self.refresh_supported = data == "1"
        elif kind in ("A", "F"):
            if self._raw_names.get(kind) == data:
                return                       # sin cambios desde el prompt anterior
            self._raw_names[kind] = data
            names = [n for n in data.split("\n") if n and n.isprintable()][:MAX_NAMES]
            if kind == "A":
                self.aliases = names
            else:
                self.functions = names
            self.emit("names")


def spawn_argv(shell: str) -> list:
    """Orden de arranque del shell para una sesión con integración."""
    return [shell, "--rcfile", str(RCFILE), "-i"]


def cleanup_stale() -> None:
    """Elimina FIFOs de procesos de NexoTerminal que ya no existen."""
    folder = runtime_dir()
    if not folder.is_dir():
        return
    for entry in folder.iterdir():
        match = re.match(r"sesion-(\d+)-", entry.name)
        if match and not os.path.exists(f"/proc/{match.group(1)}"):
            try:
                entry.unlink()
            except OSError:
                pass

