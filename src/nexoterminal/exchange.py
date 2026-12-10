# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Exportación e importación de preferencias, accesos rápidos y favoritos.

Importar **nunca ejecuta nada**: los datos se validan con las mismas reglas
que al cargar la configuración, y los accesos que ejecutan comandos quedan
con confirmación previa obligatoria hasta que el usuario la quite.
"""

import datetime
import json
from dataclasses import dataclass, field

from . import VERSION, launchers as launchers_mod, storage  # noqa: F401
from .preferences import SCHEMA_VERSION, upgrade, validate_tree
from .i18n import _  # noqa: E402

FORMAT = "nexoterminal-export"
EXPORT_VERSION = 1


@dataclass
class ImportBundle:
    preferences: dict = None          # claves planas ya validadas (None: no incluidas)
    launchers: list = None            # [Launcher] (None: no incluidos)
    favorites: dict = None            # {"directories": [...], "commands": [...]}
    rejected: int = 0                 # elementos descartados por no ser válidos
    forced_confirmation: int = 0      # accesos a los que se impuso confirmación
    notes: list = field(default_factory=list)


def build_export(prefs, launcher_store, favorites_store) -> dict:
    return {
        "format": FORMAT,
        "version": EXPORT_VERSION,
        "application_version": VERSION,
        "exported": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "preferences": {"version": SCHEMA_VERSION, "preferences": prefs.to_tree()},
        "launchers": [item.to_dict() for item in launcher_store.items()],
        "favorites": favorites_store.to_dict(),
    }


def export_to_file(path, prefs, launcher_store, favorites_store) -> None:
    storage.write_json_atomic(path, build_export(prefs, launcher_store, favorites_store))


def parse(data) -> ImportBundle:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(_("The file is not a NexoTerminal export."))
    version = data.get("version")
    if not isinstance(version, int) or version < 1:
        raise ValueError(_("Invalid export version."))
    if version > EXPORT_VERSION:
        raise ValueError(_("The file comes from a newer version of NexoTerminal."))
    bundle = ImportBundle()
    raw_prefs = data.get("preferences")
    if isinstance(raw_prefs, dict):
        tree, version_prefs, _favs = upgrade(raw_prefs)
        valid, rejected = validate_tree(tree)
        if version_prefs < 5:
            # Exportación anterior a la elección de idioma (la migración supone
            # español): importarla no cambia el idioma actual.
            valid.pop("interface.language", None)
        bundle.preferences = valid
        bundle.rejected += len(rejected)
    raw_launchers = data.get("launchers")
    if isinstance(raw_launchers, list):
        bundle.launchers = []
        for entry in raw_launchers[:500]:
            try:
                item = launchers_mod.validate(entry)
            except ValueError:
                bundle.rejected += 1
                continue
            if item.executes and not item.confirm:
                item.confirm = True
                bundle.forced_confirmation += 1
            bundle.launchers.append(item)
    raw_favs = data.get("favorites")
    if isinstance(raw_favs, dict):
        bundle.favorites = raw_favs
    if bundle.preferences is None and bundle.launchers is None and bundle.favorites is None:
        raise ValueError(_("The file contains nothing to import."))
    return bundle


def read_file(path) -> ImportBundle:
    with open(path, "rb") as fh:
        raw = fh.read(storage.MAX_FILE_BYTES + 1)
    if len(raw) > storage.MAX_FILE_BYTES:
        raise ValueError(_("The file is too large."))
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(_("The file is not valid JSON: {error}").format(error=exc)) from None
    return parse(data)


def apply(bundle: ImportBundle, prefs, launcher_store, favorites_store,
          include_prefs=True, include_launchers=True, include_favorites=True,
          merge_launchers=False) -> None:
    """Aplica una importación ya validada. No ejecuta ningún comando."""
    if include_prefs and bundle.preferences is not None:
        values = dict(bundle.preferences)
        # Sin idioma en el archivo se conserva el actual.
        values.setdefault("interface.language", prefs.get("interface.language"))
        prefs.replace_overrides(values)
    if include_launchers and bundle.launchers is not None:
        if merge_launchers:
            existing = launcher_store.items()
            known = {(i.name, i.command, i.mode) for i in existing}
            extra = [i for i in bundle.launchers if (i.name, i.command, i.mode) not in known]
            ids = {i.id for i in existing}
            for item in extra:
                if item.id in ids:
                    item.id = ""
            launcher_store.replace_all(existing + extra)
        else:
            launcher_store.replace_all(bundle.launchers)
    if include_favorites and bundle.favorites is not None:
        favorites_store.replace_all(bundle.favorites)
