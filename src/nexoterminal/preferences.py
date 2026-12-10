# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Preferencias del usuario: esquema, validación, migración y persistencia.

- Los valores predeterminados viven en ``config/defaults.json`` (solo lectura).
- El archivo del usuario (``~/.config/nexoterminal/preferences.json``) guarda
  **solo lo que difiere** de los predeterminados; así, restaurar es vaciarlo y
  una versión nueva puede mejorar un valor que el usuario nunca tocó.
- Cada clave tiene un validador: un valor no válido se descarta (se usa el
  predeterminado) sin invalidar el resto del archivo.
- Los cambios se emiten con la señal ``changed(clave)`` y se guardan con un
  único temporizador de un disparo (agrupa los cambios de un control
  deslizante en una sola escritura). Nunca hay escrituras periódicas.
"""

import copy
import re

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib, GObject  # noqa: E402

from . import i18n, storage  # noqa: E402
from .i18n import _  # noqa: E402

SCHEMA_VERSION = 5
SAVE_DELAY_MS = 400

# Herramientas de la barra lateral que el usuario puede ordenar u ocultar.
# (Configuración siempre está visible al pie: es la vía para recuperar el resto.)
TOOL_IDS = ("new-tab", "clear", "copy", "paste", "find", "history", "projects", "launchers")

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


# ------------------------------------------------------------- validadores
def _bool(value):
    if isinstance(value, bool):
        return value
    raise ValueError(_("true/false expected"))


def _choice(*options):
    def check(value):
        if value in options:
            return value
        raise ValueError(_("value not allowed: {value!r}").format(value=value))
    return check


def _int_range(lo, hi):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(_("a number was expected"))
        if value != int(value) or not lo <= value <= hi:
            raise ValueError(_("out of range ({low}–{high})").format(low=lo, high=hi))
        return int(value)
    return check


def _color(value):
    if isinstance(value, str) and _HEX_COLOR.match(value):
        return value.lower()
    raise ValueError(_("a #rrggbb color was expected"))


def _optional(check):
    def wrapper(value):
        return None if value is None else check(value)
    return wrapper


def _text(max_len):
    def check(value):
        if not isinstance(value, str) or len(value) > max_len or "\0" in value:
            raise ValueError(_("invalid text"))
        return value
    return check


def _font_size(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 4 <= value <= 72:
        raise ValueError(_("font size out of range (4–72)"))
    return round(float(value) * 2) / 2


def _palette16(value):
    if not isinstance(value, list) or len(value) != 16:
        raise ValueError(_("the palette must have 16 colors"))
    return [_color(c) for c in value]


def _language(value):
    """«en», «system» o un código de idioma (``es``, ``pt_BR``…). Un idioma sin
    catálogo instalado se acepta y se muestra en inglés (respaldo)."""
    if value in (i18n.DEFAULT, i18n.SYSTEM) or i18n.is_language_code(value):
        return value
    raise ValueError(_("a language code was expected"))


def _scheme(value):
    """Esquema personalizado: diccionario con todos los colores del esquema."""
    from . import schemes
    if not isinstance(value, dict):
        raise ValueError(_("a color scheme was expected"))
    for field in schemes.COLOR_FIELDS:
        _color(value.get(field))
    _palette16(value.get("palette"))
    return schemes.complete(value)


def _tools(value):
    if not isinstance(value, list):
        raise ValueError(_("a list of tools was expected"))
    seen, result = set(), []
    for item in value:
        if (isinstance(item, dict) and item.get("id") in TOOL_IDS
                and item["id"] not in seen):
            seen.add(item["id"])
            result.append({"id": item["id"], "visible": bool(item.get("visible", True))})
    for tool in TOOL_IDS:                     # herramientas nuevas o ausentes: al final
        if tool not in seen:
            result.append({"id": tool, "visible": True})
    return result


def _shortcuts(value):
    from .keybindings import ACTION_NAMES
    if not isinstance(value, dict):
        raise ValueError(_("a dictionary of shortcuts was expected"))
    result = {}
    for action, accels in value.items():
        if action not in ACTION_NAMES or not isinstance(accels, list) or len(accels) > 4:
            continue
        clean = [a for a in accels if isinstance(a, str) and 0 < len(a) <= 64]
        if len(clean) == len(accels):
            result[action] = clean
    return result


def _prompt_text(value):
    from .prompt import PromptError, validate_text
    try:
        return validate_text(value)
    except PromptError as exc:
        raise ValueError(str(exc)) from None


def _prompt_symbol(value):
    from .prompt import PromptError, validate_symbol
    try:
        return validate_symbol(value)
    except PromptError as exc:
        raise ValueError(str(exc)) from None


# clave → (valor de reserva, validador)
SCHEMA = {
    # Etapa 3.2 — idioma de la interfaz (se aplica al iniciar NexoTerminal)
    "interface.language": (i18n.DEFAULT, _language),
    "appearance.theme": ("dark", _choice("dark", "light", "system")),
    # Etapa 2.1 — perfil tipográfico: «standard» (fuente elegida o del sistema)
    # o «cmd» (CMD clásico: primera fuente pixelada instalada, ver appearance).
    "appearance.font_profile": ("standard", _choice("standard", "cmd")),
    "appearance.font": (None, _optional(_text(200))),
    "appearance.font_size": (None, _optional(_font_size)),
    # 0.3.0-beta.5: esquema de colores del terminal (sustituye a los colores
    # del tema, la paleta ANSI y el color del cursor; ver migrate_v3).
    "appearance.color_scheme": ("nexo-dark", _choice(
        "nexo-dark", "nexo-light", "dracula", "solarized-dark", "solarized-light", "nord",
        "retro-green", "cmd", "custom")),
    "appearance.custom_scheme": (None, _scheme),   # predeterminado: copia de Nexo Dark
    "appearance.cursor_shape": ("block", _choice("block", "ibeam", "underline")),
    "appearance.cursor_blink": ("system", _choice("system", "on", "off")),
    "appearance.opacity": (100, _int_range(30, 100)),
    "appearance.bold_is_bright": (False, _bool),
    "terminal.scrollback_lines": (10000, _int_range(0, 1_000_000)),
    "terminal.scrollback_unlimited": (False, _bool),
    "terminal.audible_bell": (False, _bool),
    "terminal.confirm_close": (True, _bool),
    "startup.directory_mode": ("launch", _choice("launch", "home", "custom")),
    "startup.directory": ("", _text(4096)),
    "tabs.new_tab_directory": ("current", _choice("current", "initial", "home")),
    "tabs.new_tab_position": ("next", _choice("next", "end")),
    "tabs.always_show": (False, _bool),
    "clipboard.copy_on_select": (False, _bool),
    "clipboard.middle_click_paste": (True, _bool),
    "shortcuts": ({}, _shortcuts),
    "sidebar.visible": (True, _bool),
    "sidebar.position": ("left", _choice("left", "right")),
    "sidebar.icon_size": (20, _choice(16, 20, 24)),
    "sidebar.tools": ([{"id": t, "visible": True} for t in TOOL_IDS], _tools),
    "window.remember_geometry": (True, _bool),
    "history.hide_sensitive": (True, _bool),
    # Etapa 2.1 — autocompletado
    "completion.enabled": (True, _bool),
    "completion.inline": (True, _bool),
    "completion.menu": (True, _bool),
    "completion.history": (True, _bool),
    "completion.commands": (True, _bool),
    "completion.files": (True, _bool),
    "completion.max_items": (8, _int_range(3, 15)),
    # Etapa 2.1 — prompt (solo visual, solo en sesiones de NexoTerminal)
    "prompt.profile": ("original", _choice("original", "linux", "minimal", "nexoaustral",
                                           "custom")),
    "prompt.show_user": (True, _bool),
    "prompt.show_host": (True, _bool),
    "prompt.user_text": ("", _prompt_text),
    "prompt.host_text": ("", _prompt_text),
    "prompt.path_style": ("short", _choice("short", "full", "base")),
    "prompt.symbol": ("$", _prompt_symbol),
    "prompt.two_lines": (False, _bool),
    "prompt.color_user": ("#8fc56a", _color),
    "prompt.color_host": ("#8fc56a", _color),
    "prompt.color_path": ("#6ea6f0", _color),
    "prompt.color_symbol": ("#d7dae0", _color),
    # Etapa 2.1 — barra de estado
    "statusbar.visible": (True, _bool),
    "statusbar.duration": (3, _int_range(1, 15)),
}


# ------------------------------------------------------- utilidades de árbol
def nested_get(tree: dict, dotted: str, default=None):
    node = tree
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def nested_set(tree: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    node = tree
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


_MISSING = object()


def validate_tree(tree: dict) -> tuple:
    """Extrae y valida las claves conocidas de un árbol anidado.

    Devuelve ``(valores_válidos, claves_rechazadas)``.
    """
    valid, rejected = {}, []
    if not isinstance(tree, dict):
        return valid, list(SCHEMA)
    for key, (_fallback, check) in SCHEMA.items():
        value = nested_get(tree, key, _MISSING)
        if value is _MISSING:
            continue
        try:
            valid[key] = check(copy.deepcopy(value))
        except (ValueError, TypeError):
            rejected.append(key)
    return valid, rejected


# ------------------------------------------------------------- migración
def _split_pango_font(spec: str):
    """'DejaVu Sans Mono Bold 12' → ('DejaVu Sans Mono Bold', 12.0)."""
    parts = spec.strip().rsplit(" ", 1)
    if len(parts) == 2:
        try:
            return parts[0], float(parts[1])
        except ValueError:
            pass
    return spec.strip() or None, None


def migrate_v1(data: dict) -> tuple:
    """Formato de la Etapa 1 (claves en la raíz) → formato 2.

    Devuelve ``(preferencias_anidadas, favoritos_o_None)``.
    """
    prefs = {}
    appearance = data.get("appearance") if isinstance(data.get("appearance"), dict) else {}
    if "theme" in appearance:
        nested_set(prefs, "appearance.theme", appearance["theme"])
    font = appearance.get("font")
    if isinstance(font, str) and font.strip():
        family, size = _split_pango_font(font)
        nested_set(prefs, "appearance.font", family)
        if size:
            nested_set(prefs, "appearance.font_size", size)
    if "scrollback_lines" in appearance:
        nested_set(prefs, "terminal.scrollback_lines", appearance["scrollback_lines"])
    if "audible_bell" in appearance:
        nested_set(prefs, "terminal.audible_bell", appearance["audible_bell"])
    sidebar = data.get("sidebar") if isinstance(data.get("sidebar"), dict) else {}
    for key in ("visible", "position"):
        if key in sidebar:
            nested_set(prefs, f"sidebar.{key}", sidebar[key])
    startup = data.get("startup") if isinstance(data.get("startup"), dict) else {}
    workdir = startup.get("working_directory")
    if isinstance(workdir, str) and workdir:
        nested_set(prefs, "startup.directory_mode", "custom")
        nested_set(prefs, "startup.directory", workdir)
    favorites = data.get("favorites") if isinstance(data.get("favorites"), list) else None
    return prefs, favorites


def migrate_v2(prefs: dict) -> dict:
    """Formato 2 → 3 (Etapa 3.1): se retira el prompt «CMD retro».

    Ese perfil mostraba rutas ficticias de Windows («C:\\home\\…»). Quien lo
    usaba vuelve a su prompt original y el estilo de ruta «dos» pasa a la ruta
    abreviada real. El aspecto clásico sigue disponible como tipografía.
    """
    prompt = prefs.get("prompt")
    if isinstance(prompt, dict):
        if prompt.get("profile") == "cmd":
            prompt["profile"] = "original"
        if prompt.get("path_style") == "dos":
            prompt["path_style"] = "short"
    return prefs


def migrate_v3(prefs: dict) -> dict:
    """Formato 3 → 4 (0.3.0-beta.5): colores del terminal → esquema de colores.

    Quien usaba los colores del tema sin cambios pasa a Nexo Dark o Nexo Light
    (según su tema). Quien tenía texto, fondo, paleta ANSI o cursor propios
    pasa a «Personalizado» con exactamente esos colores. Un archivo que ya
    tenga esquema (por ejemplo, una exportación reciente) no se toca.
    """
    from . import palettes, schemes
    appearance = prefs.get("appearance")
    if not isinstance(appearance, dict) or "color_scheme" in appearance:
        return prefs
    base = "nexo-light" if appearance.get("theme") == "light" else "nexo-dark"
    use_theme = appearance.get("use_theme_colors", True) is not False
    palette = appearance.get("palette", "theme")
    cursor = appearance.get("cursor_color")
    custom = schemes.values(base)
    changed = False
    if not use_theme:
        for field in ("foreground", "background"):
            try:
                custom[field] = _color(appearance.get(field))
                changed = True
            except ValueError:
                pass
        custom["cursor_foreground"] = custom["background"]
    if palette in palettes.PALETTES:
        custom["palette"] = list(palettes.PALETTES[palette])
        changed = True
    elif palette == "custom":
        try:
            custom["palette"] = _palette16(appearance.get("custom_palette"))
            changed = True
        except ValueError:
            pass
    if cursor is not None:
        try:
            custom["cursor"] = _color(cursor)
            changed = True
        except ValueError:
            pass
    if changed:
        appearance["color_scheme"] = "custom"
        appearance["custom_scheme"] = custom
    elif base != "nexo-dark":
        appearance["color_scheme"] = base
    # Sin colores propios ni tema claro no se fija nada: el predeterminado ya es
    # Nexo Dark y una importación así no debe cambiar el esquema actual.
    return prefs


def migrate_v4(prefs: dict) -> dict:
    """Formato 4 → 5 (0.3.0-beta.6): idioma de la interfaz.

    Hasta la beta.5 la interfaz solo existía en español: quien actualiza la
    conserva en español. Las instalaciones nuevas empiezan en inglés.
    """
    interface = prefs.setdefault("interface", {}) if isinstance(prefs, dict) else {}
    if isinstance(interface, dict) and "language" not in interface:
        interface["language"] = "es"
    return prefs


MIGRATIONS = {1: migrate_v1, 2: migrate_v2, 3: migrate_v3, 4: migrate_v4}

# Archivos que deja cualquier versión anterior en uso aunque nunca se haya
# cambiado una preferencia (sin preferences.json): indican una actualización.
PREVIOUS_INSTALL_FILES = (("config", "launchers.json"), ("config", "favorites.json"),
                          ("state", "window.json"))


def is_previous_install(config_dir, state_dir) -> bool:
    """¿Hay datos de una versión anterior sin archivo de preferencias?"""
    dirs = {"config": config_dir, "state": state_dir}
    return any((dirs[kind] / name).exists() for kind, name in PREVIOUS_INSTALL_FILES)


def startup_language(config_dir, state_dir) -> str:
    """Idioma elegido, leído sin modificar nada (antes de crear la aplicación,
    para la ayuda de la línea de órdenes y los mensajes de arranque)."""
    import json
    try:
        with open(config_dir / "preferences.json", "rb") as fh:
            data = json.loads(fh.read(storage.MAX_FILE_BYTES).decode("utf-8"))
    except FileNotFoundError:
        return "es" if is_previous_install(config_dir, state_dir) else i18n.DEFAULT
    except (OSError, ValueError):
        return i18n.DEFAULT
    if not isinstance(data, dict):
        return i18n.DEFAULT
    tree, _version, _favorites = upgrade(data)
    try:
        return _language(nested_get(tree, "interface.language", i18n.DEFAULT))
    except ValueError:
        return i18n.DEFAULT


def upgrade(data: dict) -> tuple:
    """Lleva un archivo de cualquier versión conocida al formato actual.

    Devuelve ``(preferencias_anidadas, versión_original, favoritos_migrados)``.
    """
    version = data.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        version = 1
    favorites = None
    if version == 1:
        prefs, favorites = MIGRATIONS[1](data)
    else:
        prefs = data.get("preferences") if isinstance(data.get("preferences"), dict) else {}
    if version <= 2:
        prefs = MIGRATIONS[2](prefs)
    if version <= 3:
        prefs = MIGRATIONS[3](prefs)
    if version <= 4:
        prefs = MIGRATIONS[4](prefs)
    return prefs, version, favorites


# ------------------------------------------------------------ preferencias
class Preferences(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        # tras escribir el archivo (para el aviso «Preferencias guardadas»)
        "saved": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, defaults_tree: dict, file):
        super().__init__()
        self.file = file
        self._defaults = {}
        for key, (fallback, check) in SCHEMA.items():
            value = nested_get(defaults_tree or {}, key, _MISSING)
            try:
                self._defaults[key] = check(copy.deepcopy(value)) if value is not _MISSING \
                    else check(copy.deepcopy(fallback))
            except (ValueError, TypeError):
                self._defaults[key] = fallback
        self._overrides = {}
        self._file_version = SCHEMA_VERSION
        self._timer = 0
        self._dirty = False
        self.load_result = storage.LoadResult()
        self.rejected_keys = []
        self.migrated_from = None
        self.migrated_favorites = None

    # -- lectura -----------------------------------------------------------
    def load(self) -> None:
        result = storage.read_json(self.file)
        self.load_result = result
        if result.status != "ok":
            return
        tree, version, favorites = upgrade(result.data)
        valid, rejected = validate_tree(tree)
        self.rejected_keys = rejected
        self._overrides = {k: v for k, v in valid.items() if v != self._defaults[k]}
        self._file_version = max(version, SCHEMA_VERSION)
        if version < SCHEMA_VERSION:
            self.migrated_from = version
            self.migrated_favorites = favorites
            self._dirty = True
            self.flush()               # se guarda ya migrado (el original, en .vN.bak)

    def adopt_previous_language(self) -> None:
        """Actualización desde una versión sin preferences.json: se mantiene el
        español en memoria. No se escribe nada hasta que el usuario cambie algo
        (entonces se guarda junto con ese cambio)."""
        if self.load_result.status == "missing" and "interface.language" not in self._overrides:
            self._overrides["interface.language"] = "es"

    def persist_language_choice(self) -> None:
        """Deja constancia del idioma decidido al iniciar cuando NexoTerminal ya
        está escribiendo otros datos del usuario (window.json al cerrar, accesos
        o favoritos al cambiarlos) y todavía no hay preferences.json.

        Sin esto, esos archivos harían que el siguiente arranque tomara una
        instalación nueva (inglés) por una anterior a la Etapa 3.2 (español).
        Se escribe el archivo con las preferencias actuales: vacío en una
        instalación nueva; con «es» si se adoptó el idioma de una versión
        anterior. Nunca sustituye un archivo existente ni uno ilegible."""
        if self.load_result.status in ("missing", "corrupt") and not self.file.exists():
            self._dirty = True
            self.flush()

    def get(self, key: str):
        if key not in SCHEMA:
            raise KeyError(key)
        return copy.deepcopy(self._overrides.get(key, self._defaults[key]))

    def default(self, key: str):
        return copy.deepcopy(self._defaults[key])

    def is_default(self, key: str) -> bool:
        return key not in self._overrides

    def overrides(self) -> dict:
        return copy.deepcopy(self._overrides)

    # -- escritura -----------------------------------------------------------
    def set(self, key: str, value) -> bool:
        """Valida y aplica un valor. Devuelve True si cambió el valor efectivo."""
        if key not in SCHEMA:
            raise KeyError(key)
        value = SCHEMA[key][1](copy.deepcopy(value))
        before = self.get(key)
        if value == self._defaults[key]:
            self._overrides.pop(key, None)
        else:
            self._overrides[key] = value
        if value == before:
            return False
        self._schedule_save()
        self.emit("changed", key)
        return True

    def reset(self, keys=None) -> list:
        """Restaura los predeterminados (todas las claves o las indicadas)."""
        keys = list(SCHEMA) if keys is None else list(keys)
        changed = [k for k in keys if k in self._overrides]
        for key in changed:
            del self._overrides[key]
        if changed:
            self._schedule_save()
            for key in changed:
                self.emit("changed", key)
        return changed

    def replace_overrides(self, values: dict) -> list:
        """Sustituye todas las preferencias (importación). Valores ya validados."""
        before = {k: self.get(k) for k in SCHEMA}
        self._overrides = {k: v for k, v in values.items()
                           if k in SCHEMA and v != self._defaults[k]}
        changed = [k for k in SCHEMA if self.get(k) != before[k]]
        self._schedule_save()
        for key in changed:
            self.emit("changed", key)
        return changed

    def to_tree(self) -> dict:
        tree = {}
        for key, value in sorted(self._overrides.items()):
            nested_set(tree, key, copy.deepcopy(value))
        return tree

    def _schedule_save(self) -> None:
        self._dirty = True
        if not self._timer:
            self._timer = GLib.timeout_add(SAVE_DELAY_MS, self._on_save_timer)

    def _on_save_timer(self):
        self._timer = 0
        self.flush()
        return GLib.SOURCE_REMOVE

    def flush(self) -> None:
        """Escribe ya los cambios pendientes (al cerrar o tras migrar)."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if not self._dirty:
            return
        if self.load_result.status == "unreadable":
            return                    # nunca se sobrescribe un archivo que no se pudo leer
        if self.migrated_from is not None and self.file.exists():
            backup = self.file.with_name(f"{self.file.name}.v{self.migrated_from}.bak")
            if not backup.exists():
                try:
                    backup.write_bytes(self.file.read_bytes())
                    backup.chmod(storage.FILE_MODE)
                except OSError:
                    pass
        storage.write_json_atomic(self.file, {
            "version": self._file_version,
            "preferences": self.to_tree(),
        })
        self._dirty = False
        self.emit("saved")
