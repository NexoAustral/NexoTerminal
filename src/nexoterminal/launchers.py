# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Accesos rápidos (comandos personalizados): modelo, validación y almacén.

Seguridad:
- El modo predeterminado es ``insert``: el comando se escribe en la línea de
  órdenes **sin pulsar Intro**.
- Nada se ejecuta al iniciar NexoTerminal ni al importar accesos.
- Los accesos importados que ejecutan algo quedan con confirmación previa.
- El texto del comando se guarda tal cual (espacios, comillas, ``$``…); solo
  se rechazan caracteres de control que podrían actuar como teclas
  (Escape, Ctrl+C, retorno de carro…).
"""

import copy
import shlex
import uuid
from dataclasses import asdict, dataclass, fields

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GObject  # noqa: E402

from . import paths, storage  # noqa: E402
from .i18n import N_, _, builtin_text  # noqa: E402

FILE_VERSION = 1
MAX_COMMAND = 4096
MAX_NAME = 60
MAX_DESCRIPTION = 200

MODES = ("insert", "run", "new-tab-run", "new-tab-dir")
MODE_LABELS = {
    "insert": N_("Insert without running"),
    "run": N_("Run in the current terminal"),
    "new-tab-run": N_("Open a new tab and run"),
    "new-tab-dir": N_("Open a new tab in the folder"),
}
MODE_HELP = {
    "insert": N_("Types the command on the command line. You decide whether to press Enter."),
    "run": N_("Only if the shell is waiting for a command with an empty line; "
              "otherwise nothing is sent."),
    "new-tab-run": N_("Opens a tab and runs the command when the shell is ready."),
    "new-tab-dir": N_("Opens a tab in the given folder. If there is a command, "
                      "it is inserted without running it."),
}
# Iconos disponibles para los accesos (assets/icons/nexo-<nombre>.svg)
ICONS = ("terminal", "folder", "home", "git", "sparkle", "code", "eraser", "refresh",
         "activity", "package", "server", "play", "bolt", "star", "search", "history",
         "settings")


@dataclass
class Launcher:
    name: str
    command: str = ""
    description: str = ""
    icon: str = "terminal"
    directory: str = ""
    mode: str = "insert"
    confirm: bool = False
    pinned: bool = False
    id: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:12]

    @property
    def executes(self) -> bool:
        return self.mode in ("run", "new-tab-run")

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------- validación
def check_command(command: str, mode: str) -> str:
    """'' si el comando es aceptable para el modo, o el motivo del rechazo."""
    if not isinstance(command, str):
        return _("The command is not text.")
    if len(command) > MAX_COMMAND:
        return _("The command is longer than {limit} characters.").format(limit=MAX_COMMAND)
    if not command.strip():
        return "" if mode == "new-tab-dir" else _("Enter a command.")
    for ch in command:
        code = ord(ch)
        if ch in "\n\t":
            continue
        if code < 0x20 or code == 0x7f or 0x80 <= code < 0xa0:
            return _("The command contains control characters (such as Escape or Ctrl+C) "
                     "that would act as keys.")
    if "\n" in command.strip("\n") and mode in ("insert", "new-tab-dir"):
        return _("In “insert” mode the command must fit on a single line "
                 "(use “;” or “&&” to chain commands).")
    return ""


def validate(data) -> Launcher:
    """Convierte un diccionario en ``Launcher`` o lanza ValueError (mensaje en español)."""
    if not isinstance(data, dict):
        raise ValueError(_("Invalid entry."))
    known = {f.name for f in fields(Launcher)}
    values = {k: v for k, v in data.items() if k in known}
    name = values.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(_("The name is missing."))
    if len(name.strip()) > MAX_NAME:
        raise ValueError(_("The name is longer than {limit} characters.").format(limit=MAX_NAME))
    mode = values.get("mode", "insert")
    if mode not in MODES:
        raise ValueError(_("Unknown mode: {mode!r}.").format(mode=mode))
    command = values.get("command", "")
    if not isinstance(command, str):
        raise ValueError(_("The command is not text."))
    command = command.strip("\n")
    error = check_command(command, mode)
    if error:
        raise ValueError(error)
    description = values.get("description", "") or ""
    directory = values.get("directory", "") or ""
    if not isinstance(description, str) or len(description) > MAX_DESCRIPTION:
        raise ValueError(_("Invalid description."))
    if not isinstance(directory, str) or len(directory) > 4096 or "\0" in directory \
            or "\n" in directory:
        raise ValueError(_("Invalid folder."))
    if mode == "new-tab-dir" and not directory.strip():
        raise ValueError(_("Enter the folder for the new tab."))
    icon = values.get("icon", "terminal")
    if icon not in ICONS:
        icon = "terminal"
    ident = values.get("id", "")
    if not isinstance(ident, str) or not ident.isalnum() or len(ident) > 32:
        ident = ""
    return Launcher(name=name.strip(), command=command, description=description.strip(),
                    icon=icon, directory=directory.strip(), mode=mode,
                    confirm=bool(values.get("confirm", False)),
                    pinned=bool(values.get("pinned", False)), id=ident)


def compose(launcher: Launcher) -> str:
    """Texto que se envía al shell para los modos de la pestaña actual."""
    command = launcher.command
    if launcher.directory and launcher.mode in ("insert", "run"):
        target = shlex.quote(paths.expand_user_path(launcher.directory))
        return f"cd -- {target} && {command}" if command else f"cd -- {target}"
    return command


def default_launchers() -> list:
    """Ejemplos iniciales (editables y eliminables). Todos se insertan sin ejecutar."""
    examples = [
        (N_("Projects"), "cd -- /proyectos", N_("Go to the projects folder"), "folder"),
        (N_("Home folder"), "cd ~", N_("Go to the home folder"), "home"),
        ("Claude Code", "claude", N_("Start Claude Code"), "sparkle"),
        ("Git Status", "git status", N_("Status of the current repository"), "git"),
        (N_("Clear screen"), "clear", N_("Clear the terminal screen"), "eraser"),
        (N_("Update package lists"), "sudo apt update",
         N_("Updates the package list (asks for your password)"), "refresh"),
        (N_("System status"), "free -h", N_("Memory used and available"), "activity"),
    ]
    return [Launcher(name=_(n), command=c, description=_(d), icon=i, id=f"ejemplo{k}")
            for k, (n, c, d, i) in enumerate(examples, 1)]


# Textos originales de los ejemplos (id → nombre, descripción): mientras el
# usuario no los cambie, se muestran en el idioma de la interfaz.
EXAMPLE_TEXTS = {
    "ejemplo1": (N_("Projects"), N_("Go to the projects folder")),
    "ejemplo2": (N_("Home folder"), N_("Go to the home folder")),
    "ejemplo3": ("Claude Code", N_("Start Claude Code")),
    "ejemplo4": ("Git Status", N_("Status of the current repository")),
    "ejemplo5": (N_("Clear screen"), N_("Clear the terminal screen")),
    "ejemplo6": (N_("Update package lists"),
                 N_("Updates the package list (asks for your password)")),
    "ejemplo7": (N_("System status"), N_("Memory used and available")),
}


def display_name(launcher: Launcher) -> str:
    """Nombre para mostrar: el de un ejemplo sin cambios, en el idioma actual."""
    original = EXAMPLE_TEXTS.get(launcher.id)
    return builtin_text(launcher.name, original[0]) if original else launcher.name


def display_description(launcher: Launcher) -> str:
    original = EXAMPLE_TEXTS.get(launcher.id)
    if original and launcher.description:
        return builtin_text(launcher.description, original[1])
    return launcher.description


# --------------------------------------------------------------- almacén
class LauncherStore(GObject.Object):
    """Lista ordenada de accesos con persistencia en ``launchers.json``.

    Si el archivo no existe se muestran los ejemplos, sin escribir nada hasta
    que el usuario haga un cambio.
    """

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, file):
        super().__init__()
        self.file = file
        self._items = default_launchers()
        self.load_result = storage.LoadResult()
        self.rejected = 0

    def load(self) -> None:
        result = storage.read_json(self.file)
        self.load_result = result
        if result.status != "ok":
            return
        raw = result.data.get("launchers")
        if not isinstance(raw, list):
            self.rejected = 1
            return
        items, seen = [], set()
        for entry in raw:
            try:
                item = validate(entry)
            except ValueError:
                self.rejected += 1
                continue
            if item.id in seen:
                item.id = uuid.uuid4().hex[:12]
            seen.add(item.id)
            items.append(item)
        self._items = items

    def save(self) -> None:
        if self.load_result.status == "unreadable":
            return
        storage.write_json_atomic(self.file, {
            "version": FILE_VERSION,
            "launchers": [item.to_dict() for item in self._items],
        })

    def _commit(self) -> None:
        self.save()
        self.emit("changed")

    # -- consulta --------------------------------------------------------------
    def items(self) -> list:
        return [copy.copy(item) for item in self._items]

    def get(self, ident: str):
        for item in self._items:
            if item.id == ident:
                return copy.copy(item)
        return None

    def index(self, ident: str) -> int:
        for i, item in enumerate(self._items):
            if item.id == ident:
                return i
        return -1

    # -- cambios ---------------------------------------------------------------
    def add(self, launcher: Launcher, position: int = -1) -> Launcher:
        launcher = validate(launcher.to_dict())
        if self.index(launcher.id) >= 0:
            launcher.id = uuid.uuid4().hex[:12]
        if position < 0:
            self._items.append(launcher)
        else:
            self._items.insert(position, launcher)
        self._commit()
        return copy.copy(launcher)

    def update(self, launcher: Launcher) -> None:
        i = self.index(launcher.id)
        if i < 0:
            raise KeyError(launcher.id)
        self._items[i] = validate(launcher.to_dict())
        self._commit()

    def remove(self, ident: str) -> None:
        i = self.index(ident)
        if i >= 0:
            del self._items[i]
            self._commit()

    def duplicate(self, ident: str) -> Launcher:
        original = self.get(ident)
        if original is None:
            raise KeyError(ident)
        copy_ = Launcher(**{**original.to_dict(), "id": "",
                            "name": _("{name} (copy)").format(
                                name=display_name(original))[:MAX_NAME]})
        return self.add(copy_, self.index(ident) + 1)

    def move(self, ident: str, delta: int) -> bool:
        i = self.index(ident)
        j = i + delta
        if i < 0 or not 0 <= j < len(self._items):
            return False
        self._items.insert(j, self._items.pop(i))
        self._commit()
        return True

    def replace_all(self, launchers: list) -> None:
        self._items = [validate(item.to_dict()) for item in launchers]
        self._commit()

    def restore_examples(self) -> None:
        self._items = default_launchers()
        self._commit()
