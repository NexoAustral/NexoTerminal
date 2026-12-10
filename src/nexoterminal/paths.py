# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Rutas del proyecto y rutas XDG.

Desde la Etapa 2 la configuración se guarda en ``$XDG_CONFIG_HOME/nexoterminal``
(preferencias, accesos rápidos y favoritos) y el estado de la ventana en
``$XDG_STATE_HOME/nexoterminal``. Los directorios se crean solo al escribir.
"""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent.parent
ASSETS_DIR = PROJECT_DIR / "assets"
ICONS_DIR = ASSETS_DIR / "icons"
DEFAULT_CONFIG_FILE = PROJECT_DIR / "config" / "defaults.json"

_APP_DIR_NAME = "nexoterminal"


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and os.path.isabs(value) else Path.home() / fallback
    return base / _APP_DIR_NAME


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state")


def expand_user_path(path: str) -> str:
    """Expande ``~`` y variables; devuelve una ruta absoluta normalizada."""
    return os.path.abspath(os.path.expandvars(os.path.expanduser(path)))


def display_path(path: str) -> str:
    """Abrevia la carpeta personal como ``~`` para mostrarla en la interfaz."""
    home = str(Path.home())
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path
