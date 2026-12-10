# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Atajos de teclado (compatibles con los predeterminados de GNOME Terminal).

Las acciones con prefijo ``win.`` están definidas en ``window.MainWindow``.
``SHORTCUTS`` es la tabla predeterminada; el usuario puede sustituir atajos
(preferencia ``shortcuts``) y ``check_accel`` detecta conflictos.
"""

from .i18n import N_, _

# (acción detallada, aceleradores, descripción para la ayuda; en inglés, se
# traduce al mostrarla)
SHORTCUTS = [
    ("win.new-tab", ["<Ctrl>t", "<Ctrl><Shift>t"], N_("New tab")),
    ("win.new-window", ["<Ctrl><Shift>n"], N_("New window")),
    ("win.close-tab", ["<Ctrl><Shift>w"], N_("Close tab")),
    ("win.close-window", ["<Ctrl><Shift>q"], N_("Close window")),
    ("win.copy", ["<Ctrl><Shift>c"], N_("Copy")),
    ("win.paste", ["<Ctrl><Shift>v"], N_("Paste")),
    ("win.find", ["<Ctrl><Shift>f"], N_("Find")),
    ("win.find-next", ["<Ctrl><Shift>g"], N_("Find next")),
    ("win.find-previous", ["<Ctrl><Shift>h"], N_("Find previous")),
    ("win.clear", ["<Ctrl><Shift>l"], N_("Clear screen")),
    ("win.clear-scrollback", ["<Ctrl><Shift>k"],
     N_("Clear scrollback")),
    ("win.toggle-sidebar", ["<Ctrl><Shift>b"], N_("Show or hide the sidebar")),
    ("win.next-tab", ["<Ctrl>Page_Down"], N_("Next tab")),
    ("win.previous-tab", ["<Ctrl>Page_Up"], N_("Previous tab")),
    ("win.move-tab-right", ["<Ctrl><Shift>Page_Down"], N_("Move tab right")),
    ("win.move-tab-left", ["<Ctrl><Shift>Page_Up"], N_("Move tab left")),
    ("win.zoom-in", ["<Ctrl>plus", "<Ctrl>equal", "<Ctrl>KP_Add"], N_("Zoom in")),
    ("win.zoom-out", ["<Ctrl>minus", "<Ctrl>KP_Subtract"], N_("Zoom out")),
    ("win.zoom-reset", ["<Ctrl>0", "<Ctrl>KP_0"], N_("Normal size")),
    ("win.fullscreen", ["F11"], N_("Full screen")),
    ("win.preferences", ["<Ctrl>comma"], N_("Preferences")),
    ("win.history", [], N_("Command History")),
    ("win.projects", [], N_("Favorite folders")),
    ("win.launchers", [], N_("Quick launchers")),
    ("win.new-launcher", [], N_("New quick launcher")),
    ("win.duplicate-tab", [], N_("Duplicate tab")),
    ("win.rename-tab", [], N_("Rename tab")),
    ("win.save-output", [], N_("Save output as text")),
    ("win.open-folder", [], N_("Open the current folder in Nemo")),
] + [
    (f"win.switch-tab({i})", [f"<Alt>{i}"], N_("Switch to tab {n}")) for i in range(1, 10)
]

ACTION_NAMES = frozenset(action for action, _a, _l in SHORTCUTS)
_LABELS = {action: label for action, _a, label in SHORTCUTS}


def _gtk():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    return Gtk


def effective(overrides: dict = None) -> list:
    """Tabla en uso: predeterminados con las sustituciones del usuario."""
    overrides = overrides or {}
    return [(action, list(overrides.get(action, accels)), _describe(action, label))
            for action, accels, label in SHORTCUTS]


def _describe(action: str, label: str) -> str:
    """Descripción traducida (``{n}``: número de pestaña de ``win.switch-tab(n)``)."""
    text = _(label)
    if "{n}" in text and "(" in action:
        text = text.format(n=action[action.index("(") + 1:-1])
    return text


def install(app, overrides: dict = None) -> None:
    for action, accels, _label in effective(overrides):
        valid = [a for a in accels if normalize(a)]
        app.set_accels_for_action(action, valid)


def normalize(accel: str) -> str:
    """Forma canónica de GTK ('<Primary><Shift>c') o '' si no es válida."""
    Gtk = _gtk()
    key, mods = Gtk.accelerator_parse(accel)
    if not key:
        return ""
    return Gtk.accelerator_name(key, mods)


def label(accel: str) -> str:
    Gtk = _gtk()
    key, mods = Gtk.accelerator_parse(accel)
    return Gtk.accelerator_get_label(key, mods) if key else ""


def check_accel(action: str, accel: str, table: list) -> str:
    """Comprueba un atajo nuevo para ``action``.

    Devuelve '' si es aceptable o un mensaje con el motivo del rechazo:
    atajo no válido, tecla que el terminal necesita o conflicto con otra acción.
    """
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    Gtk = _gtk()
    key, mods = Gtk.accelerator_parse(accel)
    if not key:
        return _("The shortcut is not valid.")
    mods &= Gtk.accelerator_get_default_mod_mask()
    ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
    shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
    alt = bool(mods & Gdk.ModifierType.MOD1_MASK)
    sup = bool(mods & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.MOD4_MASK))
    is_fkey = Gdk.KEY_F1 <= key <= Gdk.KEY_F35
    char = chr(Gdk.keyval_to_unicode(key)) if Gdk.keyval_to_unicode(key) else ""
    is_text = bool(char) and char.isprintable() and not char.isspace()
    nice = Gtk.accelerator_get_label(key, mods)

    if key in (Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Tab,
               Gdk.KEY_BackSpace) and not (ctrl and shift):
        return _("{key} is essential in the terminal and cannot be used as a shortcut.").format(key=nice)
    if not (ctrl or alt or sup) and not is_fkey:
        return _("{key} has no Ctrl, Alt or Super: it would no longer reach the terminal "
                 "(typing text or moving the cursor).").format(key=nice)
    canonical = Gtk.accelerator_name(key, mods)
    if ctrl and not shift and not alt and not sup and is_text and char.isalpha() \
            and canonical not in _default_canonicals(action):
        return _("{key} sends a control character used by the shell and programs "
                 "(Ctrl+C interrupts, Ctrl+R searches…). Add Shift.").format(key=nice)
    if alt and not ctrl and not sup and is_text and char.isalpha():
        return _("{key} is used by Bash and editors (Alt+B, Alt+F…). Use Ctrl+Shift.").format(key=nice)
    for other, accels, other_label in table:
        if other == action:
            continue
        for existing in accels:
            if normalize(existing) == canonical:
                return _("{key} is already assigned to “{action}”.").format(key=nice, action=other_label)
    return ""


def _default_canonicals(action: str) -> set:
    for name, accels, _label in SHORTCUTS:
        if name == action:
            return {normalize(a) for a in accels}
    return set()


def is_control_char_accel(keyval: int, state) -> bool:
    """Ctrl+letra sin otros modificadores: el carácter de control que usan los
    programas del terminal (p. ej. Ctrl+T, «nueva pestaña» desde la 0.3.0-beta.2).

    La ventana solo lo trata como atajo en el prompt del shell; con un
    programa en primer plano, la tecla llega a ese programa (nano, vim…).
    """
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    Gtk = _gtk()
    mods = state & Gtk.accelerator_get_default_mod_mask()
    if mods != Gdk.ModifierType.CONTROL_MASK:
        return False
    char = Gdk.keyval_to_unicode(Gdk.keyval_to_lower(keyval))
    return bool(char) and chr(char).isalpha()


def find_conflicts(table: list) -> list:
    """Pares (atajo, acción_a, acción_b) que comparten el mismo atajo."""
    seen, conflicts = {}, []
    for action, accels, _label in table:
        for accel in accels:
            canonical = normalize(accel)
            if not canonical:
                continue
            if canonical in seen and seen[canonical] != action:
                conflicts.append((canonical, seen[canonical], action))
            else:
                seen[canonical] = action
    return conflicts


def accel_label(action: str, overrides: dict = None) -> str:
    """Texto legible del primer atajo de una acción (para ayudas emergentes)."""
    for name, accels, _label in effective(overrides if overrides is not None else _current):
        if name == action and accels:
            return label(accels[0])
    return ""


def shortcut_text(action: str) -> str:
    """Atajo vigente de ``action`` como en el diseño aprobado del menú de
    pestañas: modificadores en orden Ctrl, Shift, Alt, Super y la tecla
    (p. ej. «Ctrl+Shift+N»). Cadena vacía si no tiene atajo."""
    for name, accels, _label in effective(_current):
        if name != action or not accels:
            continue
        Gtk = _gtk()
        key, mods = Gtk.accelerator_parse(accels[0])
        if not key:
            return ""
        from gi.repository import Gdk
        parts = [text for flag, text in ((Gdk.ModifierType.CONTROL_MASK, "Ctrl"),
                                         (Gdk.ModifierType.SHIFT_MASK, "Shift"),
                                         (Gdk.ModifierType.MOD1_MASK, "Alt"),
                                         (Gdk.ModifierType.SUPER_MASK, "Super"))
                 if mods & flag]
        name_ = Gdk.keyval_name(Gdk.keyval_to_upper(key)) or ""
        return "+".join(parts + [name_ if len(name_) > 1 else name_.upper()])
    return ""


def tooltip(text: str, action: str) -> str:
    shown = accel_label(action)
    return f"{text}  ({shown})" if shown else text


def action_label(action: str) -> str:
    return _describe(action, _LABELS[action]) if action in _LABELS else action


# Sustituciones activas (las fija la aplicación) para las ayudas emergentes.
_current = {}


def set_current_overrides(overrides: dict) -> None:
    global _current
    _current = dict(overrides or {})
