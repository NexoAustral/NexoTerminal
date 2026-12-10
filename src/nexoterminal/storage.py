# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Persistencia en disco: JSON validado, escritura atómica y recuperación segura.

Reglas:
- Escritura atómica: archivo temporal en el mismo directorio + ``fsync`` +
  ``os.replace``. Un corte de luz deja el archivo anterior o el nuevo, nunca
  uno a medias.
- Permisos: directorio de la aplicación 0700 y archivos 0600 (solo el usuario).
- Un archivo dañado (JSON no válido o estructura inesperada) no se borra: se
  renombra a ``<nombre>.corrupto-AAAAMMDD-HHMMSS`` para que el usuario pueda
  recuperarlo, y la aplicación continúa con los valores predeterminados.
- Solo se escribe cuando el usuario cambia algo (nunca de forma periódica).
"""

import datetime
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from .i18n import _

DIR_MODE = 0o700
FILE_MODE = 0o600
# Límite de seguridad: un archivo de configuración nunca debería ser mayor.
MAX_FILE_BYTES = 4 * 1024 * 1024


@dataclass
class LoadResult:
    data: dict = None          # contenido si status == "ok"
    status: str = "missing"    # missing | ok | corrupt | unreadable
    backup: str = ""           # ruta a la que se movió un archivo dañado
    error: str = ""


def ensure_dir(path: Path) -> None:
    """Crea el directorio (y sus padres) y restringe el propio a 0700."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        if (path.stat().st_mode & 0o777) != DIR_MODE:
            os.chmod(path, DIR_MODE)
    except OSError:
        pass


def write_json_atomic(path: Path, data) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_bytes_atomic(path, payload.encode("utf-8"))


def write_bytes_atomic(path, data: bytes) -> None:
    """Escritura atómica en 0600 (temporal en el mismo directorio + rename).

    No crea ni cambia los permisos del directorio (sirve también para archivos
    que el usuario guarda donde elige)."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    # Persistir también la entrada del directorio (renombrado).
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def quarantine(path: Path) -> str:
    """Aparta un archivo dañado sin borrarlo. Devuelve la nueva ruta."""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.corrupto-{stamp}")
    n = 1
    while target.exists():
        n += 1
        target = path.with_name(f"{path.name}.corrupto-{stamp}-{n}")
    os.replace(path, target)
    return str(target)


def read_json(path: Path) -> LoadResult:
    """Lee un objeto JSON. Nunca lanza excepciones por contenido dañado."""
    path = Path(path)
    if not path.exists():
        return LoadResult(status="missing")
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return _corrupt(path, _("the file is too large"))
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:            # sin permiso, E/S…: no se toca el archivo
        return LoadResult(status="unreadable", error=str(exc))
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return _corrupt(path, str(exc))
    if not isinstance(data, dict):
        return _corrupt(path, _("a JSON object was expected"))
    return LoadResult(data=data, status="ok")


def _corrupt(path: Path, error: str) -> LoadResult:
    try:
        backup = quarantine(path)
    except OSError:
        backup = ""
    return LoadResult(status="corrupt", backup=backup, error=error)
