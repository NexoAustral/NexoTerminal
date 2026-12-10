#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
#
# Ejecuta NexoTerminal desde el código fuente con una configuración de prueba
# aislada, para validar los cambios antes de empaquetar.
#
#   sh tests/probar-desde-fuente.sh            abrir (la configuración se conserva
#                                              entre aperturas: sirve para probar
#                                              la persistencia)
#   sh tests/probar-desde-fuente.sh --limpiar  borrar la configuración de prueba
#
# - No lee ni modifica la configuración real (~/.config/nexoterminal,
#   ~/.local/state/nexoterminal). Todo va a un directorio propio (0700).
# - Bash lee ~/.bashrc como siempre (no se modifica). El historial de estas
#   sesiones va a un archivo temporal, no a ~/.bash_history.
# - Proceso independiente (--separate): no se mezcla con la versión instalada
#   aunque esté abierta.
# - Los programas lanzados desde estas pestañas heredan XDG_CONFIG_HOME y
#   XDG_STATE_HOME de prueba.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DIR="${TMPDIR:-/tmp}/nexoterminal-prueba-$(id -u)"

if [ "${1:-}" = "--limpiar" ]; then
    rm -rf -- "$DIR"
    echo "Configuración de prueba eliminada: $DIR"
    exit 0
fi

mkdir -p "$DIR"
chmod 700 "$DIR"
if [ -L "$DIR" ] || [ ! -O "$DIR" ]; then
    echo "$DIR no es un directorio propio; se cancela." >&2
    exit 1
fi
mkdir -p "$DIR/config" "$DIR/state"

# Catálogos de traducción (locale/, fuera del control de versiones): se
# compilan desde po/ si msgfmt está disponible; sin ellos la interfaz queda
# en inglés.
if command -v msgfmt >/dev/null 2>&1; then
    sh "$ROOT/po/compile.sh" "$ROOT/locale" >/dev/null
else
    echo "Aviso: falta msgfmt (paquete gettext); la interfaz se mostrará en inglés." >&2
fi

echo "NexoTerminal $(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$ROOT/src/nexoterminal/__init__.py") desde el código fuente"
echo "Configuración de prueba: $DIR"
exec env XDG_CONFIG_HOME="$DIR/config" XDG_STATE_HOME="$DIR/state" \
    HISTFILE="$DIR/bash_history" \
    python3 "$ROOT/bin/nexoterminal" --separate "$@"
