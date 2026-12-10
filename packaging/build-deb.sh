#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
#
# Genera dist/nexoterminal_<versión>_all.deb de forma reproducible:
# lista explícita de archivos (nada de respaldos, pruebas, cachés ni datos
# personales), fechas fijas (SOURCE_DATE_EPOCH), dueño root:root y permisos
# normalizados. No necesita privilegios ni instala nada.
#
# Necesita dpkg-deb y msgfmt (GNU gettext) para compilar las traducciones.
#
# Uso: sh packaging/build-deb.sh [DIRECTORIO_DE_SALIDA]
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-"$ROOT/dist"}
PY_VERSION=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ROOT/src/nexoterminal/__init__.py")
# 0.3.0-beta.1 → 0.3.0~beta.1 (en Debian «~» ordena antes que la versión final)
DEB_VERSION=$(printf '%s' "$PY_VERSION" | sed 's/-/~/')
CHANGELOG_VERSION=$(sed -n '1s/^nexoterminal (\([^)]*\)).*/\1/p' "$ROOT/packaging/debian/changelog")
[ "$DEB_VERSION" = "$CHANGELOG_VERSION" ] || {
    echo "La versión de __init__.py ($DEB_VERSION) no coincide con debian/changelog ($CHANGELOG_VERSION)" >&2
    exit 1
}
# Fecha reproducible: la de la entrada de debian/changelog.
SOURCE_DATE_EPOCH=$(date -d "$(sed -n 's/^ -- .*>  //p' "$ROOT/packaging/debian/changelog" | head -1)" +%s)
export SOURCE_DATE_EPOCH

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT INT TERM
PKG="$STAGE/pkg"
SHARE="$PKG/usr/share/nexoterminal"

install_file() {   # modo origen destino
    mkdir -p "$(dirname "$3")"
    cp "$2" "$3"
    chmod "$1" "$3"
}

# --- programa ---------------------------------------------------------------
for f in "$ROOT"/src/nexoterminal/*.py; do
    install_file 644 "$f" "$SHARE/src/nexoterminal/$(basename "$f")"
done
install_file 755 "$ROOT/bin/nexoterminal" "$SHARE/bin/nexoterminal"
for f in "$ROOT"/assets/icons/*.svg; do
    install_file 644 "$f" "$SHARE/assets/icons/$(basename "$f")"
done
for f in "$ROOT"/assets/themes/*.json "$ROOT"/assets/themes/*.css; do
    install_file 644 "$f" "$SHARE/assets/themes/$(basename "$f")"
done
install_file 644 "$ROOT/assets/shell/nexoterminal.bash" "$SHARE/assets/shell/nexoterminal.bash"
# Fuente del perfil «CMD clásico» (CC BY-SA 4.0, VileR; ver PROCEDENCIA.md): solo
# estos archivos, nunca el paquete completo descargado. No va a /usr/share/fonts:
# NexoTerminal la registra solo para su propio proceso.
for f in PxPlus_IBM_EGA_8x14.ttf LICENSE.TXT README.TXT PROCEDENCIA.md; do
    install_file 644 "$ROOT/assets/fonts/pxplus-ibm-ega-8x14/$f" \
        "$SHARE/assets/fonts/pxplus-ibm-ega-8x14/$f"
done
install_file 644 "$ROOT/config/defaults.json" "$SHARE/config/defaults.json"
# Texto completo de la GPL para la ventana «Acerca de» (botón «Licencia»).
install_file 644 "$ROOT/LICENSE" "$SHARE/LICENSE"
# Traducciones: se compilan siempre desde po/ (nunca se copia un locale/ local),
# una por idioma de po/LINGUAS. El inglés es el original y no lleva catálogo.
sh "$ROOT/po/compile.sh" "$SHARE/locale"
find "$SHARE/locale" -type f -exec chmod 644 {} +
mkdir -p "$PKG/usr/bin"
ln -s ../share/nexoterminal/bin/nexoterminal "$PKG/usr/bin/nexoterminal"

# --- integración con el escritorio -----------------------------------------
install_file 644 "$ROOT/packaging/applications/tech.nexoaustral.NexoTerminal.desktop" \
    "$PKG/usr/share/applications/tech.nexoaustral.NexoTerminal.desktop"
install_file 644 "$ROOT/packaging/icons/hicolor/scalable/apps/tech.nexoaustral.NexoTerminal.svg" \
    "$PKG/usr/share/icons/hicolor/scalable/apps/tech.nexoaustral.NexoTerminal.svg"
install_file 644 "$ROOT/packaging/metainfo/tech.nexoaustral.NexoTerminal.metainfo.xml" \
    "$PKG/usr/share/metainfo/tech.nexoaustral.NexoTerminal.metainfo.xml"
for f in "$ROOT"/packaging/nemo/actions/*.nemo_action; do
    install_file 644 "$f" "$PKG/usr/share/nemo/actions/$(basename "$f")"
done

# --- documentación y licencia ----------------------------------------------
DOC="$PKG/usr/share/doc/nexoterminal"
install_file 644 "$ROOT/packaging/debian/copyright" "$DOC/copyright"
install_file 644 "$ROOT/README.md" "$DOC/README.md"
install_file 644 "$ROOT/README.es.md" "$DOC/README.es.md"
install_file 644 "$ROOT/CREDITS.md" "$DOC/CREDITS.md"
# Licencias completas y avisos (1.0.0): GPL-3.0 del programa y CC BY-SA 4.0 de la fuente.
install_file 644 "$ROOT/LICENSE" "$DOC/LICENSE"
install_file 644 "$ROOT/NOTICE.md" "$DOC/NOTICE.md"
install_file 644 "$ROOT/THIRD_PARTY_LICENSES.md" "$DOC/THIRD_PARTY_LICENSES.md"
install_file 644 "$ROOT/CHANGELOG.md" "$DOC/CHANGELOG.md"
gzip -9n "$DOC/CHANGELOG.md"
install_file 644 "$ROOT/packaging/debian/changelog" "$DOC/changelog.Debian"
gzip -9n "$DOC/changelog.Debian"
install_file 644 "$ROOT/packaging/man/nexoterminal.1" "$PKG/usr/share/man/man1/nexoterminal.1"
gzip -9n "$PKG/usr/share/man/man1/nexoterminal.1"

# --- control ----------------------------------------------------------------
mkdir -p "$PKG/DEBIAN"
install_file 755 "$ROOT/packaging/debian/postinst" "$PKG/DEBIAN/postinst"
install_file 755 "$ROOT/packaging/debian/prerm" "$PKG/DEBIAN/prerm"
SIZE=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
sed -e "s/@VERSION@/$DEB_VERSION/" -e "s/@SIZE@/$SIZE/" \
    "$ROOT/packaging/debian/control.in" > "$PKG/DEBIAN/control"
(cd "$PKG" && find usr -type f | LC_ALL=C sort | xargs md5sum) > "$PKG/DEBIAN/md5sums"
chmod 644 "$PKG/DEBIAN/control" "$PKG/DEBIAN/md5sums"

# Permisos y fechas normalizados (umask y relojes distintos dan el mismo paquete).
find "$PKG" -type d -exec chmod 755 {} +
find "$PKG" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +

mkdir -p "$OUT"
DEB="$OUT/nexoterminal_${DEB_VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$DEB" >/dev/null
(cd "$OUT" && sha256sum "$(basename "$DEB")" > "$(basename "$DEB").sha256")
echo "$DEB"
cat "$DEB.sha256"
