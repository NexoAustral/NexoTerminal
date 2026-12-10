# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Tamaño, posición y estado maximizado de la ventana.

Se guarda en ``$XDG_STATE_HOME/nexoterminal/window.json`` (es estado, no
configuración) y **solo al cerrar una ventana**, nunca durante el uso.
"""

from dataclasses import asdict, dataclass

from . import storage

MIN_W, MIN_H = 360, 240
MAX_DIM = 16384


@dataclass
class Geometry:
    width: int = 980
    height: int = 620
    x: int = -1
    y: int = -1
    maximized: bool = False


def _int(value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError
    return value


def load(file) -> Geometry:
    result = storage.read_json(file)
    if result.status != "ok":
        return None
    data = result.data
    try:
        return Geometry(width=_int(data.get("width"), MIN_W, MAX_DIM),
                        height=_int(data.get("height"), MIN_H, MAX_DIM),
                        x=_int(data.get("x", -1), -MAX_DIM, MAX_DIM),
                        y=_int(data.get("y", -1), -MAX_DIM, MAX_DIM),
                        maximized=bool(data.get("maximized", False)))
    except ValueError:
        return None


def save(file, geometry: Geometry) -> None:
    if load(file) == geometry:
        return                         # sin cambios: no se escribe
    storage.write_json_atomic(file, {"version": 1, **asdict(geometry)})
