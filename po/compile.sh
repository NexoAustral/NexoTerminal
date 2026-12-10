#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
#
# Compila cada po/<idioma>.po de po/LINGUAS en
# <DESTINO>/<idioma>/LC_MESSAGES/nexoterminal.mo (por omisión, locale/ en el
# código fuente, que usa bin/nexoterminal). msgfmt --check rechaza catálogos con
# errores de formato o marcadores ({name}) que no coinciden con el original.
#
# Uso: sh po/compile.sh [DESTINO]
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:-"$ROOT/locale"}
for lang in $(cat "$ROOT/po/LINGUAS"); do
    mkdir -p "$DEST/$lang/LC_MESSAGES"
    msgfmt --check --output-file="$DEST/$lang/LC_MESSAGES/nexoterminal.mo" "$ROOT/po/$lang.po"
done
