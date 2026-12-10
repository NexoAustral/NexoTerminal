# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Barra lateral compacta (≈40 px) con iconos, ayudas emergentes y plegado.

Etapa 2:
- Las herramientas se pueden ordenar u ocultar (preferencia ``sidebar.tools``).
- Los accesos rápidos marcados como «fijados» aparecen bajo las herramientas,
  en una zona con desplazamiento: la barra nunca crece más que la ventana.
- Los menús emergentes se crean al abrirlos y se destruyen al cerrarlos
  (no ocupan memoria mientras no se usan y siempre muestran datos actuales).
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, GObject, Gtk  # noqa: E402

from .keybindings import tooltip  # noqa: E402
from .launchers import display_description, display_name  # noqa: E402
from .widgets import icon_button  # noqa: E402
from .i18n import N_, _  # noqa: E402

ICON_SIZE = 20

# id → (tipo, icono, texto de ayuda, acción o nombre del menú emergente)
TOOLS = {
    "new-tab": ("action", "tab-new", N_("New terminal"), "win.new-tab"),
    "clear": ("action", "eraser", N_("Clear screen"), "win.clear"),
    "copy": ("action", "copy", N_("Copy"), "win.copy"),
    "paste": ("action", "paste", N_("Paste"), "win.paste"),
    "find": ("action", "search", N_("Find"), "win.find"),
    "history": ("action", "history", N_("Command History"), "win.history"),
    "projects": ("popover", "folder", N_("Projects and favorite folders"), "projects"),
    "launchers": ("popover", "add", N_("Quick launchers"), "launchers"),
}
TOOL_LABELS = {      # textos sin traducir (msgid): se traducen al mostrarlos
    "new-tab": N_("New terminal"), "clear": N_("Clear screen"), "copy": N_("Copy"),
    "paste": N_("Paste"), "find": N_("Find"), "history": N_("History"),
    "projects": N_("Projects"), "launchers": N_("Quick launchers"),
}
SETTINGS = ("popover", "settings", N_("Settings"), "settings")
DEFAULT_TOOLS = [{"id": tool, "visible": True} for tool in TOOLS]


class Sidebar(Gtk.Revealer):
    __gsignals__ = {
        "launcher-activated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "popover-closed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, popover_factory, position: str = "left", icon_size: int = ICON_SIZE,
                 tools=None, launchers=()):
        super().__init__(transition_duration=160, reveal_child=True)
        self._factory = popover_factory
        self.buttons = {}
        self.position = position
        self._box = None
        self._menus = []            # menús de clic derecho (se destruyen al reconstruir)
        self.rebuild(tools or DEFAULT_TOOLS, launchers, icon_size, position)

    # -- construcción ------------------------------------------------------
    def rebuild(self, tools, launchers, icon_size: int, position: str) -> None:
        for menu in self._menus:
            menu.destroy()
        self._menus = []
        old = self.get_child()
        if old is not None:
            self.remove(old)
            old.destroy()
        self.buttons = {}
        self.position = position
        self.set_transition_type(Gtk.RevealerTransitionType.SLIDE_RIGHT if position == "left"
                                 else Gtk.RevealerTransitionType.SLIDE_LEFT)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        style = box.get_style_context()
        style.add_class("nexo-sidebar")
        style.add_class(f"icons-{icon_size}")
        if position == "right":
            style.add_class("right")

        for tool in tools:
            spec = TOOLS.get(tool["id"])
            if spec is not None and tool.get("visible", True):
                box.pack_start(self._make(spec, icon_size), False, False, 0)

        if launchers:
            box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
            pinned = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for launcher in launchers:
                pinned.pack_start(self._make_launcher(launcher, icon_size), False, False, 0)
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                          propagate_natural_height=True)
            scroller.add(pinned)
            box.pack_start(scroller, True, True, 0)

        box.pack_end(self._make(SETTINGS, icon_size), False, False, 0)
        box.pack_end(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        if "win.clear" in self.buttons:
            self._attach_clear_menu(self.buttons["win.clear"])
            self.buttons["win.clear"].set_tooltip_text(
                tooltip(_("Clear screen"), "win.clear") + "\n" + _("Right-click: more options"))
        self._box = box
        self.add(box)
        box.show_all()

    def _make(self, spec, icon_size):
        kind, icon, text, target = spec
        if kind == "action":
            button = icon_button(icon, tooltip(_(text), target), action=target, size=icon_size)
        else:
            button = icon_button(icon, _(text), size=icon_size, cls=Gtk.ToggleButton)
            button.connect("toggled", self._on_popover_toggled, target)
            button.popover = None
        self.buttons[target] = button
        return button

    def _make_launcher(self, launcher, icon_size):
        tip = display_name(launcher)
        description = display_description(launcher)
        if description:
            tip += f"\n{description}"
        if launcher.command:
            tip += f"\n{launcher.command}"
        button = icon_button(launcher.icon, tip, size=icon_size)
        button.connect("clicked", lambda *_: self.emit("launcher-activated", launcher.id))
        self.buttons[f"launcher:{launcher.id}"] = button
        return button

    # -- menús emergentes ------------------------------------------------------
    def _on_popover_toggled(self, button, name) -> None:
        if not button.get_active():
            if button.popover is not None:
                button.popover.popdown()
            return
        popover = self._factory(name)
        if popover is None:
            button.set_active(False)
            return
        popover.set_relative_to(button)
        popover.set_position(Gtk.PositionType.RIGHT if self.position == "left"
                             else Gtk.PositionType.LEFT)
        popover.connect("closed", self._on_popover_closed, button)
        button.popover = popover
        popover.popup()

    def _on_popover_closed(self, popover, button) -> None:
        button.popover = None
        button.set_active(False)
        # Se destruye después: la señal "closed" sigue en curso.
        GLib.idle_add(lambda: (popover.destroy(), False)[1])
        self.emit("popover-closed")

    def open_popover(self, name: str) -> bool:
        """Abre un menú desde un atajo. False si su botón no está visible."""
        button = self.buttons.get(name)
        if button is None or not self.get_reveal_child() or not button.get_mapped():
            return False
        button.set_active(True)
        return True

    def _attach_clear_menu(self, button):
        model = Gio.Menu()
        model.append(_("Clear screen"), "win.clear")
        model.append(_("Clear scrollback"), "win.clear-scrollback")
        menu = Gtk.Popover.new_from_model(button, model)
        menu.set_position(Gtk.PositionType.RIGHT if self.position == "left"
                          else Gtk.PositionType.LEFT)
        self._menus.append(menu)

        def on_press(_widget, event):
            if event.button == 3:
                menu.popup()
                return True
            return False

        button.connect("button-press-event", on_press)
