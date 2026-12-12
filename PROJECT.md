# PROJECT.md — NexoTerminal

**Autor/marca:** NexoAustral · **Versión:** 1.0.0 · **Estado:** primera versión oficial,
**publicada** el 2026-12-11 en el repositorio público
[NexoAustral/NexoTerminal](https://github.com/NexoAustral/NexoTerminal) (Release y tag
`v1.0.0`, commit `be8d4d8`, instalador `.deb` y su SHA-256; CI n.º 4 correcta).

Los informes de pruebas por etapas, las capturas de revisión y las copias de cada etapa
aprobada son registros internos de desarrollo y no se publican en el repositorio (contienen
rutas y nombres del equipo de desarrollo). Las referencias a ellos en este documento
indican solo dónde quedó constancia.

## Objetivo
Emulador de terminal nativo, ligero y estable para Linux Mint 22.3 Cinnamon (X11; Wayland
nativo de GTK en validación), con la
sencillez y compatibilidad de GNOME Terminal más una barra lateral minimalista de herramientas.

## Pila técnica
Python 3.12 · GTK 3.24 · VTE 0.76 (`Vte.Terminal`, API 2.91) · PyGObject 3.48.
Sin dependencias adicionales (todas ya presentes en el sistema).

## Arquitectura

```text
bin/nexoterminal              Lanzador local (sin instalación)
src/nexoterminal/
  __init__.py                 Identidad: nombre, APP_ID, versión, autor
  __main__.py                 python3 -m nexoterminal
  application.py              Gtk.Application: datos del usuario, estilo, diálogos de gestión
  window.py                   Ventana: composición de la interfaz y acciones win.*
  sidebar.py                  Barra lateral (Gtk.Revealer plegable, herramientas configurables)
  tabs.py                     Gestión de pestañas (Gtk.Notebook)
  terminal_view.py            Motor: Vte.Terminal + estilo + limpiar/copiar/buscar/insertar
  session.py                  Sesión PTY: arranque del shell, estado, cierre, directorio
  procinfo.py                 Consultas a /proc y al PTY (bajo demanda, sin sondeo)
  readiness.py                ¿Se puede escribir en la sesión? (TTY + primer plano + prompt)
  search.py                   Barra de búsqueda flotante
  popovers.py                 Menús: proyectos, accesos rápidos, configuración
  prefs_window.py             Ventana de preferencias (6 secciones)
  launcher_editor.py          Formulario de acceso rápido
  history_window.py           Ventana de historial de comandos
  dialogs.py                  Confirmaciones, avisos, restaurar, ayuda de atajos
  widgets.py                  Botón de icono, aviso flotante, liberación al destruir
  icons.py                    Rasterizado HiDPI de los SVG con el color del tema
  theme.py, appearance.py     Temas de interfaz / estilo del terminal (fuente, colores, cursor, opacidad)
  palettes.py                 Paletas ANSI de 16 colores (solo para migrar preferencias v3)
  schemes.py                  (beta.5) Esquemas de colores del terminal y esquema efectivo
  scheme_preview.py           (beta.5) Vista previa compacta del esquema en Preferencias
  keybindings.py              Tabla única de atajos, personalización y conflictos
  preferences.py              Preferencias: esquema validado, migración, guardado diferido
  launchers.py                Accesos rápidos: modelo, validación, almacén
  favorites.py                Directorios y comandos favoritos, estado de las rutas
  history.py                  Lectura del historial del shell (solo lectura, filtro sensible)
  exchange.py                 Exportar / importar la configuración
  geometry.py                 Tamaño y posición de la ventana (estado XDG)
  storage.py                  JSON atómico, permisos, cuarentena de archivos dañados
  config.py, paths.py         Valores por defecto y rutas XDG
  shell_integration.py        (2.1) Canal FIFO con Bash: prompt, inicio de orden, historial, nombres
  completion.py               (2.1) Motor de sugerencias: historial, PATH, alias, funciones, archivos
  suggestions_ui.py           (2.1) Texto predictivo y menú dibujados sobre VTE (cairo)
  prompt.py                   (2.1) Perfiles de prompt, validación y construcción segura de PS1
  statusbar.py                (2.1) Barra de estado: mensajes breves e información de la sesión
  i18n.py                     (3.2) gettext: textos originales en inglés, catálogos en po/, idioma al iniciar
  about.py                    (1.0) Ventana «Acerca de» nativa: créditos, licencias y enlaces
assets/shell/nexoterminal.bash (2.1) Integración con Bash (rcfile propio; lee ~/.bashrc sin tocarlo)
assets/icons/                 Iconos SVG originales (currentColor, trazo 1,8)
assets/themes/                dark.json, light.json (paletas) + nexo.css (plantilla de estilos)
config/defaults.json          Valores predeterminados (esquema versión 2)
packaging/                    Entrada de menú, icono, AppStream, manual, acciones de Nemo,
                              debian/ (control, scripts, copyright, changelog) y build-deb.sh
dist/                         (3) Paquete .deb generado y su SHA-256 (excluido del repositorio)
.github/                      (3) Plantillas de incidencias y CI (GitHub Actions, activa en el repositorio público)
po/                           (2.1) Traducciones (plantilla y catálogos)
tests/                        Unitarias, integración, medición, captura de pantalla
backups/                      Copias completas verificadas de cada etapa aprobada (local, no se publica)
```

Flujo: `TerminalView` contiene un `Vte.Terminal` y su `TerminalSession`. `MainWindow`
compone barra lateral + pestañas + superposiciones y expone todo como acciones `win.*`;
la barra lateral, los menús y los atajos solo invocan acciones (sin acoplamiento directo).

Etapa 2: la aplicación posee tres almacenes (`Preferences`, `LauncherStore`,
`FavoritesStore`) que emiten `changed`. La aplicación traduce cada cambio de preferencia en
estilo (todas las terminales) o en ajustes de ventana (barra lateral, pestañas); la ventana
de preferencias y los menús se limitan a modificar los almacenes. Todo envío de texto a una
terminal pasa por `MainWindow.insert_into_current` / `run_in_current`, que consultan
`readiness` antes de escribir.

## Decisiones técnicas (Etapa 1)

| # | Decisión | Motivo |
|---|---|---|
| D1 | Shell interactivo no-login (`Vte.get_user_shell()`), igual que GNOME Terminal | Lee `~/.bashrc` sin modificarlo; mismo comportamiento que el usuario conoce |
| D2 | Proceso único por usuario (`Gtk.Application`, D-Bus); `--separate` para uno aparte | Como GNOME Terminal: ventanas nuevas no cuestan un intérprete Python nuevo |
| D3 | "Ocupado" = grupo en primer plano del PTY ≠ PID del shell (`tcgetpgrp`) | Detección exacta y sin sondeo para no enviar nada a vim/ssh/sudo/Claude Code |
| D4 | Limpiar pantalla = enviar Ctrl+L **solo** con el shell en reposo | readline redibuja el prompt y conserva lo escrito; no ejecuta nada |
| D5 | Limpiar historial: en reposo `reset(False, True)` + Ctrl+L; con proceso activo solo se vacía el historial (scrollback 0 → N) | La pantalla de un programa activo nunca se toca |
| D6 | Cierre: SIGHUP al shell (y al trabajo en primer plano), esperar `child-exited`; SIGKILL solo si pasan 4 s | Semántica de cierre de terminal; Bash reenvía SIGHUP a sus trabajos → sin huérfanos; VTE recoge el proceso → sin zombis |
| D7 | Directorio: OSC 7 si existe; si no, `/proc/PID/cwd` convertido a ruta lógica usando el título de Bash (`\w`), siempre validado con `samefile` | `/proyectos` es un enlace simbólico; se muestra la misma ruta que el prompt sin modificar `.bashrc` |
| D8 | Iconos SVG propios rasterizados a tamaño × factor de escala con el color del tema | Nítidos en 4K (escala 2) y sin depender del tema de iconos; GTK3 rellenaría los iconos de trazo si se usaran como "symbolic" |
| D9 | CSS limitado a clases `nexo-*`, prioridad APPLICATION | No altera el tema del sistema ni otras aplicaciones |
| D10 | Barra de pestañas oculta con una sola pestaña | Igual que GNOME Terminal y coincide con el mockup aprobado; máximo espacio |
| D11 | Etiqueta de pestaña = nombre del directorio (descripción completa en la ayuda emergente) | Más útil que "Terminal N"; ver desviaciones |
| D12 | Se eliminan del entorno heredado `GNOME_TERMINAL_*`, `TERM_PROGRAM*`, `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT` | Si NexoTerminal se lanza desde otra terminal o desde Claude Code, esas variables harían creer a los programas que siguen dentro de ella (Claude Code se negaría a iniciar) |
| D13 | Pruebas con `unittest` (biblioteca estándar) | pytest no está instalado y no se añaden dependencias |
| D14 | Etapa 1 sin escrituras en disco | La persistencia (XDG) llega en la Etapa 2 (ver D17–D21) |
| D15 | APP_ID provisional `com.nexoaustral.NexoTerminal` | Confirmar el dominio de NexoAustral antes de la Etapa 4 |
| D16 | Timbre audible desactivado por defecto | Evitar sonidos del sistema; configurable en la Etapa 2 |

## Decisiones técnicas (Etapa 2)

| # | Decisión | Motivo |
|---|---|---|
| D17 | Preferencias: solo se guardan las diferencias con `config/defaults.json`, validadas clave a clave contra un esquema | Los predeterminados pueden mejorar sin migrar archivos; un valor inválido solo afecta a su clave |
| D18 | Escritura atómica (`mkstemp` + `fsync` + `os.replace` + `fsync` del directorio), directorio 0700 y archivos 0600 | Un corte de luz nunca deja un archivo a medias; la configuración puede contener comandos privados |
| D19 | Archivo dañado → se aparta como `*.corrupto-FECHA` y se avisa; un archivo ilegible (permisos) no se toca ni se sobrescribe | Recuperación segura sin perder datos del usuario |
| D20 | Guardado de preferencias con un único temporizador de un disparo (400 ms) tras el último cambio; accesos y favoritos se guardan al cambiar; la geometría solo al cerrar la ventana | Sin escrituras periódicas ni ráfagas al mover un deslizador |
| D21 | Migración por versiones (`MIGRATIONS`); la versión 1 se copia antes como `preferences.json.v1.bak`; un archivo de versión más nueva se respeta | Actualizaciones sin pérdida y sin degradar archivos futuros |
| D22 | Disponibilidad de la sesión: `tcgetattr` del PTY (ICANON/ECHO), grupo en primer plano y texto alrededor del cursor | El grupo en primer plano no basta: Bash ejecutando `read` o una función sigue siendo el shell; la contraseña se reconoce por modo canónico sin eco; el prompt secundario y lo ya escrito se leen en la línea del cursor |
| D23 | Insertar = `Vte.Terminal.paste_text` (pegado entre corchetes); ejecutar = pegar + `\r` solo con el prompt listo y la línea vacía | Readline no ejecuta texto pegado aunque contenga saltos de línea; ejecutar nunca se mezcla con lo que el usuario estaba escribiendo |
| D24 | Si la sesión no está lista, no se envía nada: se ofrece una pestaña nueva | Nunca escribir en vim, ssh, sudo o Claude Code; la pestaña nueva es siempre segura |
| D25 | En pestaña nueva, el comando se ejecuta al detectar el prompt (señal `contents-changed`), con un único tiempo límite de 15 s | Sin sondeo; si el shell no llega a estar listo, el comando no se ejecuta |
| D26 | Los comandos de accesos no admiten caracteres de control (salvo salto de línea en los modos que ejecutan) | Impide secuencias de escape o Ctrl+C ocultos en un comando importado |
| D27 | Importar valida todo y fuerza «pedir confirmación» en los accesos que ejecutan | Importar nunca ejecuta nada y un archivo ajeno no puede ejecutar sin preguntar |
| D28 | El historial se lee del archivo del shell (`HISTFILE`), en solo lectura y desde el final (4 MiB, 5000 entradas únicas); las líneas que parecen secretas se ocultan por defecto | Respeta las reglas de privacidad del shell (`HISTCONTROL`, `HISTIGNORE`, `HISTFILE` vacío); sin registro de teclas ni copia propia del historial |
| D29 | Directorios favoritos guardan la ruta tal como se escribe (`/proyectos`, `~/…`); el estado se comprueba al abrir el menú | Se conserva la ruta lógica; las unidades desmontadas y rutas ausentes se marcan, nunca se crean |
| D30 | Transparencia: fondo de VTE con alfa = opacidad y ventana `rgba` con la misma opacidad; solo si la pantalla tiene composición | VTE pinta su fondo con el operador SOURCE (sustituye, no mezcla); comprobado midiendo píxeles sobre Cinnamon |
| D31 | Tema «sistema»: `color-scheme` de GNOME o nombre del tema GTK con «dark»; reacciona a cambios del tema | Sin servicios ni sondeo; Mint-Y oscuro/claro se detecta por nombre |
| D32 | Ventanas y menús auxiliares se crean al abrirlos y se destruyen al cerrarlos; al destruirlos se vacían sus atributos de Python | Los ciclos manejador ↔ ventana pasan por objetos GObject y el recolector de Python no los libera; sin esto, 20 aperturas retenían 26 MiB |
| D33 | Un shell cerrado antes de terminar de arrancar se cuelga en cuanto arranca; las pestañas en cierre se separan del ajuste de desplazamiento y se destruyen en un ciclo ocioso | Corrige un shell huérfano y avisos `Gtk-CRITICAL` encontrados por las pruebas |
| D34 | La batería de integración de la Etapa 2 se ejecuta en un subproceso | GLib no permite registrar dos `GApplication` en un mismo proceso |

Etapa 2.1: cada pestaña con Bash se inicia con `bash --rcfile assets/shell/nexoterminal.bash -i`.
Ese archivo lee `~/.bashrc` como siempre y añade avisos (prompt mostrado, orden iniciada, última
entrada del historial, alias y funciones) que se escriben en una FIFO privada leída con
`GLib.unix_fd_add_full` (sin sondeo). `TerminalView.prompt` guarda ese estado; `readiness`
lo combina con el modo del TTY y el grupo en primer plano; `SuggestionController` lo usa
para sugerir solo cuando el shell está en su prompt.

## Decisiones técnicas (Etapa 2.1)

| # | Decisión | Motivo |
|---|---|---|
| D35 | Integración con Bash mediante `--rcfile` propio que lee `~/.bashrc`; avisos por FIFO privada (0700 en `$XDG_RUNTIME_DIR`) | No modifica archivos del usuario; solo afecta a las sesiones de NexoTerminal; sin leer la pantalla de forma indiscriminada |
| D36 | Disponibilidad: con integración, READY exige prompt comunicado por Bash + fila del cursor = prompt (o cursor en el punto exacto donde terminó de dibujarse) + TTY no canónico + shell en primer plano | No depende solo del texto visible: un prompt poco convencional se reconoce y un texto que solo parece prompt no se da por listo. El ancla cubre el prompt que comparte fila con `read -s` o `printf x` (encontrado por las pruebas) |
| D37 | Sugerencias dibujadas con cairo sobre el `Vte.Terminal` (sin widgets extra); se calculan en un ciclo ocioso tras `contents-changed`; teclas interceptadas solo mientras hay una sugerencia visible; Tab nunca | Sin coste en reposo; las teclas siguen llegando a Bash y a los programas |
| D38 | Aceptar una sugerencia = pegado protegido (`paste_text`) del sufijo, solo en READY/EDITING; nunca Intro | Ninguna sugerencia puede ejecutarse; con `PASSWORD`/`PROGRAM` no se envía nada |
| D39 | Fuentes de sugerencias sin ejecutar nada: historial (filtro sensible), PATH (caché revalidada con mtime), alias/funciones que comunica Bash, `os.scandir` del directorio | «No ejecutar comandos arbitrarios para generar sugerencias»; el completado programable de Bash (`complete -F`) no se invoca: ejecutaría funciones del usuario. Para eso está Tab |
| D40 | Prompt personalizado: PS1 generado y pasado por entorno, asignado (no evaluado) en cada prompt; textos validados (sin `\ $ \` !` ni caracteres de control); la ruta usa `\w`, `${PWD}` o `\W` | Inyección imposible: comprobado con un directorio llamado `$(touch PWNED)` en todos los estilos |
| D41 | **Corrección del usuario:** «CMD clásico» es solo un **perfil tipográfico** en Preferencias → Apariencia; se descarta la interfaz/«skin» Classic independiente (ventana, perfil `--profile classic`, entrada de menú propia) | Petición expresa: conservar el aspecto aprobado; las skins completas se aplazan |
| D42 | CMD clásico usa la primera fuente pixelada libre instalada (PxPlus/Px437 IBM VGA — CC BY-SA 4.0; Terminus — OFL); si no hay ninguna, Liberation Mono. No se incluye ninguna fuente ni se usa ninguna de Microsoft | En este equipo no hay ninguna pixelada; incluir una requiere autorización (licencias en `CREDITS.md`) |
| D43 | Barra de estado: solo textos de una lista cerrada (`statusbar.MESSAGES`), un temporizador de un disparo que se cancela con cada mensaje y al destruirse; «Comando enviado», nunca «terminó» | Imposible mostrar el portapapeles, contraseñas u órdenes; sin sondeo |
| D44 | Ventanas propias con el tema claro: se cambia `gtk-theme-name` **solo en este proceso** a la variante clara/oscura del tema del sistema (Mint-Y-Dark-Aqua ↔ Mint-Y-Aqua) | Corrige la desviación 7 de la Etapa 2 sin tocar el tema global |
| D45 | Recursos de Mint/Nemo en `packaging/` sin instalar: `.desktop` validado y dos acciones de Nemo (`%F` carpeta, `%P` fondo) con `UriScheme=file` y `Dependencies=` | Nemo pasa la ruta como argumento independiente: espacios, comillas, `$` y Unicode llegan intactos |
| D46 | Publicación futura: sin rutas personales en el código, `.gitignore` que excluye respaldos/configuración/historiales, `CREDITS.md`, `i18n.py` (gettext), GPL v3 **propuesta** (pendiente de aprobación) | Instrucciones del usuario para la futura publicación en GitHub. No se crea ningún repositorio |
| D47 | Coste de la integración: ~2,3 ms por orden ejecutada (el `$(…)` de PS0 crea un subproceso), 0 en reposo | Bash 5.2 no tiene sustitución sin subproceso; el aviso de inicio de orden protege `read -n1` dentro de funciones |

## Decisiones técnicas (Etapa 3)

| # | Decisión | Motivo |
|---|---|---|
| D48 | Licencia GPL-3.0-only (aprobada por el usuario); texto oficial de `/usr/share/common-licenses/GPL-3`; cabecera SPDX en cada archivo propio | Publicación futura bajo NexoAustral |
| D49 | Paquete construido con `dpkg-deb` desde una lista explícita de archivos (`packaging/build-deb.sh`): `root:root`, permisos normalizados, fechas = `SOURCE_DATE_EPOCH` de `debian/changelog`, xz | No hay debhelper/lintian instalados y no se instalan herramientas; el resultado es idéntico byte a byte entre compilaciones |
| D50 | `Architecture: all`; programa en `/usr/share/nexoterminal`, enlace `/usr/bin/nexoterminal`; bytecode compilado en `postinst` (`py3compile`) y borrado en `prerm` | Solo Python y datos; el usuario sin privilegios no puede escribir `__pycache__` en `/usr/share` |
| D51 | Versión Debian `0.3.0~beta.1` (Python: `0.3.0-beta.1`) | `~` ordena antes que `0.3.0`: la versión final actualizará la beta |
| D52 | Identidad de ventana: `prgname` y clase = `tech.nexoaustral.NexoTerminal` = nombre del `.desktop` = `StartupWMClass` | Cinnamon asocia la ventana al lanzador (icono y fijar al panel) |
| D53 | Acciones de Nemo en `/usr/share/nemo/actions` (dos contextos de la misma acción: carpeta seleccionada `%F` y fondo `%P`); sin `Quote` | Nemo pasa la ruta como un argumento independiente; no hay intérprete de shell intermedio |
| D54 | Ctrl+L (limpiar) solo con readline activo (READY/EDITING) | Defecto de auditoría: llegaba a `read -s` |
| D55 | Petición de contraseña visible + eco desactivado + programa en primer plano ⇒ PASSWORD | sudo 1.9 usa modo raw sin eco (verificado con un PTY) |
| D56 | Se niega a ejecutarse como root | Requisito de la Etapa 3: uso habitual sin privilegios |
| D57 | `Maintainer: NexoAustral <contacto@nexoaustral.tech>` | **Dirección provisional pendiente de confirmar** por el titular antes de publicar |

## Decisiones técnicas (Etapa 3.1)

| # | Decisión | Motivo |
|---|---|---|
| D58 | «Limpiar pantalla» = Ctrl+L a readline (solo READY/EDITING) y, cuando readline ha redibujado el prompt, vaciado del historial de desplazamiento con `set_scrollback_lines` | VTE no descarta la pantalla borrada (la sube al historial); así se obtiene el efecto de `clear` sin reiniciar la sesión ni escribir secuencias en el PTY. La espera usa `contents-changed` y un único temporizador de 1,5 s |
| D59 | El redibujado se detecta por la fila **absoluta** del cursor y el texto del prompt, no por el ajuste de desplazamiento | VTE renumera el ajuste al vaciar el historial (descubierto en las pruebas: la segunda limpieza fallaba) |
| D60 | La acción «Limpiar pantalla» no se deshabilita cuando no es segura: no hace nada y lo explica en la barra de estado | Con la acción deshabilitada, Ctrl+Mayús+L llegaría al programa como Ctrl+L (dentro de `sudo` formaría parte de la contraseña) |
| D61 | «Limpiar pantalla e historial» pasa a ser «Eliminar historial de desplazamiento» (solo el historial) | Limpiar pantalla ya incluye el historial; la otra acción conserva su uso con programas activos |
| D62 | Barras de título de Preferencias e Historial mostradas explícitamente (`header.show_all()`); botón «Cerrar» en Preferencias y en la ayuda de atajos | Causa real: la ventana solo mostraba su contenido; la barra quedaba oculta (sin título ni botón de cierre) |
| D63 | Ctrl+T (pedido por el usuario) además de Ctrl+Mayús+T. Un manejador previo a los aceleradores entrega Ctrl+letra al terminal si hay un programa en primer plano o el shell no está en el prompt | Ctrl+T es un carácter de control (nano, readline): solo se toma en el prompt |
| D64 | Diseño aprobado intacto: barra de pestañas solo con 2+ pestañas (D10). Con una pestaña, el «+» es el primer botón de la barra lateral (icono `tab-new`); con 2+, «+» y selector «Nueva pestaña Ctrl+T / Nueva ventana Ctrl+Mayús+N» según la imagen de referencia del usuario | El usuario rechazó mostrar siempre la barra de pestañas (rediseño no aprobado) |
| D65 | Se retira el prompt «CMD retro» y el estilo de ruta «dos»; migración de preferencias 2 → 3 (`cmd` → original, `dos` → abreviada) | Petición expresa: no simular Windows ni transformar rutas |
| D66 | Perfil «CMD clásico» con fuente pixelada: sin suavizado (`Vte.Terminal.set_font_options`) y tamaño ajustado a múltiplos enteros (ver D70) | Píxeles definidos, como la referencia IBM PC/VGA |
| D67 | `Depends` añade `python3-gi-cairo` | Ya era necesaria (las sugerencias dibujan con cairo); faltaba declararla |
| D68 | Fuente PxPlus IBM EGA 8x14 incluida (CC BY-SA 4.0, VileR), sin modificar, en `assets/fonts/pxplus-ibm-ega-8x14/`; única fuente de «CMD clásico». Sustituye a D66 en cuanto al tamaño | Elegida y aprobada por el usuario (0.3.0-beta.3) |
| D69 | Registro privado con `FcConfigAppFontAddFile` (ctypes sobre `libfontconfig.so.1`, ya requerida por GTK) al iniciar, antes de crear widgets; se vuelve a registrar si GTK recarga fontconfig (`notify::gtk-fontconfig-timestamp`, comprobación en `cmd_font`); no se instala en `/usr/share/fonts` | No afectar fuentes ajenas ni el sistema; sin dependencias nuevas; desinstalar el paquete la elimina |
| D71 | Barra de pestañas propia (`TabManager.bar`) sobre un `Gtk.Notebook` sin cabecera; «+ ▾» justo después de la última pestaña; menú `Gtk.Menu` con atajos «Ctrl+T» / «Ctrl+Shift+N» anclado a «+»; pestaña activa del color de la salida sobre franja `$tab_active_bg` | Gtk.Notebook pone sus action widgets siempre en el extremo derecho: la referencia aprobada exige «+» tras la última pestaña. **Aprobado por el usuario (2026-12-09) como referencia visual definitiva** (0.3.0-beta.4) |
| D72 | **Referencia visual definitiva:** el diseño de las capturas de revisión 08–11 de la Etapa 3.1 (registro interno) (barra de pestañas solo con 2+ pestañas, «+» en la barra lateral con una; «+ ▾» tras la última pestaña; títulos = directorio actual; barra lateral en la posición configurada por el usuario). Cualquier cambio visual futuro exige nueva aprobación | Aprobado por el usuario el 2026-12-09 |
| D73 | Prompt en sesiones abiertas: segunda FIFO privada por sesión (NexoTerminal → Bash, `sesion-…-prompt`, 0600 en directorio 0700), abierta con `<>` y leída con `read -t 0` en `PROMPT_COMMAND`; mensajes `S<PS1>` / `O`; se descarta cualquier `$(` o acento grave. Se aplica en el siguiente prompt | Antes el PS1 solo llegaba al crear la sesión (variable de entorno): los cambios no se veían en las pestañas abiertas. Sin teclas enviadas, sin bloqueo (Bash sigue aunque NexoTerminal termine), ~17 µs por prompt |
| D74 | Indicadores de la paleta ANSI actualizados en su sitio (`set_rgba`) al cambiar `appearance.palette`, `custom_palette` o `theme`, aunque el cambio venga de la propia ventana | Mostraban siempre la paleta del tema: «todas las paletas iguales» y la personalizada partía de colores equivocados. VTE ya aplicaba bien cada paleta (medido en píxeles) |
| D75 | `widgets.steady_combo`: la primera liberación tras abrir un selector con el ratón se ignora si el puntero no salió del umbral de arrastre del sistema | GTK 3 activa el elemento bajo el puntero si este se mueve 1 px antes de soltar (ratones de 1000 Hz): la lista se cerraba sola. Reproducido con XTest en Xephyr, también con un `GtkComboBoxText` ajeno a NexoTerminal |
| D76 | Redibujado inmediato del prompt: NexoTerminal envía una tecla privada (`\e[99000~`) ligada en el rcfile a una macro de readline que guarda `READLINE_LINE`/`READLINE_POINT`, acepta la línea vacía y la restaura; `__nexo_prompt` borra las filas del prompt antiguo (contadas por código de carácter, sin evaluar nada). Solo si `can_refresh_prompt`: READY en el prompt, o EDITING con la línea lógica del cursor empezando por el prompt principal; Bash anuncia el soporte con el registro `R` | `bind -x` redibuja con el prompt antiguo (readline fija `rl_prompt`); la macro no ejecuta texto, no toca el historial y conserva `$?`. Excluye programas, contraseñas, PS2, Ctrl+R y pegados de varias líneas |
| D77 | Esquemas de colores completos (`schemes.py`) en lugar del selector de paleta ANSI y los colores sueltos; `appearance.color_scheme` + `appearance.custom_scheme`; editar un color pasa a «Personalizado» conservando el resto | Petición del usuario: la paleta sola apenas cambiaba el aspecto (texto normal y prompt no la usan). Valores oficiales de Dracula, Solarized y Nord (MIT, `CREDITS.md`) |
| D78 | Preferencias v4 con `migrate_v3`: colores propios o paleta → «custom»; tema claro → Nexo Light; sin cambios → Nexo Dark sin escribir la clave. Importaciones antiguas sin colores no tocan el esquema | Compatibilidad con preferencias y exportaciones anteriores sin perder colores |
| D79 | Tema de interfaz, esquema del terminal y perfil tipográfico independientes; los perfiles de prompt predefinidos toman sus colores del esquema, el personalizado conserva los suyos | Requisito del usuario; CMD Clásico (esquema) no cambia la fuente y PxPlus IBM EGA 8x14 no cambia los colores |
| D80 | Sin color propio para enlaces | VTE 0.76 no expone API para el color de los hiperenlaces; la vista previa los muestra subrayados con el color del texto |
| D81 | Pegado directo sin confirmación, sea cual sea el número de líneas; opción retirada sin migración (la clave antigua se ignora al cargar y desaparece al guardar, como cualquier clave desconocida) | Petición del usuario. La seguridad la da el *bracketed paste* de Bash 5.2 y VTE: en el prompt nada se ejecuta hasta pulsar Intro. El formato del archivo no cambia, así que no hace falta subir `SCHEMA_VERSION` |
| D82 | Portapapeles sin código propio: CLIPBOARD con `copy_clipboard_format`/`paste_clipboard` de VTE; PRIMARY solo para la selección; persistencia con los mecanismos nativos (VTE entrega el texto a GTK al destruirse; GTK cede el contenido al `CLIPBOARD_MANAGER` del sistema al salir) | Medido en un Xephyr privado: funcionaba en todos los casos pedidos. Un portapapeles privado, un historial o un servicio residente violarían las reglas del proyecto y los requisitos del usuario |
| D70 | Tamaño en píxeles absolutos, múltiplo del em nativo (16 px → carácter de 8×14); negrita como color brillante (`allow_bold` desactivado) en ese perfil | Medido: a 14 px de em la celda era 7×13 (borrosa); la negrita simulada emborronaba el texto |

## Decisiones técnicas (Etapa 3.2 — internacionalización, 0.3.0-beta.6)

| # | Decisión | Motivo |
|---|---|---|
| D83 | El inglés es el idioma **original** del código (todos los `msgid`) y el predeterminado; el español es una traducción completa (`po/es.po`) que reproduce exactamente los textos aprobados de la beta.5 | Requisito del usuario: el inglés no puede ser una traducción secundaria del español. Verificado con una comparación de todos los textos (registro interno de pruebas de la beta.6) |
| D84 | GNU gettext con el módulo estándar de Python; `.pot`/`.po` en `po/`, `.mo` compilados al construir (`po/compile.sh`) en `locale/` (código fuente, sin versionar) o `/usr/share/nexoterminal/locale` (paquete). Tablas de módulo con `N_`/`NC_` y traducción al mostrarlas | Sin dependencias nuevas en ejecución; `gettext` solo al compilar. Las tablas se importan antes de fijar el idioma |
| D85 | El idioma se fija **al iniciar**; cambiarlo en Preferencias guarda la elección y avisa de que se aplica al reiniciar, sin cerrar nada | Reconstruir en caliente la ventana principal obligaría a recrear o reparentar las terminales en ejecución: riesgo para las sesiones del usuario, contra las reglas del proyecto |
| D86 | `interface.language`: `en` (predeterminado), código de idioma o `system`. `system` sigue el orden de gettext (LANGUAGE salvo locale C, LC_ALL, LC_MESSAGES, LANG) y usa el primer idioma con catálogo; si no hay, inglés. La lista del selector sale de los catálogos instalados (`X-Language-Name`) | Extensible a otros idiomas sin tocar código funcional |
| D87 | Preferencias v5 con `migrate_v4`: quien actualiza conserva el español (`interface.language = "es"`, copia `.v4.bak`). Instalación previa sin `preferences.json` pero con accesos, favoritos o `window.json`: español en memoria, sin escribir. Instalación nueva: inglés sin escribir nada. Importar una exportación antigua no cambia el idioma | Hasta la beta.5 la interfaz solo existía en español: una actualización no debe cambiar el idioma por sorpresa |
| D88 | `LANGUAGE` se ajusta dentro del proceso (para los textos propios de GTK), pero los hijos reciben el original: `i18n.child_environment()`, `i18n.original_language_environment()` alrededor de `spawn_async` (VTE copia el entorno del proceso y no admite quitar variables), `Gio.AppLaunchContext` para Nemo. `LANG` y `LC_*` no se tocan. `main()` lo fija ya antes de la ayuda (`--help` en un solo idioma) | Requisito: no modificar el entorno regional de los procesos de la terminal. Comprobado con el shell real en las cuatro fases de `integracion_i18n.py` |
| D89 | Accesos y favoritos de ejemplo (`ejemplo1..7`, `/proyectos`, `~`) se muestran traducidos mientras el usuario no los renombra (`i18n.builtin_text`); los nombres personalizados nunca se traducen ni se reescriben los archivos | Los ejemplos son textos de la aplicación; los datos del usuario no |
| D90 | Se conservan como nombres propios, sin traducir: NexoAustral, NexoTerminal, nombres de fuentes y de esquemas (Nexo Dark, Dracula, Nord, Retro Green, «CMD Clásico»…). El perfil tipográfico sí es texto de interfaz («Classic CMD» / «CMD clásico») | Instrucción del usuario |
| D92 | (0.3.0-beta.7) Aviso amarillo con icono y botón verde «Restart now» bajo el selector de idioma, visibles solo con un cambio pendiente (idioma elegido ≠ activo). El botón llama a `restart()`: confirmación única con procesos activos (como el cierre de ventana, según `terminal.confirm_close`); al aceptar, `close_confirmed()` en cada ventana (SIGHUP y espera a VTE) y, al terminar `app.run()`, `main()` hace `os.execve` con `sys.orig_argv` y el entorno de `i18n.child_environment()` | Rectificación del usuario (sin diálogo emergente). `exec` tras cerrar todo: el proceso nuevo registra el nombre de la aplicación sin competir con el anterior y no hereda procesos hijos; el `LANGUAGE` original evita que la terminal nueva herede el idioma de la interfaz |
| D93 | (0.3.0-beta.7) `Preferences.persist_language_choice()`: si no existe `preferences.json` y NexoTerminal escribe `window.json` (al cerrar) o accesos/favoritos, se escribe también `preferences.json` con las preferencias actuales (vacío en una instalación nueva; `es` si se adoptó el de una versión anterior). Nunca al iniciar, nunca sobre un archivo existente o ilegible | Defecto de la beta.6: sin esa constancia, esos archivos hacían que el arranque siguiente tomara una instalación nueva por una anterior (D87) y la pasara al español. Los datos de la beta.6 sin `preferences.json` no se distinguen de los de la beta.5 (limitación) |
| D91 | El ejemplo «Actualizar información de repositorios» tiene como original «Update package lists» (el original literal se acortaba con «…» también en inglés) | Ajuste mínimo para evitar texto cortado en inglés; el texto español aprobado no cambia (en español sigue acortándose como en la beta.5: es un dato editable y la ayuda emergente lo muestra completo) |
| D94 | (1.0.0) Ventana «Acerca de NexoTerminal» con el `Gtk.AboutDialog` nativo (`about.py`), abierta desde el menú Configuración (`win.about`); se crea al abrirla y se destruye al cerrarla. Créditos por secciones (código fuente, fuente «CMD clásico» de VileR) y botón «Licencia» con los avisos traducidos y los textos completos de la GPL-3.0 y la CC BY-SA 4.0 leídos de los archivos instalados | Mecanismo nativo, sin diseño nuevo ni iconos permanentes; los textos legales se muestran íntegros y sin traducir |
| D95 | (1.0.0) Los enlaces de «Acerca de» solo se abren al pulsarlos, solo `https`/`http`, con el navegador predeterminado y el `LANGUAGE` original del sistema | Ninguna conexión propia; el idioma de la interfaz no se impone a otros programas |
| D96 | (1.0.0) Se conserva la fuente PxPlus IBM EGA 8x14 (decisión del titular tras la auditoría). Se documenta su procedencia histórica (IBM EGA, 1984) y la incertidumbre sobre los derechos de los diseños originales en `NOTICE.md`, `THIRD_PARTY_LICENSES.md`, `CREDITS.md`, `debian/copyright` y «Acerca de», sin afirmar autorización de IBM | Transparencia sin afirmaciones jurídicas no verificadas |
| D97 | (1.0.0) Los informes internos de pruebas, las capturas de revisión, los informes por etapas y de auditoría, las reglas del asistente de desarrollo y las copias de seguridad no se publican (ver `.gitignore`); las capturas públicas (`docs/screenshots/`) se generan con `tests/capturas_publicas.py` en Xephyr con un HOME temporal y nombres visibles neutros | Contienen rutas y nombres del equipo de desarrollo |
| D98 | (1.0.0) `librsvg2-common` es dependencia explícita del paquete | Los iconos son SVG cargados con GdkPixbuf; GTK solo lo recomienda y una instalación sin recomendados (como la CI) no los dibujaba |
| D99 | (1.0.0) Wayland nativo sin código específico: GTK elige el backend; nada impone `GDK_BACKEND` ni `DISPLAY`. `appearance.is_wayland()` detecta el backend por el tipo de la pantalla (`GObject.type_name`), sin cargar bibliotecas de X11 ni de Wayland | Compatibilidad sin depender de XWayland ni alterar el entorno del usuario |
| D100 | (1.0.0) En Wayland no se lee ni se fija la posición de la ventana (la decide el compositor; GTK devuelve 0,0): se conserva la guardada | Evita perder la posición de X11 al usar una sesión Wayland |
| D101 | (1.0.0) Pruebas Wayland en un compositor real y aislado: `muffin`/`mutter --wayland --nested --no-x11` en un Xephyr privado, D-Bus propio, `GSETTINGS_BACKEND=memory`, `GIO_USE_VFS=local`, `XDG_RUNTIME_DIR` temporal y clientes sin `DISPLAY` (XWayland no cuenta como validación). Teclado real con XTest en el Xephyr | Validación nativa sin tocar la sesión, Cinnamon ni el sistema |
| D102 | (1.0.0) CI: dependencias de ejecución, compilación y prueba separadas; sudo con petición real solo para `/usr/bin/true`; espacios de nombres de usuario permitidos solo en la máquina temporal (Firefox aislado); fuentes CJK; mutter para Wayland | Reproducir en Ubuntu 24.04 las condiciones del equipo verificado sin omitir pruebas |
| D103 | (1.0.0) `SuggestionController.current_line()` reconstruye la línea lógica cuando el ajuste visual la reparte en varias filas: rango de VTE desde el ancla del prompt hasta el cursor (sin «\n» = ajuste; con «\n» = orden multilínea, sin sugerencias). Exige el prompt antes del ancla, nada tras el cursor y caracteres estrechos | Con un prompt largo o una orden larga las sugerencias desaparecían |


## Desviaciones respecto al diseño aprobado

1. **Botón de la barra de título:** el mockup muestra un icono de terminal arriba a la izquierda;
   se usa un icono de "panel lateral" que **pliega/despliega la barra lateral** (Ctrl+Mayús+B).
   Motivo: hace falta un control visible para recuperar la barra plegada; un icono de terminal
   duplicaría el de "Nueva terminal" y no comunicaría la función.
2. **Pestañas:** el esquema textual muestra "Terminal 1, Terminal 2"; se muestra el nombre del
   directorio actual (como hacen las terminales modernas). La barra de pestañas solo aparece con
   dos o más pestañas (como en el mockup gráfico, que no muestra pestañas). **Etapa 3.1:** se
   probó mostrarla siempre, pero el usuario no aprobó ese cambio visual y se revirtió (D64).
3. **Historial** se abre en una ventana propia (no en un menú emergente): la lista y la búsqueda
   necesitan más espacio que un menú y así no se pierde al hacer clic en la terminal.
   **Añadir** abre el menú de accesos rápidos (lista + «Nuevo acceso…»), no directamente el
   formulario: así el botón da acceso a los accesos sin fijar sin alargar la barra lateral.
4. **Esquinas inferiores de la ventana:** las dibuja el tema del sistema (Mint-Y); las superiores
   y todos los controles internos son redondeados.
5. Fuente: por defecto, la fuente monoespaciada del sistema (como GNOME Terminal); el mockup usa
   una tipografía ilustrativa. Configurable desde la Etapa 2.
6. **Etapa 2 — atajos sin asignar:** Historial, Proyectos y Accesos rápidos no tienen atajo por
   defecto. Las combinaciones libres que no chocan con GNOME Terminal ni con los programas de
   terminal son escasas; el usuario puede asignarlas.
7. **Etapa 2 — tema claro:** cambia la interfaz de NexoTerminal y la terminal, pero no el tema
   GTK global (regla del proyecto): la ventana de Preferencias y los diálogos siguen el tema del
   sistema. **Corregido en la 2.1** (D44): se usa la variante clara del tema solo en el proceso.
8. **Etapa 2.1 — NexoTerminal Classic:** sustituido, a petición del usuario, por el perfil
   tipográfico «CMD clásico» (D41). Tampoco hay `--profile classic` ni entrada de menú Classic.
9. **Etapa 2.1 — acciones nuevas sin atajo:** duplicar/renombrar pestaña, guardar la salida y
   abrir la carpeta en Nemo están en el menú contextual y son asignables en Preferencias.

## Etapas
Cada etapa tiene su informe de pruebas y su copia verificada en los registros internos.

1. Prototipo funcional — **aprobada**.
2. Personalización — **aprobada**.
2.1. Productividad e integración nativa — **aprobada**.
3. Validación, paquete e instalación local — **aprobada**.
3.1. Refinamiento de la experiencia de uso (0.3.0-beta.2), fuente de CMD clásico
     (0.3.0-beta.3) y barra de pestañas (0.3.0-beta.4) — **aprobada**.
3.2. Internacionalización completa (gettext, inglés original y español, selector de idioma;
     0.3.0-beta.6) y reinicio para aplicar el idioma (0.3.0-beta.7) — **aprobada** (ver
     [docs/i18n.md](docs/i18n.md)).
3.3. Auditoría previa a la publicación y versión 1.0.0 (ventana «Acerca de», avisos de
     licencias) — **aprobada e instalada localmente** (entonces en un repositorio privado).
3.4. Corrección de GitHub Actions, dependencia `librsvg2-common` y Wayland nativo —
     **completada**: CI n.º 4 correcta sobre el commit `be8d4d8`.
4. Publicación en GitHub — **completada** el 2026-12-11: repositorio público, Release y tag
   `v1.0.0` con el instalador `.deb` y su SHA-256.

## Próxima versión: propuestas para 1.1.0

Registradas tras el lanzamiento; **sin implementar**. Ninguna se empieza sin aprobación
expresa (trabajo por etapas). Recordatorio: el «CMD clásico» actual es solo un perfil
tipográfico (D41); estas propuestas serían una etapa nueva.

- Compatibilidad con órdenes de CMD.
- `DIR` detallado, con tamaños, tipos y atributos.
- Órdenes compatibles escritas indistintamente en mayúsculas o minúsculas.
- `COLOR` mediante nombres y códigos clásicos.
- Personalización gráfica de colores.
- `EDIT` con editor configurable.
- Evaluar `pyproject.toml`.
- Evaluar Ruff y la comprobación de tipos.
- Renombrar progresivamente las pruebas con nombres descriptivos.
- Evaluar un repositorio APT firmado de NexoAustral.

Descartado: `TYPE` no se incorporará.
