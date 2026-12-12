# NexoTerminal

[![CI](https://github.com/NexoAustral/NexoTerminal/actions/workflows/ci.yml/badge.svg)](https://github.com/NexoAustral/NexoTerminal/actions/workflows/ci.yml)
[![Última versión](https://img.shields.io/github/v/release/NexoAustral/NexoTerminal)](https://github.com/NexoAustral/NexoTerminal/releases/latest)
[![License: GPL-3.0-only](https://img.shields.io/github/license/NexoAustral/NexoTerminal)](LICENSE)

Emulador de terminal nativo, ligero y moderno de **NexoAustral** para Linux Mint (Cinnamon).
Usa el mismo motor que GNOME Terminal (VTE) y añade una barra lateral minimalista de herramientas.

> Versión 1.0.0. Licencia **GPL-3.0-only** (la fuente PxPlus incluida: CC BY-SA 4.0, ver [Créditos](#créditos-y-licencias-de-terceros)).
> English (documentación principal): [README.md](README.md).

## Capturas

| | |
|---|---|
| ![Ventana principal](docs/screenshots/es-main-window.png) | ![Accesos rápidos](docs/screenshots/es-quick-launchers.png) |
| ![Preferencias: apariencia](docs/screenshots/es-preferences-appearance.png) | ![Preferencias: idioma](docs/screenshots/es-preferences-language.png) |
| ![Acerca de NexoTerminal](docs/screenshots/es-about.png) | ![Acerca de: créditos](docs/screenshots/es-about-credits.png) |

Capturas reales de NexoTerminal 1.0.0 (esquema Nexo Dark). El prompt usa el perfil
«Personalizado» con los nombres visibles `user@nexoaustral`.

## Idioma de la interfaz

NexoTerminal está disponible en **inglés** (idioma original y predeterminado) y en
**español**. Se elige en Preferencias → Interfaz → **Idioma**: English (predeterminado),
Español o Idioma del sistema (si el idioma del sistema no tiene traducción, se usa el
inglés). La elección se guarda al momento y se aplica al iniciar NexoTerminal. Mientras el
idioma elegido no sea el activo, bajo el selector aparecen un aviso amarillo y un botón verde
**Reiniciar ahora**, que reinicia NexoTerminal de forma ordenada (si hay programas en marcha,
pide confirmación, como al cerrar una ventana). No se cierra nada hasta pulsarlo.

- Una instalación nueva empieza en inglés, sea cual sea el idioma del sistema.
- Al actualizar desde una versión anterior se conserva la interfaz en español.
- El idioma de NexoTerminal no cambia el del sistema ni el entorno regional (`LANG`,
  `LANGUAGE`, `LC_*`) de los programas que se ejecutan en la terminal.
- Traducciones con GNU gettext (`po/`); para añadir un idioma, ver `docs/i18n.md`.

## Requisitos y compatibilidad

- **Verificado:** Linux Mint 22.3 (Cinnamon, X11) con Python 3.12, GTK 3.24, VTE 0.76 y
  Bash 5.2.
- **Wayland (backend nativo de GTK, sin XWayland):** las pruebas automáticas pasan en un
  compositor Wayland aislado (`muffin` de Cinnamon, anidado) con teclado real: atajos, menús,
  ventanas nuevas, portapapeles y selección primaria con otros clientes Wayland,
  portapapeles conservado al cerrar, fuente «CMD clásico», transparencia y reinicio. **Aún
  sin verificar en una sesión de escritorio Wayland real.** Diferencias conocidas: la
  posición de la ventana la decide el compositor (no se restaura ni se guarda) y una ventana
  no puede tomar el foco por sí misma.
- **Sin verificar todavía:** otras distribuciones (incluidas Ubuntu y Debian, que comparten
  el formato de paquete) y otros escritorios.
- En ejecución: `python3` (≥ 3.10), `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`, `gir1.2-vte-2.91`,
  `gir1.2-pango-1.0`, `librsvg2-common` (iconos SVG) y `bash` (≥ 5.1), todos ya presentes en
  Linux Mint 22.3.
- Solo para compilar: `dpkg-deb` y `gettext` (`msgfmt`).

## Descargar e instalar

La forma recomendada de instalar NexoTerminal es el paquete `.deb` publicado en
**[GitHub Releases](https://github.com/NexoAustral/NexoTerminal/releases/latest)**. Cada
versión incluye el instalador y su archivo de suma SHA-256:

- `nexoterminal_1.0.0_all.deb`
- `nexoterminal_1.0.0_all.deb.sha256`

Descarga ambos archivos en la misma carpeta, verifica la suma e instala:

```bash
sha256sum -c nexoterminal_1.0.0_all.deb.sha256    # debe indicar «La suma coincide» (u «OK» en inglés)
sudo apt install ./nexoterminal_1.0.0_all.deb
```

Si la verificación no indica que la suma coincide, no instales el paquete: descárgalo de
nuevo desde la página de Releases. Usa `apt` (no `dpkg -i`) para que las dependencias se
instalen automáticamente. El paquete está preparado para Linux Mint 22.3; para otros
sistemas, ver [Requisitos y compatibilidad](#requisitos-y-compatibilidad).

### Alternativa: compilar el paquete desde el código fuente

La compilación no necesita privilegios de administrador, usa una lista explícita de archivos
y es reproducible (dos compilaciones del mismo código dan el mismo archivo).

```bash
sh packaging/build-deb.sh                                    # genera dist/…_all.deb
(cd dist && sha256sum -c nexoterminal_1.0.0_all.deb.sha256)
sudo apt install ./dist/nexoterminal_1.0.0_all.deb
```

### Qué instala

Instala:
- la orden `nexoterminal`;
- la entrada del menú (Herramientas del sistema), que se puede fijar al panel de Cinnamon;
- el icono propio;
- la acción de Nemo «Abrir en NexoTerminal», sobre una carpeta o en el espacio vacío.

Solo instala archivos propios. GNOME Terminal sigue instalado y sigue siendo la terminal
predeterminada. NexoTerminal no se ejecuta como root: usa `sudo` dentro de la terminal.

### Desinstalar

```bash
sudo apt remove nexoterminal
```

Las preferencias (`~/.config/nexoterminal`, `~/.local/state/nexoterminal`) se conservan. Si
quieres borrarlas: `rm -rf ~/.config/nexoterminal ~/.local/state/nexoterminal`.

## Ejecutar sin instalar

Desde la carpeta del proyecto (cualquier ubicación y cualquier usuario):

```bash
sh po/compile.sh          # traducciones (sin ellas, la interfaz se muestra en inglés)
./bin/nexoterminal
```

Opciones:

| Opción | Efecto |
|---|---|
| `-d DIR`, `--working-directory DIR` | Directorio inicial (por defecto, el directorio desde el que se lanza o el de las preferencias) |
| `--separate` | Proceso independiente (no reutiliza una instancia ya abierta) |
| `--version` | Muestra la versión |

Alternativa: `PYTHONPATH=src python3 -m nexoterminal` (desde la carpeta del proyecto).

## Autocompletado

Mientras se escribe en el prompt de Bash aparecen sugerencias del historial, de las órdenes
del `PATH`, de los alias y funciones y de los archivos y carpetas:

| Tecla | Efecto |
|---|---|
| → o Fin (al final de la línea) | Acepta el texto predictivo gris |
| Ctrl+→ | Acepta solo la palabra siguiente |
| ↓ | Entra en el menú; ↑/↓ para moverse |
| Intro o → (en el menú) | Escribe la opción elegida (**no la ejecuta**) |
| Esc | Cierra el menú |
| Tab | Sigue siendo el completado normal de Bash |

Las sugerencias nunca se ejecutan y no aparecen durante contraseñas, `sudo`, `ssh`, editores,
`htop`, Claude Code ni ningún otro programa. Del historial se excluyen las líneas que parecen
contener secretos: es un filtro **heurístico** que no garantiza detectarlos todos. Se
configura en Preferencias → Autocompletado (texto predictivo y menú por separado).

## Prompt

Preferencias → Prompt: perfiles Linux clásico, Minimalista, NexoAustral,
Personalizado y Original del usuario (el de `~/.bashrc`, predeterminado). Usuario y equipo
visibles u ocultos (o con otro nombre visible), ruta completa/abreviada/carpeta (siempre la
ruta real de Linux; el antiguo perfil «CMD retro» con rutas `C:\` se retiró en la 0.3.0-beta.2),
colores, símbolo final y una o dos líneas, con vista previa. Es solo visual: no cambia el
usuario, el equipo, los permisos ni `~/.bashrc`. Las pestañas nuevas lo muestran al abrirse.
En las ya abiertas el prompt visible se redibuja al momento (0.3.0-beta.5) **solo si Bash está
esperando en su prompt principal**, aunque haya una orden a medio escribir: el texto y la
posición del cursor se conservan, no se ejecuta nada, no se añade nada al historial y `$?` se
mantiene. Si hay un programa en marcha, una contraseña, un prompt secundario (`>`), una
búsqueda Ctrl+R o una línea pegada de varias líneas, no se envía nada y el prompt nuevo
aparece en el siguiente.

## Esquemas de colores

Preferencias → Apariencia → Colores → **Esquema de colores**: Nexo Dark (predeterminado),
Nexo Light, Dracula, Solarized Dark, Solarized Light, Nord, Retro Green, CMD Clásico y
Personalizado. Cada esquema define fondo, texto, cursor, selección, los 16 colores ANSI y los
colores de los perfiles de prompt predefinidos y de las sugerencias. Se aplica al instante en
todas las pestañas abiertas y se conserva al reiniciar; una vista previa compacta muestra el
resultado. Cambiar un color de un esquema predefinido pasa a «Personalizado» con el resto de
valores intactos. El tema de la interfaz, el esquema del terminal y el perfil tipográfico son
independientes. Los programas siguen eligiendo sus propios colores ANSI; NexoTerminal no los
altera. VTE 0.76 no permite elegir el color de los enlaces. Las preferencias de versiones
anteriores (colores propios o paleta) se convierten solas en un esquema equivalente.

## Perfil tipográfico «CMD clásico»

Preferencias → Apariencia → Perfil tipográfico. Usa la fuente incluida **PxPlus IBM EGA 8x14**
(*The Ultimate Oldschool PC Font Pack*, VileR, **CC BY-SA 4.0**, no GPL; ver `CREDITS.md` y
`assets/fonts/pxplus-ibm-ega-8x14/`) en todo el contenido del terminal. La fuente se carga solo
dentro de NexoTerminal: no se instala en el sistema ni aparece en otros programas.

- El tamaño sigue siendo configurable y se ajusta al múltiplo exacto más próximo: carácter de
  14 px (≈10,5 pt a 96 ppp), 28 px (≈21 pt), 42 px… Así cada píxel del diseño ocupa píxeles
  enteros, sin suavizado. Con el zoom (Ctrl++ / Ctrl+−), solo 1×, 2× y 3× quedan nítidos.
- La negrita se muestra con el color brillante, como en la consola DOS (la fuente no tiene
  negrita y la simulada se ve borrosa).
- Los caracteres que la fuente no tiene (p. ej. japonés o emoji) se dibujan con las fuentes
  del sistema. Bash, UTF-8 y las rutas reales no cambian.
- Al volver al perfil estándar reaparece la fuente que tenía antes.
- Si la fuente no se pudiera cargar, se usa Liberation Mono como aproximación.

## Barra de estado y otras funciones

- Barra inferior (Preferencias → Interfaz): mensajes breves («Texto copiado», «Comando
  enviado a la terminal»…) durante 3 s configurables, y a la derecha el shell, UTF-8, el
  número de pestañas y «En ejecución» cuando la pestaña ejecuta una orden.
- Menú contextual del terminal: copiar, pegar, buscar, limpiar, nueva pestaña, **duplicar
  pestaña** (mismo directorio), **renombrar pestaña** (también con doble clic en la pestaña),
  **abrir la carpeta en Nemo** y **guardar la salida como…** (TXT, selector nativo).
- Integración con Mint y Nemo preparada en `packaging/` (no se instala nada; ver su README).

## Barra lateral

| Icono | Función |
|---|---|
| Terminal | Nueva pestaña |
| Goma | Limpiar pantalla (clic derecho: también el historial de desplazamiento) |
| Copiar / Pegar | Portapapeles del sistema |
| Lupa | Buscar en la salida (mayúsculas y expresiones regulares opcionales) |
| Reloj | Historial de comandos: buscar, copiar, insertar sin ejecutar, favoritos |
| Carpeta | Proyectos: directorios favoritos (pestaña nueva, ir a él o insertar `cd`) |
| + | Accesos rápidos: comandos propios (crear, editar, duplicar, reordenar, eliminar) |
| Engranaje | Zoom, plegar barra, **Preferencias…** (Ctrl+,), atajos y **Acerca de NexoTerminal** |

La barra se pliega con el botón de la izquierda de la barra de título o con **Ctrl+Mayús+B**.
En Preferencias → Interfaz se puede mover a la derecha, cambiar el tamaño de los iconos y
elegir qué herramientas aparecen y en qué orden. Los accesos rápidos marcados como «fijados»
aparecen como iconos propios en la barra (con desplazamiento si son muchos).

## Accesos rápidos: nada se ejecuta sin querer

| Modo | Qué hace |
|---|---|
| Insertar sin ejecutar (predeterminado) | Escribe el comando en la línea; lo ejecuta el usuario con Intro |
| Ejecutar en la terminal actual | Solo si el shell espera órdenes con la línea vacía; si no, no envía nada y ofrece una pestaña nueva |
| Pestaña nueva y ejecutar | Abre una pestaña (en su directorio, si tiene) y lo ejecuta cuando el shell está listo |
| Pestaña nueva en un directorio | Abre la pestaña en el directorio; un comando, si lo hay, solo se inserta |

Antes de escribir en una terminal, NexoTerminal comprueba su estado:

- **Prompt listo:** se puede insertar y ejecutar.
- **Línea a medio escribir o prompt secundario (`>`):** se puede insertar; ejecutar no.
- **Shell ocupado o programa interactivo** (vim, ssh, htop, Claude Code…): insertar pide
  confirmación y ejecutar no se permite.
- **Petición de contraseña** (sudo, `read -s`): no se envía nunca nada.

Cada acceso puede pedir confirmación mostrando el comando exacto. Los accesos importados que
ejecutan algo llegan siempre con confirmación activada. Nada se ejecuta al iniciar.

## Historial
Lee el archivo de historial del shell (`$HISTFILE`, normalmente `~/.bash_history`) **sin
modificarlo** y sin registrar pulsaciones. Oculta por defecto las líneas que parecen contener
contraseñas o tokens. Bash escribe ese archivo al cerrar cada sesión, así que las órdenes de
las pestañas todavía abiertas no aparecen hasta que se cierran (comportamiento de Bash).

## Limpiar sin riesgos
- **Limpiar pantalla** (Ctrl+Mayús+L): como `clear`, borra la pantalla **y** el historial de
  desplazamiento de la pestaña. Solo actúa si el shell está esperando órdenes: lo escrito en
  la línea se conserva y no se ejecuta nada; el historial de órdenes de Bash no se toca. Con un
  programa activo, `sudo`, `ssh` o una lectura del shell (`read -s`) no se envía nada y la
  barra de estado lo explica.
- **Eliminar historial de desplazamiento** (Ctrl+Mayús+K): borra solo lo que quedó fuera de la
  pantalla; funciona también con un programa activo sin enviarle nada ni tocar su pantalla.

## Copiar y pegar

- **Copiar** (Ctrl+Mayús+C o el botón de la barra lateral) usa el portapapeles del sistema
  (CLIPBOARD). **Pegar** (Ctrl+Mayús+V o el botón) pega directamente, sin confirmación y sea
  cual sea el número de líneas. El texto no se modifica y no se añade ningún Intro.
- En el prompt de Bash el pegado va entre corchetes (*bracketed paste*): las líneas quedan en
  la línea de órdenes y no se ejecuta nada hasta pulsar Intro. Los programas reciben el pegado
  como en cualquier terminal.
- Seleccionar con el ratón solo cambia la selección primaria (PRIMARY, la del botón central),
  nunca lo copiado con Copiar. La opción «Copiar al seleccionar», desactivada por defecto,
  copia también cada selección al portapapeles.
- Lo copiado sigue disponible al cambiar de pestaña o de ventana, al cerrar la pestaña o la
  ventana de origen, al minimizar y en otras aplicaciones. Al cerrar NexoTerminal, GTK lo
  entrega al gestor de portapapeles del sistema (`csd-clipboard` en Cinnamon), que lo
  conserva hasta que se copie otra cosa. NexoTerminal no guarda el portapapeles en disco ni
  lleva historial.

## Atajos (compatibles con GNOME Terminal, configurables)

| Atajo | Acción |
|---|---|
| Ctrl+T o Ctrl+Mayús+T | Nueva pestaña (Ctrl+T solo en el prompt: con nano, vim… la tecla llega al programa) |
| Ctrl+Mayús+N | Nueva ventana independiente |
| Ctrl+Mayús+W / Q | Cerrar pestaña / ventana |
| Ctrl+Mayús+C / V | Copiar / Pegar |
| Ctrl+Mayús+F, G, H | Buscar, siguiente, anterior |
| Ctrl+Mayús+L / K | Limpiar pantalla / eliminar historial de desplazamiento |
| Ctrl+Mayús+B | Mostrar u ocultar la barra lateral |
| Ctrl+, | Preferencias |
| Ctrl+RePág / AvPág | Pestaña anterior / siguiente |
| Ctrl+Mayús+RePág / AvPág | Mover pestaña |
| Alt+1 … Alt+9 | Ir a la pestaña N |
| Ctrl++ / Ctrl+− / Ctrl+0 | Zoom |
| F11 | Pantalla completa |

Historial, Proyectos, Accesos rápidos y Nuevo acceso no tienen atajo por defecto; se pueden
asignar en Preferencias → Atajos. Se rechazan las combinaciones repetidas y las que los
programas de terminal necesitan (Ctrl+letra, Alt+letra, teclas sin modificador).

## Configuración

| Archivo | Contenido |
|---|---|
| `~/.config/nexoterminal/preferences.json` | Solo las preferencias distintas de las predeterminadas |
| `~/.config/nexoterminal/launchers.json` | Accesos rápidos (se crea al primer cambio) |
| `~/.config/nexoterminal/favorites.json` | Directorios y comandos favoritos |
| `~/.local/state/nexoterminal/window.json` | Tamaño y posición de la ventana (al cerrarla) |
| `$XDG_RUNTIME_DIR/nexoterminal/` | Canales temporales con Bash (FIFO, 0700; se borran al cerrar la pestaña) |

Los archivos son JSON versionado, con permisos 0600 y escritura atómica. Un archivo dañado se
aparta como `*.corrupto-FECHA` (no se borra) y se usan los valores predeterminados, con aviso.
NexoTerminal no escribe nada hasta que se cambia algo. Para exportar o importar la
configuración, usa los botones del pie de Preferencias.

## Pruebas

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v   # abre ventanas unos segundos
python3 tests/measure_performance.py 60                  # comparación con GNOME Terminal
python3 tests/snapshot.py /tmp/captura.png               # captura para revisión visual
```

Las pruebas usan una configuración y un historial temporales: no tocan los del usuario.
Necesitan sesión gráfica (o `xvfb-run`) y las traducciones compiladas (`sh po/compile.sh`); las
que hacen clics reales o reinician la aplicación solo se ejecutan dentro de un servidor
`Xephyr` privado, y la de Wayland dentro de un compositor `muffin` o `mutter` anidado; se
omiten si esos programas no están instalados.

## Acerca de NexoTerminal

Engranaje → **Acerca de NexoTerminal** abre la ventana estándar de GTK con la versión, una
descripción breve, el copyright, los enlaces a <https://nexoaustral.tech> y al código fuente,
los créditos de terceros y, en **Licencia**, los textos completos de la GPL-3.0 y de la
licencia CC BY-SA 4.0 de la fuente. Los enlaces se abren en el navegador predeterminado solo
al pulsarlos.

## Privacidad
Sin telemetría, sin conexiones de red propias, sin servicios en segundo plano, sin
temporizadores periódicos. No modifica `~/.bashrc` ni el historial de Bash.

## Licencia
Copyright © 2026 NexoAustral. El código, los iconos, los temas y los archivos de empaquetado
de NexoTerminal son software libre bajo la **GNU General Public License v3.0 only**
(`GPL-3.0-only`, ver [LICENSE](LICENSE)).

## Créditos y licencias de terceros

- Fuente **PxPlus IBM EGA 8x14**, usada por el perfil tipográfico «CMD clásico»: adaptación de
  **VileR**, del proyecto [The Ultimate Oldschool PC Font Pack](https://int10h.org/oldschool-pc-fonts/)
  ([readme](https://int10h.org/oldschool-pc-fonts/readme/)), con licencia
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) y distribuida sin
  modificaciones junto con su licencia y sus avisos originales
  (`assets/fonts/pxplus-ibm-ega-8x14/`). **No** está cubierta por la GPL.
- Sus caracteres reproducen el juego de caracteres del adaptador IBM EGA (1984). La licencia
  de VileR cubre la adaptación; la situación jurídica de los diseños originales de IBM puede
  variar según el país y no se ha determinado. NexoTerminal es un proyecto independiente, no
  afiliado a IBM ni a VileR, ni patrocinado o respaldado por ellos.
- Detalles: [NOTICE.md](NOTICE.md), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) y
  [CREDITS.md](CREDITS.md).

Componentes de terceros y tipografías: [CREDITS.md](CREDITS.md).
Contribuir: `CONTRIBUTING.md`. Seguridad: `SECURITY.md`.

Decisiones técnicas: [PROJECT.md](PROJECT.md) · Traducciones: [docs/i18n.md](docs/i18n.md) (en
inglés) · Paquete: [packaging/README.md](packaging/README.md) · Cambios: [CHANGELOG.md](CHANGELOG.md).
