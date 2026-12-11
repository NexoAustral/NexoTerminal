# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Apariencia efectiva: tema (oscuro/claro/sistema) y estilo del terminal."""

from dataclasses import dataclass

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Vte", "2.91")
import os  # noqa: E402

from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango, PangoCairo, Vte  # noqa: E402

from . import fonts, schemes  # noqa: E402
from .theme import rgba  # noqa: E402

CURSOR_SHAPES = {
    "block": Vte.CursorShape.BLOCK,
    "ibeam": Vte.CursorShape.IBEAM,
    "underline": Vte.CursorShape.UNDERLINE,
}
BLINK_MODES = {
    "system": Vte.CursorBlinkMode.SYSTEM,
    "on": Vte.CursorBlinkMode.ON,
    "off": Vte.CursorBlinkMode.OFF,
}


def _interface_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source and source.lookup("org.gnome.desktop.interface", True):
        return Gio.Settings.new("org.gnome.desktop.interface")
    return None


def system_monospace_font() -> str:
    try:
        settings = _interface_settings()
        if settings is not None:
            name = settings.get_string("monospace-font-name")
            if name:
                return name
    except GLib.Error:
        pass
    return "Monospace 11"


def system_prefers_dark() -> bool:
    """Preferencia del escritorio: esquema de color o nombre del tema GTK."""
    try:
        settings = _interface_settings()
        if settings is not None and "color-scheme" in settings.list_keys():
            scheme = settings.get_string("color-scheme")
            if scheme == "prefer-dark":
                return True
            if scheme == "prefer-light":
                return False
    except GLib.Error:
        pass
    gtk_settings = Gtk.Settings.get_default()
    name = (gtk_settings.get_property("gtk-theme-name") or "") if gtk_settings else ""
    return "dark" in name.lower()


def resolve_theme_name(preference: str) -> str:
    if preference == "system":
        return "dark" if system_prefers_dark() else "light"
    return preference if preference in ("dark", "light") else "dark"


# -- perfil tipográfico «CMD clásico» ----------------------------------------
# Fuente elegida y aprobada por el usuario (0.3.0-beta.3): PxPlus IBM EGA 8x14,
# incluida con NexoTerminal y registrada solo para este proceso (``fonts.py``).
# Es la única fuente pixelada del perfil. Nunca fuentes de Microsoft.
CMD_FONTS = (
    ("PxPlus IBM EGA 8x14", "The Ultimate Oldschool PC Font Pack v2.2 (VileR) — CC BY-SA 4.0"),
)
# Aproximación vectorial solo si la fuente incluida no se pudo cargar.
CMD_FALLBACKS = ("Liberation Mono", "Nimbus Mono PS", "DejaVu Sans Mono", "Monospace")


def cmd_font() -> tuple:
    """(familia, es_pixelada, procedencia) para el perfil «CMD clásico»."""
    fonts.ensure_registered()
    found = installed_font([name for name, _src in CMD_FONTS])
    if found:
        return found, True, dict(CMD_FONTS)[found]
    return installed_font(CMD_FALLBACKS) or "Monospace", False, ""


def installed_font(candidates) -> str:
    """Primera familia de ``candidates`` instalada (o cadena vacía)."""
    if not candidates:
        return ""
    families = {f.get_name().lower() for f in PangoCairo.FontMap.get_default().list_families()}
    for name in candidates:
        if name.lower() in families:
            return name
    return ""


# -- tema GTK de las ventanas propias (solo en este proceso) -------------------
THEME_DIRS = ("~/.themes", "~/.local/share/themes", "/usr/local/share/themes",
              "/usr/share/themes")


def gtk_theme_exists(name: str) -> bool:
    if name in ("Adwaita", "HighContrast"):
        return True
    return any(os.path.isdir(os.path.join(os.path.expanduser(d), name, "gtk-3.0"))
               for d in THEME_DIRS)


def gtk_theme_variant(system_theme: str, want_dark: bool) -> str:
    """Variante clara u oscura del tema GTK del sistema, si existe.

    ``Mint-Y-Dark-Aqua`` ↔ ``Mint-Y-Aqua``, ``Adwaita-dark`` ↔ ``Adwaita``…
    Devuelve cadena vacía si el tema ya es del tipo pedido o no hay variante.
    """
    name = system_theme or ""
    parts = name.split("-")
    dark_parts = [p for p in parts if p.lower() in ("dark", "darker")]
    is_dark = bool(dark_parts)
    if is_dark == want_dark:
        return ""
    if want_dark:
        candidates = [name + "-dark", name + "-Dark"]
        if len(parts) >= 2:
            candidates.insert(0, "-".join(parts[:2] + ["Dark"] + parts[2:]))
    else:
        candidates = ["-".join(p for p in parts if p.lower() not in ("dark", "darker"))]
    for candidate in candidates:
        if candidate and candidate != name and gtk_theme_exists(candidate):
            return candidate
    return ""


def translucency_available(screen=None) -> bool:
    screen = screen or Gdk.Screen.get_default()
    return bool(screen and screen.is_composited() and screen.get_rgba_visual())


# Las fuentes «Px» del Oldschool PC Font Pack reproducen una rejilla de píxeles:
# solo se ven nítidas si cada píxel del diseño ocupa un número entero de
# píxeles de pantalla. En PxPlus IBM EGA 8x14 un píxel del diseño son 100 de
# las 1600 unidades por em (ascendente 1100 + descendente 300 = 14 píxeles;
# avance 800 = 8): con un em de 16 px el carácter mide exactamente 8×14 px, y
# con 32 px, 16×28. Por eso el tamaño se fija en píxeles absolutos, múltiplos
# del em nativo, y no en puntos (que dependen de los ppp). El tamaño elegido
# por el usuario (en puntos) se convierte a píxeles con la resolución de la
# pantalla y se redondea al múltiplo más próximo; con escala HiDPI
# (GDK_SCALE=2) GTK duplica esos píxeles y sigue siendo un múltiplo entero.
# familia → (em nativo en px, celda nativa ancho×alto en px)
PIXEL_FONTS = {"PxPlus IBM EGA 8x14": (16, (8, 14))}
DEFAULT_DPI = 96.0


def pixel_font_cell(family: str) -> tuple:
    """Celda nativa (ancho, alto) en píxeles de una fuente pixelada, o (0, 0)."""
    return PIXEL_FONTS.get(family, (0, (0, 0)))[1]


def is_wayland(display=None) -> bool:
    """True si GTK usa el backend Wayland nativo (no XWayland). Se detecta por el tipo
    de la pantalla, sin cargar bibliotecas de X11 ni de Wayland."""
    display = display or Gdk.Display.get_default()
    return bool(display) and GObject.type_name(display.__gtype__).startswith("GdkWayland")


def screen_dpi() -> float:
    screen = Gdk.Screen.get_default()
    dpi = screen.get_resolution() if screen else -1
    return dpi if dpi and dpi > 0 else DEFAULT_DPI


def pixel_font_px(family: str, size_pt, dpi: float = None) -> int:
    """Em en píxeles (múltiplo del em nativo) para un tamaño de ``size_pt`` puntos."""
    em = PIXEL_FONTS.get(family, (0,))[0]
    if not em:
        return 0
    if not size_pt:
        size_pt = (Pango.FontDescription.from_string(system_monospace_font()).get_size()
                   / Pango.SCALE) or 11
    px = size_pt * (dpi or screen_dpi()) / 72.0
    return max(1, round(px / em)) * em


def uses_pixel_font(prefs_profile: str) -> bool:
    """El perfil «CMD clásico» con una fuente pixelada instalada."""
    return prefs_profile == "cmd" and cmd_font()[1]


def font_description(family, size, profile: str = "standard") -> Pango.FontDescription:
    if profile == "cmd":
        # Solo cambia la familia que se dibuja: «appearance.font» no se toca,
        # así que al volver al perfil estándar reaparece la fuente anterior.
        family = cmd_font()[0]
        px = pixel_font_px(family, size)
        if px:
            desc = Pango.FontDescription.from_string(family)
            desc.set_absolute_size(px * Pango.SCALE)
            return desc
    desc = Pango.FontDescription.from_string(family or system_monospace_font())
    if size:
        desc.set_size(int(round(size * Pango.SCALE)))
    elif not desc.get_size():
        desc.set_size(11 * Pango.SCALE)
    return desc


@dataclass
class TerminalStyle:
    font: Pango.FontDescription
    foreground: Gdk.RGBA
    background: Gdk.RGBA
    palette: list
    cursor: Gdk.RGBA
    cursor_foreground: Gdk.RGBA
    highlight: Gdk.RGBA
    highlight_foreground: Gdk.RGBA
    suggestion: Gdk.RGBA            # texto de las sugerencias de órdenes
    cursor_shape: Vte.CursorShape
    blink_mode: Vte.CursorBlinkMode
    opacity: float
    scrollback_lines: int
    audible_bell: bool
    bold_is_bright: bool
    pixel_font: bool = False      # sin suavizado: píxeles definidos (CMD clásico)

    @property
    def translucent(self) -> bool:
        return self.opacity < 0.999


def build_style(theme, prefs) -> TerminalStyle:
    """Estilo del terminal. Los colores salen solo del esquema de colores
    (independiente del tema de la interfaz ``theme`` y de la tipografía)."""
    scheme = schemes.effective(prefs)
    opacity = prefs.get("appearance.opacity") / 100.0 if translucency_available() else 1.0
    scrollback = -1 if prefs.get("terminal.scrollback_unlimited") \
        else prefs.get("terminal.scrollback_lines")
    return TerminalStyle(
        font=font_description(prefs.get("appearance.font"), prefs.get("appearance.font_size"),
                              prefs.get("appearance.font_profile")),
        foreground=rgba(scheme["foreground"]), background=rgba(scheme["background"]),
        palette=[rgba(c) for c in scheme["palette"]],
        cursor=rgba(scheme["cursor"]), cursor_foreground=rgba(scheme["cursor_foreground"]),
        highlight=rgba(scheme["selection_background"]),
        highlight_foreground=rgba(scheme["selection_foreground"]),
        suggestion=rgba(scheme["suggestion"]),
        cursor_shape=CURSOR_SHAPES[prefs.get("appearance.cursor_shape")],
        blink_mode=BLINK_MODES[prefs.get("appearance.cursor_blink")],
        opacity=opacity,
        scrollback_lines=scrollback,
        audible_bell=prefs.get("terminal.audible_bell"),
        bold_is_bright=prefs.get("appearance.bold_is_bright"),
        pixel_font=uses_pixel_font(prefs.get("appearance.font_profile")),
    )


def theme_extra_css(theme) -> str:
    """Ajustes para el tema claro sobre un tema del sistema oscuro: los botones
    de la barra de título usarían el color claro del sistema y no se verían."""
    if theme.name != "light":
        return ""
    return ("headerbar.nexo-headerbar button.titlebutton:not(.close) "
            "{ color: %s; }\n" % theme.ui["icon"])


def translucent_css(style: TerminalStyle) -> str:
    """Estilos para la transparencia: solo el área del terminal es translúcida."""
    if not style.translucent:
        return ""
    bg = style.background
    color = "rgba({:d},{:d},{:d},{:.3f})".format(
        round(bg.red * 255), round(bg.green * 255), round(bg.blue * 255), style.opacity)
    return (
        "window.nexo-window.nexo-translucent,\n"
        "window.nexo-window.nexo-translucent.background { background-color: %s; }\n"
        "window.nexo-translucent notebook.nexo-notebook,\n"
        "window.nexo-translucent notebook.nexo-notebook > stack,\n"
        "window.nexo-translucent notebook.nexo-notebook > header,\n"
        "window.nexo-translucent scrolledwindow.nexo-terminal-container "
        "{ background-color: transparent; background-image: none; }\n" % color
    )
