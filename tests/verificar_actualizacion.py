# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 3.2 — actualización de una versión instalada a la nueva, sin instalar nada.

    python3 tests/verificar_actualizacion.py VIEJO.deb NUEVO.deb

Extrae ambos paquetes en un directorio temporal. Con el código del paquete viejo
y una configuración XDG temporal, crea datos de usuario reales (preferencias
cambiadas, un acceso y un favorito propios); después los carga con el código
del paquete nuevo, como hace la aplicación al iniciar, y comprueba que todo se
conserva y que la interfaz sigue en español. Casos:

- ``prefs``: el usuario cambió preferencias (hay preferences.json);
- ``solo-accesos``: solo creó un acceso (no hay preferences.json);
- ``nueva``: instalación nueva (sin datos) → inglés sin escribir nada.

No usa la configuración real del usuario ni importa ``nexoterminal.__main__``.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

OLD_SIDE = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
case = sys.argv[2]
from nexoterminal import paths, VERSION
from nexoterminal.config import Config
from nexoterminal.preferences import Preferences, SCHEMA, SCHEMA_VERSION
from nexoterminal.launchers import LauncherStore, Launcher
from nexoterminal.favorites import FavoritesStore
cfg = paths.config_dir()
config = Config.load_defaults()
changed = {}
if case == "prefs":
    prefs = Preferences(config.tree(), cfg / "preferences.json")
    prefs.load()
    for key in sorted(SCHEMA):
        default = prefs.get(key)
        if isinstance(default, bool) and len(changed) < 4:
            if prefs.set(key, not default):
                changed[key] = not default
    for key, value in (("terminal.scrollback_lines", 4321), ("interface.notice_seconds", 5),
                       ("appearance.font_size", 13.0)):
        if key in SCHEMA and prefs.set(key, value):
            changed[key] = value
    prefs.flush()
store = LauncherStore(cfg / "launchers.json")
store.load()
store.add(Launcher(name="Mi acceso propio", command="echo hola", id="propio"))
store.save()
favs = FavoritesStore(cfg / "favorites.json", config.get("favorites", []))
favs.load()
if case == "prefs":
    favs.add_directory("/tmp", name="Mi carpeta temporal")
    favs.save()
language = None
if "interface.language" in SCHEMA and case == "prefs":
    language = prefs.get("interface.language")
print(json.dumps({"version": VERSION, "schema": SCHEMA_VERSION, "changed": changed,
                  "language": language,
                  "files": sorted(p.name for p in cfg.iterdir())}))
'''

NEW_SIDE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from nexoterminal import paths, VERSION, i18n
from nexoterminal.config import Config
from nexoterminal.preferences import SCHEMA, Preferences, is_previous_install
from nexoterminal.launchers import LauncherStore, display_name
from nexoterminal.favorites import FavoritesStore, display_name as fav_name
cfg = paths.config_dir()
config = Config.load_defaults()
before = sorted(p.name for p in cfg.iterdir()) if cfg.exists() else []
prefs = Preferences(config.tree(), cfg / "preferences.json")
prefs.load()
if is_previous_install(cfg, paths.state_dir()):
    prefs.adopt_previous_language()
language = i18n.setup(prefs.get("interface.language"), set_env=False)
store = LauncherStore(cfg / "launchers.json"); store.load()
favs = FavoritesStore(cfg / "favorites.json", config.get("favorites", [])); favs.load()
# Claves que ya no existen (p. ej. los colores sueltos de la beta.4, que la
# migración 3 → 4 de la beta.5 convierte en un esquema de colores).
asked = json.loads(sys.argv[2])
values = {key: prefs.get(key) for key in asked if key in SCHEMA}
values["(sustituidas)"] = sorted(key for key in asked if key not in SCHEMA)
values["(esquema de colores)"] = prefs.get("appearance.color_scheme")
print(json.dumps({"version": VERSION, "language": language,
                  "pref_language": prefs.get("interface.language"), "values": values,
                  "launchers": [display_name(x) for x in store.items()],
                  "favorites": [fav_name(x) for x in favs.directories()],
                  "status": prefs.load_result.status, "files_before": before,
                  "files": sorted(p.name for p in cfg.iterdir()) if cfg.exists() else []},
                 ensure_ascii=False))
'''


def run(code, src, xdg, *args):
    env = {k: v for k, v in os.environ.items()
           if k not in ("NEXOTERMINAL_LANGUAGE", "PYTHONPATH")}
    for name in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
        env[name] = str(xdg / name.lower())
        Path(env[name]).mkdir(mode=0o700, parents=True, exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", code, str(src), *args], cwd="/", env=env,
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        sys.exit(proc.stderr)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def main(old_deb, new_deb):
    failures = 0
    with tempfile.TemporaryDirectory(prefix="nexoterminal-upgrade-") as tmp:
        tmp = Path(tmp)
        roots = {}
        for label, deb in (("old", old_deb), ("new", new_deb)):
            roots[label] = tmp / label
            subprocess.run(["dpkg-deb", "-x", deb, str(roots[label])], check=True)
        old_src = roots["old"] / "usr/share/nexoterminal/src"
        new_src = roots["new"] / "usr/share/nexoterminal/src"
        for case in ("prefs", "solo-accesos", "nueva"):
            xdg = tmp / f"xdg-{case}"
            created = {"changed": {}, "files": []}
            if case != "nueva":
                created = run(OLD_SIDE, old_src, xdg, case)
            loaded = run(NEW_SIDE, new_src, xdg, json.dumps(sorted(created["changed"])))
            checks = []
            notes = []
            # Origen con idioma propio (formato ≥ 5, beta.6 o posterior): se conserva el
            # suyo; antes de la Etapa 3.2 la interfaz solo existía en español.
            modern = created.get("schema", 0) >= 5
            expected = (created.get("language") or "en") if modern else "es"
            if case == "nueva":
                checks += [("idioma inglés", loaded["language"] == "en"),
                           ("no escribe nada", loaded["files"] == [])]
            else:
                if modern and case == "solo-accesos":
                    # La beta.6 no dejaba constancia del idioma junto a estos archivos: sin
                    # preferences.json, sus datos no se distinguen de los de la beta.5.
                    notes.append(f"limitación conocida de la beta.6: idioma={loaded['language']}"
                                 " (sin preferences.json no se distingue de una versión"
                                 " anterior; se corrige en la beta.7 al escribir datos)")
                else:
                    checks.append((f"idioma conservado ({expected})",
                                   loaded["language"] == expected))
                checks += [
                    ("preferencias conservadas",
                     {k: v for k, v in loaded["values"].items() if not k.startswith("(")}
                     == {k: v for k, v in created["changed"].items()
                         if k not in loaded["values"]["(sustituidas)"]}),
                    ("acceso propio intacto", "Mi acceso propio" in loaded["launchers"]),
                    ("ejemplos en el idioma de la interfaz",
                     ("Limpiar pantalla" if loaded["language"] == "es" else "Clear screen")
                     in loaded["launchers"]),
                ]
                if case == "prefs":
                    migrated = [f for f in loaded["files"] if f.startswith("preferences.json.v")]
                    checks += [("favorito propio intacto",
                                "Mi carpeta temporal" in loaded["favorites"]),
                               (f"preferencia de idioma = {expected}",
                                loaded["pref_language"] == expected)]
                    if not modern:
                        checks.append(("copia de la versión anterior", bool(migrated)))
                else:
                    checks += [("sin preferences.json escrito",
                                "preferences.json" not in loaded["files"])]
            print(f"\n[{Path(old_deb).name} → {Path(new_deb).name}] caso «{case}»")
            if case != "nueva":
                print(f"  creado con {created['version']} (preferencias formato "
                      f"{created['schema']}): {created['files']}")
                print(f"  preferencias cambiadas: {created['changed']}")
            print(f"  cargado con {loaded['version']}: idioma={loaded['language']} "
                  f"estado={loaded['status']} archivos={loaded['files']}")
            if loaded["values"].get("(sustituidas)"):
                print(f"  claves sustituidas por la migración de formato: "
                      f"{loaded['values']['(sustituidas)']} → esquema "
                      f"«{loaded['values']['(esquema de colores)']}»")
            print(f"  accesos: {loaded['launchers']}")
            print(f"  favoritos: {loaded['favorites']}")
            for note in notes:
                print(f"  AVISO {note}")
            for name, ok in checks:
                print(f"  {'OK   ' if ok else 'FALLO'} {name}")
                failures += not ok
    print(f"\nResultado: {'OK' if not failures else f'{failures} FALLOS'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
