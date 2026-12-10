# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Directorios favoritos y comandos favoritos del historial.

- Las rutas se guardan **tal como las escribe el usuario** (``/proyectos``,
  ``~/trabajo``…): no se resuelven enlaces simbólicos, de modo que la ruta
  lógica se conserva. Solo se expanden ``~`` y variables al usarlas.
- Nunca se crea un directorio que no exista.
- El estado de una ruta se comprueba solo al mostrar el menú (sin sondeo).
"""

import copy
import os
from dataclasses import asdict, dataclass

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GObject  # noqa: E402

from . import paths, storage  # noqa: E402
from .i18n import N_, _, builtin_text  # noqa: E402

FILE_VERSION = 1
MAX_COMMANDS = 500
REMOVABLE_PREFIXES = ("/media/", "/mnt/", "/run/media/")

STATUS_LABELS = {
    "ok": "",
    "missing": N_("does not exist"),
    "unmounted": N_("drive not mounted"),
    "not-dir": N_("is not a folder"),
    "no-access": N_("no access permission"),
}


# Favoritos predeterminados (config/defaults.json): ruta → nombre original. Mientras
# el usuario no cambie el nombre, se muestra en el idioma de la interfaz.
DEFAULT_NAMES = {"/proyectos": N_("Projects"), "~": N_("Home folder")}


def display_name(fav) -> str:
    original = DEFAULT_NAMES.get(fav.path)
    return builtin_text(fav.name, original) if original else fav.name


@dataclass
class FavoriteDirectory:
    name: str
    path: str               # tal como lo escribió el usuario
    icon: str = "folder"

    @property
    def expanded(self) -> str:
        return paths.expand_user_path(self.path)


def _mount_points() -> set:
    points = set()
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) > 4:
                    points.add(parts[4].replace("\\040", " "))
    except OSError:
        pass
    return points


def path_status(path: str) -> str:
    """ok | missing | unmounted | not-dir | no-access (no modifica nada)."""
    target = paths.expand_user_path(path)
    try:
        if not os.path.isdir(target):
            if os.path.exists(target):
                return "not-dir"
            raise FileNotFoundError(target)
    except FileNotFoundError:
        if target.startswith(REMOVABLE_PREFIXES):
            return "unmounted"
        # ¿Está bajo un punto de montaje de fstab que ahora es un directorio vacío?
        try:
            with open("/etc/fstab", encoding="utf-8", errors="replace") as fh:
                fstab_points = {line.split()[1] for line in fh
                                if line.strip() and not line.lstrip().startswith("#")
                                and len(line.split()) > 1}
        except OSError:
            fstab_points = set()
        mounted = _mount_points()
        for point in fstab_points:
            if point not in ("/", "none") and (target == point or target.startswith(point + "/")) \
                    and point not in mounted:
                return "unmounted"
        return "missing"
    if not os.access(target, os.R_OK | os.X_OK):
        return "no-access"
    return "ok"


def _clean_directory(entry):
    if not isinstance(entry, dict):
        raise ValueError(_("invalid entry"))
    name, path = entry.get("name"), entry.get("path")
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise ValueError(_("invalid name"))
    if not isinstance(path, str) or not path.strip() or "\0" in path or "\n" in path \
            or len(path) > 4096:
        raise ValueError(_("invalid path"))
    icon = entry.get("icon", "folder")
    if icon not in ("folder", "home", "code", "server", "package", "star", "git"):
        icon = "folder"
    path = path.strip()
    if not (path.startswith(("/", "~", "$"))):
        raise ValueError(_("the path must be absolute"))
    return FavoriteDirectory(name=name.strip(), path=path, icon=icon)


def _clean_command(entry):
    if not isinstance(entry, str) or not entry.strip() or len(entry) > 4096 or "\0" in entry:
        raise ValueError(_("invalid command"))
    return entry


class FavoritesStore(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, file, seed=None):
        super().__init__()
        self.file = file
        self._dirs = []
        self._commands = []
        self.load_result = storage.LoadResult()
        self.rejected = 0
        for entry in seed or []:
            try:
                self._dirs.append(_clean_directory(entry))
            except ValueError:
                continue

    def load(self) -> None:
        result = storage.read_json(self.file)
        self.load_result = result
        if result.status != "ok":
            return
        self._dirs, self._commands = self._parse(result.data)

    def _parse(self, data: dict):
        dirs, commands = [], []
        for entry in data.get("directories", []) if isinstance(data.get("directories"), list) else []:
            try:
                dirs.append(_clean_directory(entry))
            except ValueError:
                self.rejected += 1
        for entry in data.get("commands", []) if isinstance(data.get("commands"), list) else []:
            try:
                command = _clean_command(entry)
            except ValueError:
                self.rejected += 1
                continue
            if command not in commands:
                commands.append(command)
        return dirs, commands[:MAX_COMMANDS]

    def to_dict(self) -> dict:
        return {"version": FILE_VERSION,
                "directories": [asdict(d) for d in self._dirs],
                "commands": list(self._commands)}

    def save(self) -> None:
        if self.load_result.status == "unreadable":
            return
        storage.write_json_atomic(self.file, self.to_dict())

    def _commit(self) -> None:
        self.save()
        self.emit("changed")

    # -- directorios -----------------------------------------------------------
    def directories(self) -> list:
        return [copy.copy(d) for d in self._dirs]

    def add_directory(self, path: str, name: str = "", icon: str = "folder") -> FavoriteDirectory:
        name = name.strip() or os.path.basename(path.rstrip("/")) or path
        fav = _clean_directory({"name": name, "path": path, "icon": icon})
        self._dirs.append(fav)
        self._commit()
        return copy.copy(fav)

    def update_directory(self, index: int, name: str, path: str, icon: str = None) -> None:
        old = self._dirs[index]
        self._dirs[index] = _clean_directory({"name": name, "path": path,
                                              "icon": icon or old.icon})
        self._commit()

    def remove_directory(self, index: int) -> None:
        if 0 <= index < len(self._dirs):
            del self._dirs[index]
            self._commit()

    def move_directory(self, index: int, delta: int) -> bool:
        j = index + delta
        if not (0 <= index < len(self._dirs) and 0 <= j < len(self._dirs)):
            return False
        self._dirs.insert(j, self._dirs.pop(index))
        self._commit()
        return True

    # -- comandos favoritos ------------------------------------------------------
    def commands(self) -> list:
        return list(self._commands)

    def is_favorite_command(self, command: str) -> bool:
        return command in self._commands

    def toggle_command(self, command: str) -> bool:
        """Marca o desmarca. Devuelve el nuevo estado."""
        if command in self._commands:
            self._commands.remove(command)
            state = False
        else:
            _clean_command(command)
            self._commands.insert(0, command)
            del self._commands[MAX_COMMANDS:]
            state = True
        self._commit()
        return state

    def replace_all(self, data: dict) -> None:
        self._dirs, self._commands = self._parse(data)
        self._commit()

    def reset(self, seed) -> None:
        self._dirs = [_clean_directory(e) for e in seed]
        self._commands = []
        self._commit()
