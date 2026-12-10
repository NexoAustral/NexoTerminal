# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Gestión de pestañas: Gtk.Notebook (páginas) y barra de pestañas propia."""

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, GObject, Gtk, Pango  # noqa: E402

from . import keybindings  # noqa: E402

from .i18n import _  # noqa: E402
from .keybindings import tooltip  # noqa: E402
from .widgets import icon_button  # noqa: E402


# Geometría del diseño aprobado (px lógicos): pestañas de ancho fijo que solo
# se estrechan cuando no caben; «+» y «▾» justo después de la última.
TAB_NATURAL_WIDTH = 210
TAB_MIN_WIDTH = 96
_TAB_TARGET = "NEXO_TAB"


class TabLabel(Gtk.EventBox):
    """Pestaña de la barra propia: título a la izquierda y «×» a la derecha.

    Clic: seleccionar. Clic central: cerrar. Doble clic: renombrar.
    Arrastrar: reordenar (dentro de la misma ventana)."""

    def __init__(self, on_close, on_rename=None, on_select=None):
        super().__init__(visible_window=False)
        self.box = Gtk.Box(spacing=6)
        self.box.get_style_context().add_class("nexo-tab")
        self.label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, xalign=0,
                               width_chars=1, max_width_chars=1)
        close = icon_button("close", tooltip(_("Close tab"), "win.close-tab"),
                            size=14, small=True)
        close.get_style_context().add_class("nexo-tab-close")
        close.connect("clicked", lambda *_: on_close())
        self.box.pack_start(self.label, True, True, 0)
        self.box.pack_end(close, False, False, 0)
        self.add(self.box)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("enter-notify-event",
                     lambda *_: self.box.set_state_flags(Gtk.StateFlags.PRELIGHT, False))
        self.connect("leave-notify-event", self._on_leave)

        def on_press(_w, ev):
            if ev.button != 1:
                return False
            if ev.type == Gdk.EventType._2BUTTON_PRESS and on_rename is not None:
                on_rename()
                return True
            if ev.type == Gdk.EventType.BUTTON_PRESS and on_select is not None:
                on_select()
            return False                    # deja empezar el arrastre
        self.connect("button-press-event", on_press)
        # Clic central sobre la pestaña: cerrar (como en GNOME Terminal)
        self.connect("button-release-event",
                     lambda _w, ev: (on_close(), True)[1] if ev.button == 2 else False)
        self.show_all()

    def _on_leave(self, _w, event):
        if event.detail != Gdk.NotifyType.INFERIOR:      # no al pasar sobre «×»
            self.box.unset_state_flags(Gtk.StateFlags.PRELIGHT)
        return False

    def set_active(self, active: bool) -> None:
        if active:
            self.box.set_state_flags(Gtk.StateFlags.CHECKED, False)
        else:
            self.box.unset_state_flags(Gtk.StateFlags.CHECKED)

    def do_get_preferred_width(self):
        return TAB_MIN_WIDTH, TAB_NATURAL_WIDTH


class TabManager(GObject.Object):
    """Pestañas: Gtk.Notebook (sin cabecera) para las páginas y una barra propia.

    Gtk.Notebook coloca siempre sus «action widgets» en el extremo derecho;
    el diseño aprobado pone «+» y «▾» inmediatamente después de la última
    pestaña, así que la cabecera se dibuja aparte (``self.bar``) y el
    cuaderno solo muestra la página activa. El orden de las páginas del
    cuaderno sigue siendo la única fuente de verdad."""

    __gsignals__ = {
        "close-requested": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "rename-requested": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "switched": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "tabs-visibility-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
    }

    def __init__(self):
        super().__init__()
        nb = Gtk.Notebook(show_tabs=False, show_border=False)
        nb.get_style_context().add_class("nexo-notebook")
        nb.set_can_focus(False)
        nb.connect("switch-page", self._on_switch_page)
        nb.connect("page-added", self._on_pages_changed)
        nb.connect("page-removed", self._on_pages_changed)
        nb.connect("page-reordered", self._on_pages_changed)
        self.notebook = nb
        self._labels = {}
        self._dragged = None
        self._always_show = False

        self._tab_box = Gtk.Box(spacing=4)
        self._scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                            vscrollbar_policy=Gtk.PolicyType.NEVER,
                                            propagate_natural_width=True,
                                            propagate_natural_height=True)
        self._scroller.add(self._tab_box)
        self.new_session = self._new_session_buttons()
        bar = Gtk.Box(spacing=0)
        bar.get_style_context().add_class("nexo-tabbar")
        bar.pack_start(self._scroller, False, True, 0)
        bar.pack_start(self.new_session, False, False, 0)
        bar.show_all()
        bar.set_no_show_all(True)
        self.bar = bar
        self._update_tabs_visibility()

    # ------------------------------------------------------ «+» y «▾»
    def _new_session_buttons(self) -> Gtk.Box:
        """Botón «+» (pestaña nueva, sin preguntas) y «▾» con su menú, juntos."""
        new_tab = icon_button("add", tooltip(_("New tab"), "win.new-tab"),
                              action="win.new-tab", size=18)
        new_tab.get_style_context().add_class("nexo-tabbar-button")
        chooser = icon_button("go-down", _("New tab or window"), size=16,
                              cls=Gtk.ToggleButton)
        chooser.get_style_context().add_class("nexo-tabbar-button")
        chooser.get_style_context().add_class("nexo-new-session-menu")
        box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        box.get_style_context().add_class("nexo-new-session")
        box.pack_start(new_tab, False, False, 0)
        box.pack_start(chooser, False, False, 0)
        menu = self._new_session_menu()
        menu.attach_to_widget(chooser, None)
        # Como en la referencia: el menú se abre bajo el grupo «+ ▾», alineado
        # con el borde izquierdo de «+».
        menu.set_property("rect-anchor-dy", 6)

        def on_toggled(button):
            if button.get_active() and not menu.get_visible():
                menu.popup_at_widget(new_tab, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            elif not button.get_active() and menu.get_visible():
                menu.popdown()
        chooser.connect("toggled", on_toggled)
        menu.connect("hide", lambda *_: chooser.set_active(False))
        self.new_session_menu = menu
        box.show_all()
        return box

    @staticmethod
    def _new_session_menu() -> Gtk.Menu:
        """Menú del diseño aprobado: «Nueva pestaña  Ctrl+T», separador,
        «Nueva ventana  Ctrl+Shift+N» (atajo vigente, atenuado a la derecha)."""
        menu = Gtk.Menu(reserve_toggle_size=False)
        menu.get_style_context().add_class("nexo-tab-menu")
        # La ventana emergente del menú: fondo transparente para que se vean
        # las esquinas redondeadas (con compositor).
        menu.get_toplevel().get_style_context().add_class("nexo-tab-menu-window")
        shortcuts = []
        for index, (text, action) in enumerate(((_("New tab"), "win.new-tab"),
                                                (_("New window"), "win.new-window"))):
            if index:
                menu.append(Gtk.SeparatorMenuItem())
            row = Gtk.Box(spacing=48)
            row.pack_start(Gtk.Label(label=text, xalign=0), True, True, 0)
            shortcut = Gtk.Label(xalign=1)
            shortcut.get_style_context().add_class("nexo-menu-shortcut")
            row.pack_end(shortcut, False, False, 0)
            item = Gtk.MenuItem(action_name=action)
            item.add(row)
            item.action = action
            item.shortcut = shortcut
            menu.append(item)
            shortcuts.append((shortcut, action))

        def refresh(*_args):                 # refleja atajos personalizados
            for label, action in shortcuts:
                label.set_text(keybindings.shortcut_text(action))
        refresh()
        menu.connect("show", refresh)
        menu.show_all()
        return menu

    def add(self, view, position: int = -1) -> None:
        label = TabLabel(lambda: self.emit("close-requested", view),
                         lambda: self.emit("rename-requested", view),
                         lambda: self.notebook.set_current_page(self.notebook.page_num(view)))
        self._setup_drag(label, view)
        self._labels[view] = label
        self._tab_box.pack_start(label, False, True, 0)
        view.show_all()
        index = self.notebook.insert_page(view, Gtk.Label(), position)
        self.notebook.set_current_page(index)

    def remove(self, view) -> None:
        index = self.notebook.page_num(view)
        if index >= 0:
            self.notebook.remove_page(index)
        label = self._labels.pop(view, None)
        if label is not None:
            label.destroy()

    def set_title(self, view, text: str, tip: str = None) -> None:
        label = self._labels.get(view)
        if label is not None:
            label.label.set_text(text)
            label.set_tooltip_text(tip)

    def title(self, view) -> str:
        label = self._labels.get(view)
        return label.label.get_text() if label is not None else ""

    def views(self) -> list:
        return [self.notebook.get_nth_page(i) for i in range(self.notebook.get_n_pages())]

    def current(self):
        index = self.notebook.get_current_page()
        return self.notebook.get_nth_page(index) if index >= 0 else None

    def count(self) -> int:
        return self.notebook.get_n_pages()

    def select(self, index: int) -> None:
        if 0 <= index < self.count():
            self.notebook.set_current_page(index)

    def cycle(self, step: int) -> None:
        n = self.count()
        if n > 1:
            self.notebook.set_current_page((self.notebook.get_current_page() + step) % n)

    def move_current(self, step: int) -> None:
        view = self.current()
        if view is None:
            return
        target = self.notebook.get_current_page() + step
        if 0 <= target < self.count():
            self.notebook.reorder_child(view, target)

    def _on_switch_page(self, _nb, page, _num):
        for view, label in self._labels.items():
            label.set_active(view is page)
        label = self._labels.get(page)
        if label is not None:
            GLib.idle_add(self._scroll_to, label)
        self.emit("switched", page)

    def _scroll_to(self, label) -> bool:
        """Desplaza la barra para que la pestaña activa se vea (si no caben todas)."""
        alloc = label.get_allocation()
        adj = self._scroller.get_hadjustment()
        if alloc.x < adj.get_value():
            adj.set_value(alloc.x)
        elif alloc.x + alloc.width > adj.get_value() + adj.get_page_size():
            adj.set_value(alloc.x + alloc.width - adj.get_page_size())
        return GLib.SOURCE_REMOVE

    def _on_pages_changed(self, *_args):
        """Mantiene la barra en el mismo orden que las páginas del cuaderno."""
        for index, view in enumerate(self.views()):
            label = self._labels.get(view)
            if label is not None:
                self._tab_box.reorder_child(label, index)
        self._update_tabs_visibility()

    # ------------------------------------------------ arrastrar para reordenar
    def _setup_drag(self, label, view) -> None:
        targets = [Gtk.TargetEntry.new(_TAB_TARGET, Gtk.TargetFlags.SAME_APP, 0)]
        label.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, targets, Gdk.DragAction.MOVE)
        label.drag_dest_set(Gtk.DestDefaults.MOTION | Gtk.DestDefaults.HIGHLIGHT,
                            targets, Gdk.DragAction.MOVE)
        label.connect("drag-begin", lambda *_: setattr(self, "_dragged", view))
        label.connect("drag-end", lambda *_: setattr(self, "_dragged", None))
        label.connect("drag-drop", self._on_drag_drop, view)

    def _on_drag_drop(self, _label, context, _x, _y, time, target_view) -> bool:
        dragged = self._dragged
        ok = dragged is not None and dragged in self._labels and dragged is not target_view
        if ok:
            self.notebook.reorder_child(dragged, self.notebook.page_num(target_view))
            self.notebook.set_current_page(self.notebook.page_num(dragged))
        Gtk.drag_finish(context, ok, False, time)
        return True

    def tabs_visible(self) -> bool:
        return self.bar.get_visible()

    def set_always_show(self, always: bool) -> None:
        """Preferencia: mostrar la barra de pestañas aunque haya una sola."""
        self._always_show = bool(always)
        self._update_tabs_visibility()

    def _update_tabs_visibility(self, *_args):
        # Diseño aprobado: por defecto la barra de pestañas solo aparece con 2 o más.
        visible = self._always_show or self.notebook.get_n_pages() > 1
        if visible != self.bar.get_visible():
            self.bar.set_visible(visible)
            self.emit("tabs-visibility-changed", visible)
