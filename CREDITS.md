# Créditos y licencias / Credits and licenses

**NexoTerminal**:
- Copyright © 2026 **NexoAustral** (<https://nexoaustral.tech>, <https://github.com/NexoAustral>).
- Licencia: **GNU General Public License v3.0 only** (`SPDX-License-Identifier: GPL-3.0-only`), texto completo en [LICENSE](LICENSE). La fuente incluida tiene su propia licencia (CC BY-SA 4.0, §2).
- Aprobada por el titular el 2026-12-08.

Todo el código Python, el script de integración con Bash, los temas, las paletas, los iconos
SVG y los archivos de empaquetado de este repositorio son **obra propia de NexoAustral** y se
distribuyen bajo esa licencia. **Excepción:** `assets/fonts/pxplus-ibm-ega-8x14/` (obra de
VileR, CC BY-SA 4.0), que NexoAustral no se atribuye.

## 1. Auditoría de componentes de terceros (Etapa 3, 2026-12-08)

Versiones verificadas en Linux Mint 22.3 (base Ubuntu 24.04). Las licencias proceden de
`/usr/share/doc/<paquete>/copyright` de cada paquete instalado.

| Componente | Versión verificada | Fuente oficial | Licencia | Tipo de uso | Obligaciones para NexoTerminal | ¿Compatible con GPL-3.0-only? |
|---|---|---|---|---|---|---|
| Python | 3.12.3 | python.org | PSF-2.0 | Dependencia del sistema (intérprete) | Ninguna: no se redistribuye | Sí |
| GTK 3 | 3.24.41 | gtk.org | LGPL-2.1-or-later | Dependencia del sistema (biblioteca dinámica vía GObject Introspection) | Ninguna: no se redistribuye ni modifica | Sí |
| VTE | 0.76.0 | gitlab.gnome.org/GNOME/vte | LGPL-3.0-or-later (partes GPL-3.0-or-later) | Dependencia del sistema (biblioteca dinámica) | Ninguna: no se redistribuye ni modifica | Sí |
| PyGObject | 3.48.2 | pygobject.gnome.org | LGPL-2.1-or-later | Dependencia del sistema (enlace Python) | Ninguna | Sí |
| GLib / Gio | 2.80.0 | gitlab.gnome.org/GNOME/glib | LGPL-2.1-or-later | Dependencia del sistema | Ninguna | Sí |
| Pango / PangoCairo | 1.52.1 | pango.org | LGPL-2.0-or-later | Dependencia del sistema | Ninguna | Sí |
| cairo | 1.18.0 | cairographics.org | LGPL-2.1 o MPL-1.1 | Dependencia del sistema | Ninguna | Sí |
| Bash | 5.2.21 | gnu.org/software/bash | GPL-3.0-or-later | Programa independiente: NexoTerminal lo **ejecuta** en un PTY; no lo enlaza ni lo incluye | Ninguna (agregación, no obra derivada) | Sí |
| GNU Readline | 8.2 | tiswww.case.edu/php/chet/readline | GPL-3.0-or-later | Lo usa **Bash**, no NexoTerminal (no se importa el módulo `readline` de Python) | Ninguna | Sí |
| Liberation Mono (fuente) | 2.1.5 | github.com/liberationfonts | SIL OFL 1.1 | Se usa si está instalada en el sistema; **no se distribuye** | Ninguna | Sí (uso) |
| DejaVu Sans Mono (fuente) | 2.37 | dejavu-fonts.github.io | Bitstream Vera / dominio público | Fuente del sistema; no se distribuye | Ninguna | Sí (uso) |

**Distinción solicitada:**

- **Dependencias del sistema** (declaradas en el paquete, instaladas por APT, nunca incluidas): python3, python3-gi, gir1.2-gtk-3.0, gir1.2-vte-2.91, gir1.2-pango-1.0, bash.
- **Componentes redistribuidos de terceros:** **uno**, la fuente PxPlus IBM EGA 8x14 (CC BY-SA 4.0, sin modificar, con su licencia y avisos originales; ver §2), incluida desde la 0.3.0-beta.3. El resto del `.deb` son archivos propios; lo comprueba `tests/test_etapa3.py`.
- **Código de terceros incorporado directamente:** **ninguno**.
- **Texto de licencia:** `LICENSE` es copia literal de `/usr/share/common-licenses/GPL-3`. SHA-256: `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`, el texto oficial de la FSF.

No se ha detectado **ninguna incompatibilidad** con GPL-3.0-only.

## 2. Tipografías

Desde la 0.3.0-beta.3 NexoTerminal **incluye una fuente**, elegida y aprobada por el usuario,
para el perfil «CMD clásico». **No está bajo la GPL-3.0-only** del programa: es una obra
independiente agregada al paquete, con su propia licencia.

| Fuente | Autor | Licencia | Archivos | Estado |
|---|---|---|---|---|
| PxPlus IBM EGA 8x14 — *The Ultimate Oldschool PC Font Pack* v2.2 | VileR (https://int10h.org/oldschool-pc-fonts/) | CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/) | `assets/fonts/pxplus-ibm-ega-8x14/`: TTF sin modificar, `LICENSE.TXT` y `README.TXT` originales, `PROCEDENCIA.md` | **Incluida** (solo para NexoTerminal, no se instala en el sistema) |
| Terminus Font (`fonts-terminus`) | Dimitar Zhekov | SIL OFL 1.1 | — | No incluida («Suggests» en el paquete) |

Obligaciones CC BY-SA 4.0 cumplidas: atribución a VileR, aviso de copyright, texto completo
de la licencia, enlace a la obra y aviso de que no se ha modificado. Si alguna vez se
modificara la fuente, la versión modificada tendría que publicarse bajo CC BY-SA 4.0.

**Procedencia histórica:** los caracteres reproducen el juego de caracteres del adaptador IBM
EGA (1984). La licencia CC BY-SA 4.0 la otorga VileR para su adaptación; la situación jurídica
de los diseños originales de IBM no se ha determinado y puede variar según el país. El titular
de NexoTerminal decidió el 2026-12-10, tras la auditoría previa a la publicación, conservar la
fuente y documentar esta incertidumbre. NexoTerminal no está afiliado a IBM ni a VileR, ni
patrocinado o respaldado por ellos. Ver [NOTICE.md](NOTICE.md),
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) y `PROCEDENCIA.md`.

*English:* the bundled font **PxPlus IBM EGA 8x14** is an adaptation by **VileR** (The
Ultimate Oldschool PC Font Pack, <https://int10h.org/oldschool-pc-fonts/>, readme:
<https://int10h.org/oldschool-pc-fonts/readme/>), licensed under CC BY-SA 4.0
(<https://creativecommons.org/licenses/by-sa/4.0/>), distributed unmodified and not covered by
the GPL. Its glyphs reproduce the IBM EGA character set (1984); the legal status of the
original IBM designs has not been established. See [NOTICE.md](NOTICE.md).

Si la fuente no se pudiera cargar, el perfil usa Liberation Mono (SIL OFL 1.1) del sistema.

**Nunca** se usan ni se distribuyen fuentes propietarias de Microsoft (Terminal, Fixedsys, Consolas, Lucida Console). Incluir otra fuente en el paquete requiere autorización previa.

## 3. Iconos y recursos gráficos

- `assets/icons/*.svg` (32 iconos de interfaz): diseño original para NexoTerminal (rejilla de 24 px, trazo 1,8, `currentColor`).
- `packaging/icons/.../tech.nexoaustral.NexoTerminal.svg`: icono original de la aplicación.
- Licencia de ambos: GPL-3.0-only, © NexoAustral.

No se usan iconos de temas de terceros, salvo `utilities-terminal` del tema del sistema como respaldo, cuando se ejecuta sin instalar.

## 4. Paletas y esquemas de colores

Las paletas de `palettes.py` (Tango, Solarized, Linux; desde la 0.3.0-beta.5 solo para migrar
preferencias antiguas) son **listas de valores de color**, no código ni obras protegidas.

Los esquemas de `schemes.py` (0.3.0-beta.5) también son listas de valores de color. Los nombres
de los esquemas ajenos se usan solo de forma descriptiva, para identificar los valores
publicados por sus autores, todos con licencia MIT:

| Esquema | Autor | Licencia |
|---------|-------|----------|
| Dracula | Zeno Rocha y colaboradores (draculatheme.com) | MIT |
| Solarized Dark / Light | Ethan Schoonover | MIT |
| Nord | Arctic Ice Studio y Sven Greb | MIT |

Nexo Dark y Nexo Light son los colores del terminal de los temas propios de NexoTerminal. Retro
Green es propio. CMD Clásico usa la paleta CGA de 16 colores del IBM PC (valores de hardware).

## 5. Agradecimientos

A los proyectos GNOME (GTK, VTE, GLib, PyGObject), GNU Bash y Readline, y a Linux Mint.
