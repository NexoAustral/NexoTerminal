# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""¿Está la sesión preparada para recibir un comando?

Que el grupo en primer plano del PTY sea el shell **no basta**: Bash también
está en primer plano mientras ejecuta funciones o bucles propios, mientras la
orden interna ``read`` espera datos (por ejemplo, ``read -s`` pidiendo una
contraseña) o en un prompt secundario (comillas o here-doc sin cerrar).

Se combinan tres indicios, todos leídos bajo demanda (sin sondeo):

1. Grupo de procesos en primer plano (``tcgetpgrp``): otro programa ⇒ PROGRAM.
2. Modo de la línea del PTY (``tcgetattr``, que en Linux sobre el maestro
   devuelve la configuración del esclavo):
   - modo canónico sin eco ⇒ se está pidiendo una contraseña (PASSWORD);
   - modo canónico con el shell en primer plano ⇒ Bash no está editando con
     readline: ejecuta algo interno o lee datos (SHELL_BUSY);
   - readline activo ⇒ modo no canónico y sin eco del controlador.
3. La línea del cursor en pantalla: si contiene texto tras el prompt, es un
   prompt secundario (``>``) o no termina como un prompt reconocible, se
   considera que hay una edición en curso (EDITING).

READY solo se concede con los tres indicios favorables. Ante la duda, no se
ejecuta: se bloquea o se propone una pestaña independiente.

Etapa 2.1 — con la integración de Bash activa (avisos P/C del propio shell),
el tercer indicio deja de depender de la forma del prompt: la línea está vacía
solo si la fila del cursor es exactamente el prompt que Bash acaba de mostrar.
Los dos primeros indicios (TTY y primer plano) se siguen exigiendo siempre: el
texto visible por sí solo nunca basta.
"""

import enum
import re
import termios
from .i18n import N_


class State(enum.Enum):
    READY = "ready"              # readline espera con la línea vacía
    EDITING = "editing"          # readline activo con texto escrito o prompt secundario
    SHELL_BUSY = "shell-busy"    # el shell ejecuta algo interno o lee datos
    PASSWORD = "password"        # entrada sin eco en modo canónico
    PROGRAM = "program"          # otro programa en primer plano (vim, ssh, sudo…)
    UNKNOWN = "unknown"          # sin shell, sin PTY o información insuficiente


DESCRIPTIONS = {
    State.READY: N_("The shell is waiting for a command."),
    State.EDITING: N_("There is text on the command line or an unfinished command."),
    State.SHELL_BUSY: N_("The shell is running a command or waiting for input."),
    State.PASSWORD: N_("A password is being requested."),
    State.PROGRAM: N_("A program is running in the foreground."),
    State.UNKNOWN: N_("The session state cannot be checked."),
}

# Final típico de un prompt primario. "$ # % >" también aparecen en órdenes
# escritas ("echo $", "ls >"), así que exigen un carácter visible delante
# ("usuario@equipo:~$"); "❯ ➜ » λ ›" no se escriben en órdenes y se aceptan
# tras un espacio ("~/proyectos ❯").
_PROMPT_END = re.compile(r"(?:(?:^|\S)[$#%>]|[❯➜»λ›])$")
_SECONDARY = re.compile(r"^\s*>$")
# Petición de contraseña visible antes del cursor. Algunos programas (sudo
# 1.9 con su propio editor de línea, gpg, pinentry-tty) leen la contraseña en
# modo raw sin eco, indistinguible de vim por el TTY. Con eco desactivado y
# este texto, se trata como contraseña: nunca se envía nada. (Etapa 3.)
_PASSWORD_PROMPT = re.compile(
    r"(?i)(contrase[ñn]a|password|passphrase|frase de paso|clave|\bpin\b)[^\n]{0,40}:\s*$")


def tty_lflag(fd: int):
    try:
        return termios.tcgetattr(fd)[3]
    except (termios.error, OSError, ValueError):
        return None


def classify(fg_pgrp: int, shell_pid: int, lflag, before: str, after: str,
             prompt=None) -> State:
    """Lógica pura (probada en las unitarias).

    ``before``/``after``: texto de la fila del cursor antes y después de él
    (VTE ya elimina los espacios finales). ``prompt``: estado comunicado por
    la integración con Bash (atributos ``at_prompt`` y ``text``) o None.
    """
    if shell_pid <= 0 or lflag is None or fg_pgrp <= 0:
        return State.UNKNOWN
    canonical = bool(lflag & termios.ICANON)
    echo = bool(lflag & termios.ECHO)
    if canonical and not echo:
        return State.PASSWORD
    if fg_pgrp != shell_pid and not echo and _PASSWORD_PROMPT.search(before or ""):
        return State.PASSWORD
    if fg_pgrp != shell_pid:
        return State.PROGRAM
    if canonical:
        return State.SHELL_BUSY
    if prompt is not None:
        if not prompt.at_prompt:
            return State.SHELL_BUSY          # el shell está ejecutando una orden
        if (after or "").strip():
            return State.EDITING
        if (before or "").rstrip() == prompt.text.rstrip():
            return State.READY
        if getattr(prompt, "at_anchor", False):
            return State.READY               # prompt tras una salida sin salto de línea
        return State.EDITING                 # texto escrito, prompt secundario…
    before = (before or "").rstrip()
    if (after or "").strip():
        return State.EDITING
    if not before or _SECONDARY.match(before):
        return State.EDITING
    if _PROMPT_END.search(before):
        return State.READY
    return State.EDITING


# -- políticas -------------------------------------------------------------
ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"


def insert_policy(state: State) -> str:
    """Insertar texto sin Intro."""
    if state in (State.READY, State.EDITING):
        return ALLOW
    if state in (State.PROGRAM, State.SHELL_BUSY):
        return CONFIRM           # acción explícita del usuario (diálogo)
    return BLOCK                 # contraseña o estado desconocido: nunca


def run_policy(state: State) -> str:
    """Ejecutar (texto + Intro): solo con el shell esperando y la línea vacía."""
    return ALLOW if state is State.READY else BLOCK
