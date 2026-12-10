# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Sesión de shell real sobre un PTY de VTE.

Cada pestaña tiene su propia sesión: el shell del usuario se inicia como
shell interactivo (igual que GNOME Terminal), por lo que lee ``~/.bashrc``
sin modificarlo y hereda el entorno.
"""

import os
import re
import signal

import gi

gi.require_version("Vte", "2.91")
from gi.repository import Gio, GLib, GObject, Vte  # noqa: E402

from . import procinfo  # noqa: E402
from . import i18n  # noqa: E402
from .i18n import _  # noqa: E402

# Tiempo máximo que se espera a que el shell termine tras SIGHUP antes de
# forzar SIGKILL (solo ocurre si el shell ignora SIGHUP).
HANGUP_GRACE_SECONDS = 4

# Título estándar de Bash en Debian/Ubuntu/Mint: "usuario@equipo: \w"
_TITLE_DIR_RE = re.compile(r"^[^@\s]+@[^:\s]+: (.+)$")


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def logical_directory(physical: str, title: str, previous: str) -> str:
    """Devuelve la ruta lógica (con enlaces simbólicos, como ``$PWD``).

    ``/proc/PID/cwd`` siempre da la ruta física. Para mostrar la misma ruta
    que el prompt se usa, en este orden y SIEMPRE validado contra la ruta
    física: el directorio que Bash pone en el título, la ruta lógica
    anterior más el sufijo recorrido y, por último, la ruta física.
    """
    if not physical:
        return previous
    match = _TITLE_DIR_RE.match(title or "")
    if match:
        candidate = os.path.expanduser(match.group(1).strip())
        if os.path.isabs(candidate) and _same_file(candidate, physical):
            return candidate
    if previous:
        if _same_file(previous, physical):
            return previous
        real_prev = os.path.realpath(previous)
        if physical.startswith(real_prev.rstrip("/") + "/"):
            candidate = previous.rstrip("/") + physical[len(real_prev.rstrip("/")):]
            if _same_file(candidate, physical):
                return candidate
    return physical


def user_shell() -> str:
    shell = Vte.get_user_shell() or os.environ.get("SHELL") or "/bin/bash"
    return shell if os.access(shell, os.X_OK) else "/bin/sh"


class TerminalSession(GObject.Object):
    __gsignals__ = {
        # estado de salida del shell (o -1 si no se pudo iniciar)
        "exited": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    def __init__(self, terminal: Vte.Terminal):
        super().__init__()
        self.terminal = terminal
        self.pid = -1
        self.exited = False
        self._kill_timer = 0
        self._hangup_requested = False   # cierre pedido antes de que el shell arrancara
        terminal.connect("child-exited", self._on_child_exited)

    # -- ciclo de vida -------------------------------------------------
    def spawn(self, working_directory: str, argv: list = None, extra_env: dict = None) -> None:
        """Inicia el shell. ``argv``/``extra_env``: integración con Bash (opcional)."""
        if not working_directory or not os.path.isdir(working_directory):
            working_directory = os.path.expanduser("~")
        argv = argv or [user_shell()]
        # Entorno heredado, con el idioma original del sistema: el idioma de la
        # interfaz de NexoTerminal nunca llega a los programas de la terminal.
        # VTE combina, al llamar a spawn_async, el entorno de este proceso con
        # ``envv`` y no admite quitar variables desde ``envv``: durante la llamada
        # (hilo principal, síncrona) se restaura el LANGUAGE original y después
        # se vuelve al de la interfaz.
        env = i18n.child_environment()
        env.update(extra_env or {})
        envv = [f"{k}={v}" for k, v in env.items()]
        with i18n.original_language_environment():
            self.terminal.spawn_async(
                Vte.PtyFlags.DEFAULT,
                working_directory,
                argv,
                envv,
                GLib.SpawnFlags.DEFAULT,
                None, None,                 # sin child_setup
                -1,                         # sin límite de tiempo
                None,                       # no cancelable
                self._on_spawned,
                None,
            )

    def _on_spawned(self, _terminal, pid, error, *_user_data):
        if error is not None or pid <= 0:
            msg = error.message if error is not None else _("invalid PID")
            self.terminal.feed(("\r\n" + _("NexoTerminal: could not start the shell: {error}").format(error=msg)
                                + "\r\n").encode())
            self.exited = True
            self.emit("exited", -1)
            return
        self.pid = pid
        if self._hangup_requested:
            # La pestaña se cerró mientras el shell arrancaba: se cuelga ya,
            # para no dejar un shell huérfano en una terminal invisible.
            self.hangup()

    def _on_child_exited(self, _terminal, status):
        if self._kill_timer:
            GLib.source_remove(self._kill_timer)
            self._kill_timer = 0
        self.exited = True
        self.emit("exited", status)

    def hangup(self) -> None:
        """Cierra la sesión como lo haría el cierre de una terminal: SIGHUP.

        Bash reenvía SIGHUP a sus trabajos antes de salir, de modo que no
        quedan procesos huérfanos (salvo los lanzados con nohup/disown, que
        el usuario ha desvinculado a propósito). VTE recoge el proceso y
        emite ``child-exited``; si el shell ignorara SIGHUP, se fuerza la
        terminación pasado un margen.
        """
        if self.exited:
            return
        if self.pid <= 0:
            self._hangup_requested = True     # se completa en _on_spawned
            return
        targets = [self.pid]
        fg = self.foreground_pgrp()
        if fg > 0 and fg != self.pid:
            targets.append(-fg)        # trabajo en primer plano (vim, ssh…)
        for target in targets:
            try:
                os.kill(target, signal.SIGHUP)
            except (ProcessLookupError, PermissionError):
                pass
        if not self._kill_timer:
            self._kill_timer = GLib.timeout_add_seconds(HANGUP_GRACE_SECONDS, self._force_kill)

    def _force_kill(self):
        self._kill_timer = 0
        if not self.exited and self.pid > 0:
            for target in (-self.pid, self.pid):
                try:
                    os.kill(target, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
        return GLib.SOURCE_REMOVE

    # -- estado ----------------------------------------------------------
    def foreground_pgrp(self) -> int:
        pty = self.terminal.get_pty()
        if pty is None:
            return -1
        return procinfo.foreground_pgrp(pty.get_fd())

    def is_busy(self) -> bool:
        """True si hay un programa en primer plano distinto del shell.

        Es la condición para no enviar nunca teclas ni comandos sin
        confirmación (vim, htop, ssh, sudo, Claude Code, etc.).
        """
        if self.exited or self.pid <= 0:
            return False
        fg = self.foreground_pgrp()
        return fg > 0 and fg != self.pid

    def foreground_name(self) -> str:
        fg = self.foreground_pgrp()
        return procinfo.process_name(fg) if fg > 0 else ""

    def current_directory(self, previous: str = "") -> str:
        # 1) OSC 7 (si el shell lo emite, p. ej. con vte.sh): ruta exacta.
        uri = self.terminal.get_current_directory_uri()
        if uri:
            path = Gio.File.new_for_uri(uri).get_path()
            if path:
                return path
        # 2) /proc/PID/cwd del shell, convertido a ruta lógica si procede.
        if self.pid <= 0:
            return previous
        physical = procinfo.process_cwd(self.pid)
        return logical_directory(physical, self.terminal.get_window_title() or "", previous)
