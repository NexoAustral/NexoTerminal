# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
# NexoTerminal — integración con Bash (solo para las sesiones de NexoTerminal).
#
# NexoTerminal inicia Bash con «bash --rcfile ESTE_ARCHIVO -i». Bash sigue
# leyendo /etc/bash.bashrc; a continuación este archivo lee el ~/.bashrc del
# usuario exactamente como lo haría Bash (sin modificarlo) y después añade:
#
#   1. Un aviso por cada prompt (PROMPT_COMMAND) con el texto visible de su
#      última línea, la última entrada del historial de Bash (respeta
#      HISTCONTROL, HISTIGNORE y HISTFILE: lo que Bash no guarda no se envía)
#      y los nombres de alias y funciones.
#   2. Un aviso al empezar a ejecutar cada orden (PS0).
#   3. El prompt personalizado elegido en Preferencias, si lo hay. Llega al
#      abrir la sesión (NEXOTERMINAL_PS1) y, si se cambia después, por una
#      segunda FIFO privada que se lee antes de cada prompt (sin bloquear, solo
#      con órdenes internas): «S<PS1>» lo asigna y «O» vuelve al prompt original.
#   4. Redibujar el prompt al instante tras un cambio de Preferencias. Solo con
#      Bash esperando en su prompt principal (NexoTerminal lo comprueba antes),
#      NexoTerminal envía la secuencia privada \e[99000~, enlazada aquí a una
#      macro de readline: guarda la línea a medio escribir y la posición del
#      cursor, acepta una línea VACÍA (no se ejecuta nada ni entra en el
#      historial), muestra el prompt nuevo en el sitio del anterior y restaura
#      la línea tal cual. Si los enlaces no se pueden crear, se avisa con «R0»
#      y NexoTerminal no envía nunca la secuencia.
#
# Los avisos se escriben en una FIFO privada (directorio 0700 en
# $XDG_RUNTIME_DIR) que NexoTerminal lee sin sondeo. No se registran
# pulsaciones ni se envía nada a la red. Nada de este archivo ejecuta texto
# recibido de NexoTerminal: el prompt llega como dato y se asigna, no se evalúa.
# Coste: ninguna orden externa ni subproceso por prompt; un subproceso por orden
# ejecutada (la sustitución de PS0).

# --- 1. Configuración normal del usuario -------------------------------------
if [[ -f ~/.bashrc ]]; then
    . ~/.bashrc
fi

# --- 2. Integración (solo shells interactivos lanzados por NexoTerminal) ------
if [[ $- == *i* && -n ${NEXOTERMINAL_CHANNEL:-} && -p $NEXOTERMINAL_CHANNEL ]]; then
    __nexo_chan=$NEXOTERMINAL_CHANNEL
    __nexo_ps1=${NEXOTERMINAL_PS1:-}
    __nexo_prompt_in=${NEXOTERMINAL_PROMPT_FIFO:-}
    __nexo_orig_ps1=$PS1                  # el prompt del usuario (~/.bashrc)
    unset NEXOTERMINAL_CHANNEL NEXOTERMINAL_PS1 NEXOTERMINAL_PROMPT_FIFO

    # Cambios de prompt hechos en Preferencias con la sesión ya abierta.
    # «<>» abre la FIFO sin bloquear aunque NexoTerminal haya terminado;
    # «read -t 0» solo comprueba si hay datos. El texto se asigna, nunca se
    # evalúa, y se descarta si contuviera una sustitución de órdenes.
    __nexo_prompt_update() {
        [[ -n $__nexo_prompt_in && -p $__nexo_prompt_in ]] || return 0
        local __nexo_fd __nexo_msg
        { exec {__nexo_fd}<>"$__nexo_prompt_in"; } 2>/dev/null || return 0
        while read -r -t 0 -u "$__nexo_fd"; do
            IFS= read -r -u "$__nexo_fd" __nexo_msg || break
            case $__nexo_msg in
                *'$('* | *'`'*) ;;
                O) __nexo_ps1=
                   PS1=$__nexo_orig_ps1 ;;
                S?*) __nexo_ps1=${__nexo_msg#S} ;;
            esac
        done
        exec {__nexo_fd}<&-
    }

    # Filas de pantalla que ocupa el prompt visible (sin zonas invisibles
    # \[ \]). Se cuenta por defecto (un carácter ancho cuenta como uno): en la
    # duda se deja una línea de más, nunca se borra salida del usuario. Con
    # secuencias de escape sin marcar no se borra nada.
    __nexo_prompt_rows() {
        # Se recorre carácter a carácter por su código: Bash usa \001
        # internamente en los patrones, así que no se compara con patrones.
        local __nexo_t=${PS1@P} __nexo_i __nexo_c __nexo_code __nexo_hidden=0
        local __nexo_len=0 __nexo_rows=0 __nexo_cols=${COLUMNS:-0}
        __nexo_erase_rows=0
        (( __nexo_cols > 0 )) || return 0
        for (( __nexo_i = 0; __nexo_i < ${#__nexo_t}; __nexo_i++ )); do
            __nexo_c=${__nexo_t:__nexo_i:1}
            printf -v __nexo_code '%d' "'$__nexo_c"
            if (( __nexo_code == 1 )); then
                __nexo_hidden=1
            elif (( __nexo_code == 2 )); then
                __nexo_hidden=0
            elif (( __nexo_hidden )); then
                :
            elif (( __nexo_code == 13 )) && [[ ${__nexo_t:__nexo_i+1:1} == $'\n' ]]; then
                :                 # readline expande «\n» del prompt como «\r\n»
            elif (( __nexo_code == 10 )); then
                (( __nexo_rows += __nexo_len > 0 ? (__nexo_len + __nexo_cols - 1) / __nexo_cols : 1 ))
                __nexo_len=0
            elif (( __nexo_code < 32 || __nexo_code == 127 )); then
                return 0          # escape o control sin marcar: no se borra nada
            else
                (( __nexo_len++ ))
            fi
        done
        (( __nexo_rows += __nexo_len > 0 ? (__nexo_len + __nexo_cols - 1) / __nexo_cols : 1 ))
        __nexo_erase_rows=$__nexo_rows
    }

    __nexo_refresh_save() {
        __nexo_saved_line=$READLINE_LINE
        __nexo_saved_point=$READLINE_POINT
        READLINE_LINE=
        READLINE_POINT=0
        __nexo_prompt_rows
        __nexo_refreshing=1
    }

    __nexo_refresh_restore() {
        if [[ -n ${__nexo_refreshing:-} ]]; then
            READLINE_LINE=$__nexo_saved_line
            READLINE_POINT=$__nexo_saved_point
        fi
        __nexo_refreshing=
        __nexo_saved_line=
    }

    __nexo_refresh_ok=1
    for __nexo_km in emacs vi-insert vi-command; do
        bind -m "$__nexo_km" -x '"\e[99001~": __nexo_refresh_save' 2>/dev/null &&
        bind -m "$__nexo_km" -x '"\e[99002~": __nexo_refresh_restore' 2>/dev/null &&
        bind -m "$__nexo_km" '"\e[99003~": accept-line' 2>/dev/null &&
        bind -m "$__nexo_km" '"\e[99000~": "\e[99001~\e[99003~\e[99002~"' 2>/dev/null ||
            __nexo_refresh_ok=0
    done
    unset __nexo_km
    __nexo_refresh_sent=

    __nexo_prompt() {
        local __nexo_status=$?
        [[ -p $__nexo_chan ]] || return $__nexo_status
        __nexo_prompt_update
        if [[ -n $__nexo_ps1 ]]; then
            PS1=$__nexo_ps1
        fi
        if [[ -n ${__nexo_refreshing:-} ]] && (( ${__nexo_erase_rows:-0} > 0 )); then
            # Se sube a la primera fila del prompt anterior y se borra hasta el
            # final: el prompt nuevo ocupa su lugar.
            printf '\e[%dA\r\e[J' "$__nexo_erase_rows"
        fi
        __nexo_erase_rows=0
        local __nexo_line=${PS1@P}
        __nexo_line=${__nexo_line##*$'\n'}
        {
            if [[ -z $__nexo_refresh_sent ]]; then
                printf 'R\x1f%s\x1e' "$__nexo_refresh_ok"
                __nexo_refresh_sent=1
            fi
            printf 'P\x1f%s\x1e' "$__nexo_line"
            # Última entrada (con su número: NexoTerminal descarta repetidas).
            printf 'H\x1f'; HISTTIMEFORMAT= builtin history 1 2>/dev/null; printf '\x1e'
            printf 'A\x1f'; compgen -a 2>/dev/null; printf '\x1e'
            printf 'F\x1f'; compgen -A function -X '_*' 2>/dev/null; printf '\x1e'
        } >"$__nexo_chan" 2>/dev/null
        return $__nexo_status
    }

    __nexo_preexec() {
        [[ -p $__nexo_chan ]] && printf 'C\x1e' >"$__nexo_chan" 2>/dev/null
    }

    if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == "declare -a"* ]]; then
        PROMPT_COMMAND+=(__nexo_prompt)
    elif [[ -n ${PROMPT_COMMAND:-} ]]; then
        PROMPT_COMMAND=("$PROMPT_COMMAND" __nexo_prompt)
    else
        PROMPT_COMMAND=(__nexo_prompt)
    fi
    PS0=${PS0:-}'$(__nexo_preexec)'
fi
