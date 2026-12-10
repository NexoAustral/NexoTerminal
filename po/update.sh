#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
#
# Regenera po/nexoterminal.pot desde el código (textos originales en inglés) y
# actualiza cada po/<idioma>.po de po/LINGUAS con msgmerge. Herramienta de
# desarrollo: necesita GNU gettext (xgettext, msgmerge); no se instala.
#
# Uso: sh po/update.sh
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
VERSION=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ROOT/src/nexoterminal/__init__.py")
cd "$ROOT"
# Orden fijo de archivos y sin fecha variable: la plantilla es reproducible.
xgettext --language=Python --from-code=UTF-8 --sort-by-file \
    --keyword=_ --keyword=N_ --keyword=NC_:1c,2 \
    --keyword=ngettext:1,2 --keyword=pgettext:1c,2 \
    --add-comments=TRANSLATORS: \
    --package-name=NexoTerminal --package-version="$VERSION" \
    --copyright-holder=NexoAustral \
    --msgid-bugs-address=contacto@nexoaustral.tech \
    -o po/nexoterminal.pot $(LC_ALL=C ls src/nexoterminal/*.py)
sed -i 's/^"POT-Creation-Date: .*\\n"$/"POT-Creation-Date: 2026-12-09 00:00-0300\\n"/' po/nexoterminal.pot
for lang in $(cat po/LINGUAS); do
    msgmerge --quiet --update --backup=none --no-fuzzy-matching --sort-by-file \
        "po/$lang.po" po/nexoterminal.pot
done
echo "po/nexoterminal.pot: $(grep -c '^msgid ' po/nexoterminal.pot) entradas (incluida la cabecera)"
