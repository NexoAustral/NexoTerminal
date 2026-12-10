# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Widgets reutilizables: botones de icono, avisos flotantes y selectores."""

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .icons import Icon  # noqa: E402


def release_on_destroy(widget) -> None:
    """Rompe los ciclos de referencias al destruir una ventana o menú.

    Las funciones conectadas a señales de los widgets hijos suelen capturar
    la ventana (``self``) y la ventana guarda a los hijos en sus atributos:
    ese ciclo pasa por objetos GObject y el recolector de Python no lo libera.
    Tras ``destroy`` se vacían los atributos de Python (en un ciclo ocioso,
    cuando ya han terminado los demás manejadores de «destroy»).
    """
    def clear():
        widget.__dict__.clear()
        return GLib.SOURCE_REMOVE

    widget.connect("destroy", lambda *_: GLib.idle_add(clear))


def _root_xy(event):
    """Coordenadas de pantalla de un evento (o None). PyGObject devuelve
    (ok, x, y) para Gdk.Event y (x, y) para Gdk.EventButton."""
    coords = event.get_root_coords()
    if len(coords) == 3:
        return coords[1:] if coords[0] else None
    return tuple(coords)


def steady_combo(combo: Gtk.ComboBox) -> None:
    """Un clic abre la lista del selector y soltar el botón no la cierra.

    GTK 3 abre la lista al *pulsar* y la sitúa con el elemento activo bajo el
    puntero. Si el puntero se mueve aunque sea 1 px antes de soltar (los
    ratones de 1000 Hz lo hacen siempre), GTK interpreta «pulsar, arrastrar y
    soltar»: al soltar activa ese elemento y la lista se cierra sin cambiar
    nada. Reproducido con un selector GTK estándar fuera de NexoTerminal
    (Etapa 3.1, beta.5; decisión D75 de PROJECT.md).

    Aquí, la primera liberación tras abrir con el ratón se ignora si el
    puntero no ha salido del umbral de arrastre del sistema: la lista sigue
    abierta hasta elegir, pulsar Escape o hacer clic fuera. Arrastrar más
    allá del umbral y soltar sobre una opción la sigue eligiendo. El teclado
    no cambia. Sin temporizadores.
    """
    if getattr(combo, "_nexo_steady", False):
        return
    combo._nexo_steady = True
    state = {"press": None}

    def on_release(_menu, event) -> bool:
        press, state["press"] = state["press"], None
        if press is None or event.button != Gdk.BUTTON_PRIMARY:
            return False
        point = _root_xy(event)
        settings = Gtk.Settings.get_default()
        limit = settings.props.gtk_dnd_drag_threshold if settings else 8
        return bool(point and abs(point[0] - press[0]) <= limit
                    and abs(point[1] - press[1]) <= limit)

    def on_shown(widget, _pspec) -> None:
        state["press"] = None
        if not widget.props.popup_shown:
            return
        event = Gtk.get_current_event()
        if event is not None and event.type == Gdk.EventType.BUTTON_PRESS:
            state["press"] = _root_xy(event)
        for menu in Gtk.Menu.get_for_attach_widget(widget):
            if not getattr(menu, "_nexo_steady", False):
                menu._nexo_steady = True
                menu.connect("button-release-event", on_release)

    combo.connect("notify::popup-shown", on_shown)


def steady_combos(root: Gtk.Widget) -> int:
    """Aplica :func:`steady_combo` a todos los selectores bajo ``root``."""
    count = 0
    if isinstance(root, Gtk.ComboBox):
        steady_combo(root)
        count += 1
    if isinstance(root, Gtk.Container):
        for child in root.get_children():
            count += steady_combos(child)
    return count


def icon_button(icon: str, tooltip: str, action: str = None, size: int = 20,
                small: bool = False, cls=Gtk.Button) -> Gtk.Button:
    button = cls()
    button.get_style_context().add_class("nexo-icon-button")
    if small:
        button.get_style_context().add_class("small")
    button.set_relief(Gtk.ReliefStyle.NONE)
    button.set_can_focus(False)
    button.set_tooltip_text(tooltip)
    if action:
        button.set_action_name(action)
    child = button.get_child()
    if child is not None:          # Gtk.MenuButton trae una flecha propia
        button.remove(child)
    button.add(Icon(icon, size))
    return button


class Toast(Gtk.Revealer):
    """Aviso breve y discreto. Se oculta con un único temporizador (sin sondeo)."""

    def __init__(self):
        super().__init__(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                         transition_duration=150,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self._label = Gtk.Label(wrap=True, max_width_chars=70, xalign=0)
        frame = Gtk.Box()
        frame.get_style_context().add_class("nexo-floating")
        frame.get_style_context().add_class("nexo-toast")
        frame.add(self._label)
        self.add(frame)
        self.set_no_show_all(True)
        frame.show_all()
        self._timer = 0
        self.connect("destroy", lambda *_: self._cancel())

    def _cancel(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def show_message(self, text: str, seconds: int = 4) -> None:
        self._label.set_text(text)
        self.show()
        self.set_reveal_child(True)
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(seconds, self._hide)

    def _hide(self):
        self._timer = 0
        self.set_reveal_child(False)
        return GLib.SOURCE_REMOVE
