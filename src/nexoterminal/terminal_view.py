# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Vista de una pestaña: Vte.Terminal real + sesión PTY + operaciones seguras."""

import enum
from dataclasses import dataclass, field

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gio, GLib, GObject, Gtk, Vte  # noqa: E402

from . import readiness, shell_integration  # noqa: E402
from .appearance import TerminalStyle, system_monospace_font  # noqa: E402,F401
from .session import TerminalSession, user_shell  # noqa: E402

# Banderas PCRE2 (VTE usa PCRE2 para las búsquedas)
PCRE2_CASELESS = 0x00000008
PCRE2_MULTILINE = 0x00000400
PCRE2_UCP = 0x00020000
PCRE2_UTF = 0x00080000
PCRE2_NO_UTF_CHECK = 0x40000000

# Mismos caracteres de palabra que GNOME Terminal (doble clic)
WORD_CHAR_EXCEPTIONS = "-#%&+,./:=?@_~"

CTRL_L = b"\x0c"
# «Limpiar pantalla»: espera máxima al redibujado de readline (un solo disparo)
# y filas en las que se busca el prompt redibujado (prompt de varias líneas o
# línea de órdenes larga).
CLEAR_WAIT_MS = 1500
CLEAR_MAX_PROMPT_ROWS = 8
ENTER = b"\r"

# Margen máximo para que el shell de una pestaña nueva muestre su prompt antes
# de ejecutar un acceso rápido (temporizador de un solo disparo).
READY_TIMEOUT_SECONDS = 15


def _pixel_font_options():
    """Opciones de cairo para una fuente pixelada: sin suavizado (bordes nítidos)
    y sin métricas fraccionarias. Solo se usan en el perfil «CMD clásico»."""
    try:
        import cairo
    except ImportError:          # python3-cairo (dependencia de python3-gi-cairo)
        return None
    options = cairo.FontOptions()
    options.set_antialias(cairo.ANTIALIAS_NONE)
    options.set_hint_style(cairo.HINT_STYLE_FULL)
    options.set_hint_metrics(cairo.HINT_METRICS_ON)
    return options


class ClearResult(enum.Enum):
    CLEARED = "cleared"
    SCROLLBACK_ONLY = "scrollback-only"   # proceso activo: pantalla intacta
    SKIPPED_BUSY = "skipped-busy"         # proceso activo: no se envió nada


@dataclass
class PromptState:
    """Lo que la integración con Bash ha comunicado sobre esta sesión."""
    active: bool = False            # se ha recibido al menos un aviso de prompt
    at_prompt: bool = False         # el shell muestra su prompt (no ejecuta nada)
    text: str = ""                  # texto visible de la última línea del prompt
    # Posición (columna, fila) en la que terminó de dibujarse el prompt. Sirve
    # cuando la salida anterior no acabó en salto de línea (``read -s``,
    # ``printf x``) y el prompt comparte fila con ella.
    anchor: tuple = None
    at_anchor: bool = False          # el cursor sigue justo tras el prompt
    aliases: list = field(default_factory=list)
    functions: list = field(default_factory=list)


class TerminalView(Gtk.ScrolledWindow):
    __gsignals__ = {
        "info-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),   # título / directorio
        "exited": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Integración con Bash (solo si está activa)
        "prompt-shown": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "command-started": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "history-entry": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "screen-cleared": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, style: TerminalStyle):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER,
                         vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.get_style_context().add_class("nexo-terminal-container")
        self.set_kinetic_scrolling(False)

        self.terminal = Vte.Terminal()
        self.terminal.get_style_context().add_class("nexo-terminal")
        self.add(self.terminal)

        self.session = TerminalSession(self.terminal)
        self.session.connect("exited", lambda _s, status: self.emit("exited", status))
        self._cwd = ""
        self._copy_on_select = False
        self._middle_click_paste = True
        self._pending_run = None        # (manejador, temporizador) de run_when_ready
        self.prompt = PromptState()
        self.channel = None
        self._session_ps1 = None        # PS1 enviado a Bash (None: el original)
        self.suggestions = None
        self.custom_title = None        # nombre puesto a mano por el usuario
        self.style = None

        self._configure()
        self.apply_style(style)

        self.terminal.connect("window-title-changed", self._on_info_changed)
        self.terminal.connect("current-directory-uri-changed", self._on_info_changed)
        self.terminal.connect("selection-changed", self._on_selection_changed)
        self.terminal.connect("button-press-event", self._on_button_press)
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, *_args) -> None:
        self._cancel_pending_clear()
        self._cancel_pending_run()
        self._release_integration()

    def _on_contents_for_prompt(self, _terminal) -> None:
        if self.prompt.anchor is None and self.prompt.at_prompt:
            self._locate_prompt()

    def _release_integration(self) -> None:
        if getattr(self, "_anchor_handler", 0):
            self.terminal.disconnect(self._anchor_handler)
            self._anchor_handler = 0
        if self.suggestions is not None:
            self.suggestions.destroy()
            self.suggestions = None
        if self.channel is not None:
            self.channel.close()
            self.channel = None

    def detach_scrolling(self) -> None:
        """Separa la terminal de la barra de desplazamiento del contenedor.

        Se llama al retirar la pestaña mientras su shell termina: lo que el
        shell escriba entonces desplaza el contenido, y el contenedor (ya sin
        ventana) intentaría mostrar su indicador superpuesto (Gtk-CRITICAL).
        Con un ajuste propio, VTE ya no avisa al contenedor.
        """
        self._cancel_pending_run()
        self._release_integration()
        self.terminal.set_vadjustment(Gtk.Adjustment())

    # -- configuración -------------------------------------------------
    def _configure(self) -> None:
        t = self.terminal
        t.set_scroll_on_keystroke(True)
        t.set_scroll_on_output(False)
        t.set_mouse_autohide(True)
        t.set_allow_hyperlink(True)
        t.set_word_char_exceptions(WORD_CHAR_EXCEPTIONS)

    def apply_style(self, style: TerminalStyle) -> None:
        """Aplica fuente, colores, cursor e historial sin reiniciar la sesión."""
        self.style = style
        t = self.terminal
        t.set_font(style.font)
        t.set_font_options(_pixel_font_options() if style.pixel_font else None)
        background = style.background.copy()
        # VTE pinta su fondo con el operador SOURCE (sustituye, no mezcla): la
        # opacidad se aplica aquí y la ventana usa la misma en el resto del área.
        background.alpha = style.opacity
        t.set_colors(style.foreground, background, style.palette)
        t.set_color_cursor(style.cursor)
        t.set_color_cursor_foreground(style.cursor_foreground)
        t.set_color_highlight(style.highlight)
        t.set_color_highlight_foreground(style.highlight_foreground)
        t.set_cursor_shape(style.cursor_shape)
        t.set_cursor_blink_mode(style.blink_mode)
        # Las fuentes pixeladas no tienen negrita: VTE la simularía dibujando
        # cada carácter dos veces (borroso). Como en la consola DOS, la negrita
        # se muestra con el color brillante y el mismo grosor.
        t.set_allow_bold(not style.pixel_font)
        t.set_bold_is_bright(style.bold_is_bright or style.pixel_font)
        t.set_audible_bell(style.audible_bell)
        if t.get_scrollback_lines() != style.scrollback_lines:
            t.set_scrollback_lines(style.scrollback_lines)

    def update_prompt(self, ps1) -> bool:
        """Prompt para el siguiente prompt de esta sesión (None: el original).
        Devuelve True si se envió (no se envía si no cambia)."""
        if self.channel is None or ps1 == self._session_ps1:
            return False
        if not self.channel.send_prompt(ps1):
            return False
        self._session_ps1 = ps1
        return True

    def can_refresh_prompt(self) -> bool:
        """¿Es seguro redibujar ya el prompt? Solo si Bash confirmó sus enlaces
        y está leyendo en su prompt **principal**, dibujado desde la columna 0:

        - línea vacía (READY, el prompt ocupa toda la fila), o
        - texto escrito tras el prompt (EDITING), si la línea lógica del cursor
          empieza exactamente por el prompt (las filas partidas por el ancho
          se admiten; un salto de línea real, no).

        Nunca con un programa, una orden interna, una contraseña, un prompt
        secundario (``>``), una búsqueda en el historial (Ctrl+R) o un pegado
        de varias líneas: entonces el prompt nuevo aparece en el siguiente."""
        p = self.prompt
        if self.channel is None or not self.channel.refresh_supported \
                or not p.active or not p.at_prompt or not p.text.strip():
            return False
        state = self.readiness()
        if state is readiness.State.READY:
            before, _after = self.cursor_line()
            return before.rstrip() == p.text.rstrip()
        if state is not readiness.State.EDITING:
            return False
        return self._logical_line_to_cursor().startswith(p.text.rstrip())

    def _logical_line_to_cursor(self, max_rows: int = 200) -> str:
        """Línea lógica del cursor hasta el cursor: VTE solo separa con «\\n»
        los saltos de línea reales (no las filas partidas por el ancho), así
        que un prompt secundario, un pegado de varias líneas o una búsqueda
        Ctrl+R no empiezan por el texto del prompt principal."""
        t = self.terminal
        col, row = t.get_cursor_position()
        start = max(0, row - max_rows)
        if col > 0:
            end_row, end_col = row, col - 1
        elif row > 0:
            end_row, end_col = row - 1, t.get_column_count() - 1
        else:
            return ""
        text = t.get_text_range_format(Vte.Format.TEXT, start, 0, end_row, end_col)[0] or ""
        return text.split("\n")[-1]

    def refresh_prompt(self) -> bool:
        """Redibuja el prompt en su sitio conservando lo escrito (ver
        ``can_refresh_prompt``). No ejecuta nada: Bash acepta una línea vacía."""
        if not self.can_refresh_prompt():
            return False
        self.terminal.feed_child(shell_integration.REFRESH_KEY)
        return True

    def set_clipboard_options(self, copy_on_select: bool, middle_click_paste: bool) -> None:
        self._copy_on_select = copy_on_select
        self._middle_click_paste = middle_click_paste

    def set_font_scale(self, scale: float) -> None:
        self.terminal.set_font_scale(scale)

    # -- sesión ----------------------------------------------------------
    def start(self, working_directory: str, integration: bool = True, ps1: str = None) -> None:
        """Inicia el shell. Con ``integration`` (y Bash como shell) se carga el
        archivo de integración propio de NexoTerminal; ``ps1``: prompt elegido."""
        self._cwd = working_directory
        shell = user_shell()
        if integration and shell_integration.is_bash(shell):
            try:
                self.channel = shell_integration.ShellChannel()
                env = {"NEXOTERMINAL_CHANNEL": self.channel.open()}
            except OSError:
                if self.channel is not None:
                    self.channel.close()
                self.channel = None
            else:
                if ps1:
                    env["NEXOTERMINAL_PS1"] = ps1
                self._session_ps1 = ps1 or None
                env["NEXOTERMINAL_PROMPT_FIFO"] = self.channel.prompt_path
                self.channel.connect("prompt", self._on_prompt)
                self.channel.connect("command-started", self._on_command_started)
                self.channel.connect("history-entry",
                                     lambda _c, entry: self.emit("history-entry", entry))
                self.channel.connect("names", self._on_names)
                self._anchor_handler = self.terminal.connect("contents-changed",
                                                             self._on_contents_for_prompt)
                self.session.spawn(working_directory, shell_integration.spawn_argv(shell), env)
                return
        self.session.spawn(working_directory)

    def _on_prompt(self, _channel, text) -> None:
        self.prompt.active = True
        self.prompt.at_prompt = True
        self.prompt.text = text
        self.prompt.anchor = None
        self._locate_prompt()
        self.emit("prompt-shown")
        if self.suggestions is not None:
            self.suggestions.refresh()

    def _locate_prompt(self, *_args) -> None:
        """Fija el ancla la primera vez que el prompt aparece completo en pantalla.

        Solo se acepta si el texto anterior al cursor termina exactamente en el
        prompt y no hay nada detrás: si el usuario ya escribió algo (escritura
        anticipada), no se fija y la sesión no se considera lista.
        """
        p = self.prompt
        if p.anchor is not None or not p.at_prompt or not p.text.strip():
            return
        before, after = self.cursor_line()
        if not after.strip() and before.rstrip().endswith(p.text.rstrip()):
            p.anchor = tuple(self.terminal.get_cursor_position())

    def _on_command_started(self, _channel) -> None:
        self.prompt.at_prompt = False
        self.prompt.anchor = None
        if self.suggestions is not None:
            self.suggestions.clear()
        self.emit("command-started")

    def _on_names(self, channel) -> None:
        self.prompt.aliases = channel.aliases
        self.prompt.functions = channel.functions

    def enable_suggestions(self, engine, settings) -> None:
        if self.suggestions is None and self.channel is not None:
            from .suggestions_ui import SuggestionController
            self.suggestions = SuggestionController(self, engine, settings)

    def busy_known(self):
        """True/False si la integración sabe si hay una orden en curso; None si no."""
        if not self.prompt.active or self.session.exited:
            return None
        return not self.prompt.at_prompt

    def current_directory(self) -> str:
        cwd = self.session.current_directory(self._cwd)
        if cwd:
            self._cwd = cwd
        return self._cwd

    def _on_info_changed(self, *_args) -> None:
        self.emit("info-changed")

    def _on_selection_changed(self, terminal) -> None:
        if self._copy_on_select and terminal.get_has_selection():
            terminal.copy_clipboard_format(Vte.Format.TEXT)

    def _on_button_press(self, _terminal, event) -> bool:
        # Pegado con el botón central desactivado: solo se intercepta cuando el
        # shell está en primer plano (los programas que usan el ratón lo reciben).
        if (event.button == 2 and not self._middle_click_paste
                and not self.session.is_busy()):
            return True
        return False

    # -- portapapeles ------------------------------------------------------
    def has_selection(self) -> bool:
        return self.terminal.get_has_selection()

    def copy(self) -> bool:
        if not self.terminal.get_has_selection():
            return False
        self.terminal.copy_clipboard_format(Vte.Format.TEXT)
        return True

    def paste(self) -> None:
        # VTE aplica "bracketed paste" si la aplicación lo solicita.
        self.terminal.paste_clipboard()

    # -- limpieza ------------------------------------------------------------
    def clear_screen(self) -> ClearResult:
        """Limpia la pantalla y el historial de desplazamiento, como ``clear``.

        Solo actúa si readline está leyendo la línea de órdenes (prompt del
        shell, sin programa en primer plano ni lectura de contraseña). Entonces
        envía Ctrl+L, que readline interpreta como ``clear-screen``: borra la
        pantalla y vuelve a dibujar el prompt y lo escrito, sin ejecutarlo.

        VTE no descarta la pantalla borrada: la desplaza al historial (por eso
        antes el contenido parecía «subir»). Cuando readline ha redibujado, se
        vacía también el historial de desplazamiento con la API de VTE. No se
        toca el historial de órdenes de Bash ni se reinicia la sesión.
        """
        if not self._readline_active():
            return ClearResult.SKIPPED_BUSY
        self._cancel_pending_clear()
        t = self.terminal
        self._clear_from_row = t.get_cursor_position()[1]
        self._clear_handler = t.connect("contents-changed", self._on_cleared_redraw)
        # Margen de un solo disparo: si readline no redibuja (p. ej. Ctrl+L
        # reasignado en ~/.inputrc), se deja de esperar sin tocar nada más.
        self._clear_timeout = GLib.timeout_add(CLEAR_WAIT_MS, self._on_clear_timeout)
        t.feed_child(CTRL_L)
        return ClearResult.CLEARED

    def _on_cleared_redraw(self, *_args) -> None:
        """Vacía el historial cuando readline ya ha borrado y redibujado.

        Al borrar, VTE baja la pantalla al historial: el cursor pasa a una fila
        (absoluta) posterior a la de antes. Además, el prompt debe estar ya
        dibujado de nuevo; así la salida de una orden posterior nunca se borra.
        (Las filas del ajuste de desplazamiento no sirven: VTE las renumera al
        vaciar el historial, mientras que las del cursor son absolutas.)
        """
        row = self.terminal.get_cursor_position()[1]
        if row <= self._clear_from_row or not self._prompt_drawn_near(row):
            return
        self._cancel_pending_clear()
        self._wipe_scrollback()
        self.emit("screen-cleared")

    def _prompt_drawn_near(self, row: int) -> bool:
        text = self.prompt.text.strip() if self.prompt.active else ""
        if not text:
            return True                      # sin integración: basta el borrado
        t = self.terminal
        cols = t.get_column_count()
        for r in range(row, max(row - CLEAR_MAX_PROMPT_ROWS, -1), -1):
            line = t.get_text_range_format(Vte.Format.TEXT, r, 0, r, cols)[0] or ""
            if line.lstrip().startswith(text):
                return True
        return False

    def _on_clear_timeout(self) -> bool:
        self._clear_timeout = 0
        self._cancel_pending_clear()
        return GLib.SOURCE_REMOVE

    def _cancel_pending_clear(self) -> bool:
        if getattr(self, "_clear_handler", 0):
            self.terminal.disconnect(self._clear_handler)
            self._clear_handler = 0
        if getattr(self, "_clear_timeout", 0):
            GLib.source_remove(self._clear_timeout)
            self._clear_timeout = 0
        return GLib.SOURCE_REMOVE

    def _readline_active(self) -> bool:
        """Ctrl+L solo se envía cuando readline lee la línea (prompt del shell).

        Si el propio shell ejecuta algo (``read -s``, un bucle, ``sleep``) no
        hay programa en primer plano, pero Ctrl+L llegaría a esa lectura:
        p. ej. formaría parte de una contraseña. (Auditoría de la Etapa 3.)
        """
        return self.readiness() in (readiness.State.READY, readiness.State.EDITING)

    def clear_scrollback(self) -> ClearResult:
        """Elimina solo el historial de desplazamiento; la pantalla no cambia.

        Funciona también con un programa activo (vim, ssh, sudo…): no se le
        envía nada y su pantalla no se toca.
        """
        self._wipe_scrollback()
        return ClearResult.CLEARED if self._readline_active() else ClearResult.SCROLLBACK_ONLY

    def _wipe_scrollback(self) -> None:
        lines = self.terminal.get_scrollback_lines()
        self.terminal.set_scrollback_lines(0)
        self.terminal.set_scrollback_lines(lines)

    # -- inserción de texto ------------------------------------------------
    def insert_text(self, text: str) -> None:
        """Escribe texto en la línea de comandos SIN pulsar Intro.

        La comprobación de proceso activo y la confirmación las hace la
        ventana antes de llamar a este método. Se usa el pegado protegido,
        como en el resto del programa (antes: ``feed_child``; corregido en la
        auditoría de la Etapa 3).
        """
        self.paste_command(text)

    # -- disponibilidad y comandos -------------------------------------------
    def cursor_line(self) -> tuple:
        """Texto de la fila del cursor antes y después de él."""
        t = self.terminal
        col, row = t.get_cursor_position()
        before = t.get_text_range_format(Vte.Format.TEXT, row, 0, row, col)[0] if col > 0 else ""
        after = t.get_text_range_format(Vte.Format.TEXT, row, col, row,
                                        t.get_column_count())[0]
        return before or "", after or ""

    def readiness(self) -> readiness.State:
        """Estado de la sesión para decidir si es seguro enviar un comando."""
        s = self.session
        pty = self.terminal.get_pty()
        if s.exited or s.pid <= 0 or pty is None:
            return readiness.State.UNKNOWN
        fd = pty.get_fd()
        lflag = readiness.tty_lflag(fd)
        before, after = self.cursor_line()
        prompt = self.prompt if self.prompt.active else None
        if prompt is not None:
            self._locate_prompt()
            prompt.at_anchor = (prompt.anchor is not None
                                and tuple(self.terminal.get_cursor_position()) == prompt.anchor)
        return readiness.classify(s.foreground_pgrp(), s.pid, lflag, before, after, prompt)

    def paste_command(self, text: str) -> None:
        """Inserta texto como un pegado: si el shell admite «bracketed paste»
        (Bash ≥ 5.1 por defecto) se inserta literalmente y nunca se ejecuta,
        aunque readline esté en modo vi de órdenes."""
        self.terminal.paste_text(text)

    def run_command(self, text: str) -> None:
        """Ejecuta: inserta el texto y pulsa Intro. Solo debe llamarse tras
        comprobar ``readiness() is State.READY``."""
        self.terminal.paste_text(text)
        self.terminal.feed_child(ENTER)

    def run_when_ready(self, text: str, on_result=None, execute: bool = True) -> None:
        """Ejecuta (o, con ``execute=False``, inserta) en cuanto el shell
        muestre un prompt con la línea vacía.

        Se reacciona a la señal ``contents-changed`` (sin sondeo) y un único
        temporizador cancela la espera. ``on_result(bool)`` informa del
        resultado; si el shell no queda listo, no se envía nada.
        """
        self._cancel_pending_run()

        def finish(ok):
            self._cancel_pending_run()
            if ok and execute:
                self.run_command(text)
            elif ok:
                self.paste_command(text)
            if on_result is not None:
                on_result(ok)

        def on_contents(_terminal):
            if self.readiness() is readiness.State.READY:
                finish(True)

        def on_timeout():
            self._pending_run = (self._pending_run[0], 0) if self._pending_run else None
            finish(False)
            return GLib.SOURCE_REMOVE

        handler = self.terminal.connect("contents-changed", on_contents)
        timer = GLib.timeout_add_seconds(READY_TIMEOUT_SECONDS, on_timeout)
        self._pending_run = (handler, timer)

    def _cancel_pending_run(self) -> None:
        if not self._pending_run:
            return
        handler, timer = self._pending_run
        self._pending_run = None
        if handler and self.terminal.handler_is_connected(handler):
            self.terminal.disconnect(handler)
        if timer:
            GLib.source_remove(timer)

    # -- guardar la salida ----------------------------------------------------
    def output_bytes(self) -> bytes:
        """Texto disponible (historial de desplazamiento + pantalla), sin colores."""
        stream = Gio.MemoryOutputStream.new_resizable()
        self.terminal.write_contents_sync(stream, Vte.WriteFlags.DEFAULT, None)
        stream.close(None)
        return bytes(stream.steal_as_bytes().get_data())

    def save_output(self, path: str) -> int:
        """Guarda la salida en ``path`` (0600, escritura atómica). Devuelve bytes."""
        data = self.output_bytes()
        from . import storage
        storage.write_bytes_atomic(path, data)
        return len(data)

    # -- búsqueda -------------------------------------------------------------
    def set_search(self, pattern: str, case_sensitive: bool, use_regex: bool):
        """Devuelve None si el patrón es válido o el mensaje de error."""
        if not pattern:
            self.terminal.search_set_regex(None, 0)
            return None
        source = pattern if use_regex else GLib.Regex.escape_string(pattern, -1)
        flags = PCRE2_MULTILINE | PCRE2_UTF | PCRE2_UCP | PCRE2_NO_UTF_CHECK
        if not case_sensitive:
            flags |= PCRE2_CASELESS
        try:
            regex = Vte.Regex.new_for_search(source, len(source.encode("utf-8")), flags)
        except GLib.Error as exc:
            self.terminal.search_set_regex(None, 0)
            return exc.message
        self.terminal.search_set_regex(regex, 0)
        self.terminal.search_set_wrap_around(True)
        return None

    def find_next(self) -> bool:
        return self.terminal.search_find_next()

    def find_previous(self) -> bool:
        return self.terminal.search_find_previous()

    def clear_search(self) -> None:
        self.terminal.search_set_regex(None, 0)
        self.terminal.unselect_all()

    def focus_terminal(self) -> None:
        self.terminal.grab_focus()
