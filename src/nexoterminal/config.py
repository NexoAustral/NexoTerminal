# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Valores predeterminados de NexoTerminal (``config/defaults.json``, solo lectura).

Las preferencias del usuario (Etapa 2) se gestionan en ``preferences.py`` y
solo guardan lo que difiere de estos valores.
"""

import copy
import json
from dataclasses import dataclass

from . import paths


@dataclass(frozen=True)
class Favorite:
    name: str
    path: str          # ruta ya expandida (absoluta)
    icon: str = "folder"


class Config:
    def __init__(self, data: dict):
        self._data = data

    @classmethod
    def load_defaults(cls, file=None) -> "Config":
        file = file or paths.DEFAULT_CONFIG_FILE
        with open(file, encoding="utf-8") as fh:
            return cls(json.load(fh))

    def tree(self) -> dict:
        """Copia completa de los valores predeterminados."""
        return copy.deepcopy(self._data)

    def get(self, dotted: str, default=None):
        node = self._data
        for key in dotted.split("."):
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return copy.deepcopy(node)

    def favorites(self) -> list:
        result = []
        for item in self.get("favorites", []) or []:
            try:
                result.append(Favorite(
                    name=str(item["name"]),
                    path=paths.expand_user_path(str(item["path"])),
                    icon=str(item.get("icon", "folder")),
                ))
            except (KeyError, TypeError):
                continue  # entrada mal formada: se ignora
        return result
