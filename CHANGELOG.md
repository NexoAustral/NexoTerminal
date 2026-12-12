# Registro de cambios

Formato basado en *Keep a Changelog*. Versionado semántico.

## [Sin publicar] — Propuestas para 1.1.0

Registradas tras el lanzamiento de 1.0.0; **ninguna está implementada todavía** y cada una
requiere aprobación antes de empezar.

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

## [1.0.0] — 2026-12-11 — Primera versión oficial

Publicada en GitHub (repositorio público NexoAustral/NexoTerminal): Release y tag `v1.0.0`
sobre el commit `be8d4d8`, con el instalador `nexoterminal_1.0.0_all.deb` y su archivo
`nexoterminal_1.0.0_all.deb.sha256`; la CI (ejecución n.º 4) terminó correctamente.

Parte de la 0.3.0-beta.7 aprobada (copia completa e instalador conservados). Sin cambios en
las funciones ni en el diseño aprobados, salvo lo indicado.

### Añadido
- Ventana **Acerca de NexoTerminal** (Configuración → «Acerca de NexoTerminal»), con el diálogo
  nativo de GTK: icono, nombre, versión (tomada del programa), descripción, aviso de
  independencia respecto de IBM y de VileR, copyright, enlaces a <https://nexoaustral.tech> y
  al código fuente, créditos de la fuente **PxPlus IBM EGA 8x14** (VileR, *The Ultimate
  Oldschool PC Font Pack*, CC BY-SA 4.0, procedencia histórica IBM EGA 1984) y, en
  «Licencia», los textos completos de la GPL-3.0 y de la CC BY-SA 4.0. Los enlaces se abren
  en el navegador predeterminado solo al pulsarlos. Traducida al español. Sin iconos nuevos en
  la barra lateral ni cambios en la ventana principal.
- `NOTICE.md` y `THIRD_PARTY_LICENSES.md` (avisos, procedencia y licencia completa de la
  fuente); el paquete instala además el texto completo de la GPL-3.0
  (`/usr/share/doc/nexoterminal/LICENSE`).
- Capturas públicas reales (`docs/screenshots/`, inglés y español), sin datos personales.
- Pruebas: `tests/test_about.py` y `tests/integracion_acerca.py` (ventana real en inglés, en
  español y desde el paquete extraído), avisos legales en el `.deb` y ausencia de datos
  personales en los archivos publicables.

### Corregido
- La vista previa de esquemas de colores mostraba su prompt de ejemplo en español
  («usuario@equipo:~/proyecto») con la interfaz en inglés; ahora sigue el idioma de la
  interfaz («user@computer:~/project»).
- Paquete: depende explícitamente de `librsvg2-common` (cargador SVG de los iconos), que GTK
  solo recomienda; sin él, una instalación sin recomendados no dibujaba los iconos.
- Sugerencias: dejaban de aparecer cuando la orden escrita ocupaba más de una fila visual
  (ajuste de línea, p. ej. con un prompt largo). Ahora se reconstruye la línea lógica desde
  el final del prompt; una orden realmente multilínea (prompt secundario) sigue sin
  sugerencias.
- Wayland nativo: GTK no permite leer ni fijar la posición de una ventana; NexoTerminal ya
  no guarda la posición (0, 0) que devuelve GTK y conserva la guardada en X11.

### Pruebas e integración continua
- GitHub Actions: dependencias de ejecución, compilación y prueba separadas; Python del
  sistema; petición de contraseña de sudo real y controlada; Firefox aislado; fuentes CJK;
  `actions/checkout@v7` y `actions/upload-artifact@v7` (Node.js 24).
- Pruebas corregidas: privacidad en un clon, sudo (indicador y pestaña correctos), htop
  (espera a su interfaz y diagnóstico), icono desde el paquete extraído (como una
  instalación real), requisito de una fuente CJK y diagnóstico de Firefox.
- Nueva suite Wayland nativa (`test_wayland.py`, `integracion_wayland.py`,
  `apoyo_wayland.py`) en un compositor anidado y aislado, con teclado real.

### Documentación
- README en inglés y en español: capturas, compatibilidad verificada (solo Linux Mint 22.3),
  compilación del paquete, créditos de VileR y licencias de terceros.
- `CREDITS.md`, `debian/copyright`, `PROCEDENCIA.md` y el manual documentan la procedencia
  histórica de la fuente y la incertidumbre sobre los diseños originales de IBM, sin
  afirmaciones jurídicas no verificadas. `SECURITY.md`: versiones con soporte 1.0.x.
- Cabeceras SPDX en iconos, estilos, metadatos, acciones de Nemo y plantillas de GitHub.
- La CI compila las traducciones antes de las pruebas.
- Tras la publicación: README en inglés y en español con insignias de CI, última versión y
  licencia; instalación recomendada desde GitHub Releases con verificación SHA-256 y
  compilación desde el código fuente como alternativa.

## [0.3.0-beta.7] — 2026-12-09 — Etapa 3.2: reinicio para aplicar el idioma

### Cambiado
- Preferencias → Interfaz → Idioma: al elegir un idioma distinto del activo aparece, justo
  debajo del selector, un aviso amarillo con icono («Es necesario reiniciar para aplicar el
  idioma seleccionado.») y un botón verde **Reiniciar ahora** con icono de reinicio. Volver a
  elegir el idioma activo los oculta. La elección se sigue guardando sola. Sustituye a la nota
  anterior («Reinicie NexoTerminal…»); sin ventanas emergentes nuevas.
- **Reiniciar ahora** reinicia NexoTerminal de forma ordenada: con programas en marcha pide
  confirmación (como al cerrar una ventana; cancelar no cierra nada), cierra todas las
  ventanas con el procedimiento habitual (SIGHUP y espera a cada proceso) y vuelve a abrir
  NexoTerminal con los mismos argumentos y el entorno regional original.

### Corregido
- **Idioma de una instalación nueva tras cerrar la ventana (defecto de la beta.6):** sin
  `preferences.json`, el `window.json` que se escribe al cerrar (o los accesos y favoritos)
  hacía que el siguiente arranque tomara una instalación nueva por una anterior a la Etapa
  3.2 y la mostrara en español. Ahora, cuando NexoTerminal escribe esos datos y aún no existe
  `preferences.json`, deja constancia del idioma decidido (inglés en una instalación nueva,
  español en una actualización). Al iniciar sigue sin escribirse nada. Quien haya usado la
  beta.6 sin cambiar ninguna preferencia verá la interfaz en español; se cambia en
  Preferencias → Interfaz → Idioma.

### Añadido
- Pruebas: `tests/integracion_reinicio.py` (aviso y botón de extremo a extremo con el
  `main()` real y `exec`, en Xephyr) y `RelaunchCommandTest`.

## [0.3.0-beta.6] — 2026-12-09 — Etapa 3.2: internacionalización y paquete

Parte de la beta.5 aprobada (referencia funcional y visual; copia completa e instalador
conservados). Sin funciones nuevas ni cambios visuales.

### Añadido
- **Inglés como idioma original y predeterminado** de la interfaz; **español** como segundo
  idioma oficial, completo y con los textos aprobados de la beta.5 sin cambios.
- GNU gettext: `po/nexoterminal.pot` (482 textos), `po/es.po`, `po/update.sh`,
  `po/compile.sh`. Los catálogos se compilan al construir el paquete y se instalan en
  `/usr/share/nexoterminal/locale`. Sin dependencias nuevas en ejecución.
- Preferencias → Interfaz → **Idioma**: English (predeterminado), Español, Idioma del sistema
  (inglés si no hay traducción). Se guarda y se aplica al reiniciar; un aviso lo explica y no
  se cierra nada.
- `nexoterminal --help` en el idioma elegido, también los textos propios de GLib/GTK, sin
  escribir nada.
- `docs/i18n.md` (arquitectura, compilación y cómo añadir idiomas), `README.es.md`.
- Pruebas: `tests/test_i18n.py` (catálogos, idioma, preferencias, migración, importación,
  datos del usuario, paquete) y `tests/integracion_i18n.py` (aplicación real en un Xephyr
  privado, cuatro arranques: inglés, español, sistema en español, sistema en alemán → inglés).

### Cambiado
- Preferencias versión 5 (`migrate_v4`): quien actualiza desde una versión anterior conserva
  la interfaz en español (copia `preferences.json.v4.bak`); una instalación nueva empieza en
  inglés sin escribir nada.
- `README.md` pasa a estar en inglés (documentación principal); el español, en `README.es.md`
  (sustituye a `README.en.md`).
- Entrada de Nemo «Open in NexoTerminal» / «Abrir en NexoTerminal» según el idioma del
  escritorio.
- Los accesos y favoritos de ejemplo se muestran en el idioma de la interfaz mientras no se
  renombran; los nombres personalizados nunca se traducen.

### Corregido
- La ayuda emergente de los botones Proyectos, Accesos rápidos y Configuración de la barra
  lateral y la de los accesos fijados seguían el texto guardado en lugar del idioma actual
  (detectado por la nueva prueba de interfaz).

### Garantías
- Los programas de la terminal reciben el entorno regional original (`LANG`, `LANGUAGE`,
  `LC_*`): comprobado con el shell real en cada idioma.
- Sin cambios en diseño, iconos, barra lateral, pestañas, selectores, esquemas, prompt,
  fuente PxPlus IBM EGA 8x14, autocompletado, portapapeles ni pegado.

## [0.3.0-beta.5] — 2026-12-09 — Correcciones funcionales (instalador generado en la Etapa 3.2)

### Corregido
- **Prompt:** los cambios de Preferencias llegan también a las pestañas ya abiertas, por una
  FIFO privada que Bash lee solo con órdenes internas (nada se evalúa; Bash nunca se bloquea).
  El prompt visible se **redibuja al momento** si Bash espera en su prompt principal, incluso
  con una orden a medio escribir (se conservan el texto, el cursor, `$?` y el historial; no se
  ejecuta nada). Con un programa, contraseña, prompt secundario, Ctrl+R o pegado de varias
  líneas no se envía nada y se aplica en el siguiente prompt. Antes solo llegaba a las
  pestañas nuevas.
- **Paletas ANSI:** los 16 indicadores muestran la paleta elegida (antes, siempre la del
  tema) y editar un color parte de los colores mostrados. VTE ya aplicaba cada paleta; el
  cambio apenas se notaba porque el texto normal y el prompt no usan la paleta (de ahí los
  esquemas completos).

### Cambiado
- **Esquemas de colores** en lugar del selector de paleta ANSI y de los colores sueltos: Nexo
  Dark, Nexo Light, Dracula, Solarized Dark/Light, Nord, Retro Green, CMD Clásico y
  Personalizado. Cada uno fija fondo, texto, cursor, selección, 16 colores ANSI, colores de los
  perfiles de prompt predefinidos y de las sugerencias. Aplicación inmediata en todas las
  pestañas; vista previa compacta; editar un color pasa a «Personalizado». Tema de interfaz,
  esquema y tipografía son independientes.
- Preferencias versión 4: migración automática (`migrate_v3`) de los colores y paletas
  anteriores a un esquema equivalente, con copia `preferences.json.v3.bak`.
- **Selectores de Preferencias:** un clic abre la lista y soltar el botón ya no la cierra.
  GTK 3 la cerraba si el puntero se movía 1 px durante el clic (ratones de alta frecuencia).

### Cambiado (portapapeles)
- **Pegado directo**: se retira la ventana de confirmación al pegar varias líneas y su opción
  de Preferencias. Bash recibe el pegado entre corchetes (nada se ejecuta hasta pulsar Intro);
  el texto no se modifica ni se añade Intro. La clave antigua
  `clipboard.confirm_multiline_paste` se ignora al cargar y desaparece al guardar.
- **Portapapeles**: verificado, sin cambios de mecanismo. Se usa CLIPBOARD de GTK/X11 y la
  selección con el ratón solo afecta a PRIMARY. Lo copiado se conserva al cerrar la pestaña o
  la ventana de origen (VTE entrega el texto a GTK). Al salir, GTK lo cede al gestor del
  sistema (`CLIPBOARD_MANAGER`, `csd-clipboard` en Cinnamon).

### Añadido
- `integracion_desplegables`: el paso de arrastre espera a que la lista se abra (hasta 2 s) en
  lugar de 0,35 s fijos (fallo intermitente de la prueba, no del programa).
- Pruebas: `test_portapapeles.py` e `integracion_portapapeles.py` (portapapeles X11 real en un
  Xephyr privado, con atajos y clics reales, Firefox y xed aislados, y reinicio).
- Pruebas: `test_beta5.py` (unitarias: esquemas, migración, redibujado), `integracion_beta5.py`
  (Bash/VTE reales: prompt inmediato, los 8 esquemas medidos en píxeles en todas las pestañas,
  personalizado, independencia, persistencia en dos fases con reinicio) e `integracion_desplegables.py` (clics X reales en un Xephyr privado).
- `tests/probar-desde-fuente.sh`: ejecución desde el código con configuración aislada.

### Sin cambios
- Diseño visual (aprobado en la beta.4), tipografía de CMD clásico, autocompletado.

## [0.3.0-beta.4] — 2026-12-09 — Barra de pestañas según el diseño aprobado

### Corregido
- «+» y «▾» aparecen inmediatamente después de la última pestaña (antes, en el extremo
  derecho: `Gtk.Notebook` coloca ahí sus *action widgets*). Barra de pestañas propia,
  diferenciada, con pestañas de ancho fijo y la activa unida a la salida, según la imagen
  de referencia aprobada. El menú muestra «Nueva pestaña Ctrl+T» y «Nueva ventana
  Ctrl+Shift+N» (atajos vigentes) y se abre alineado con «+».
- Diseño aprobado por el usuario el 2026-12-09 como **referencia visual definitiva**
  (capturas de revisión 08–11 de la Etapa 3.1). Sin otros cambios.

## [0.3.0-beta.3] — 2026-12-08 — Fuente de CMD clásico

### Añadido
- Fuente **PxPlus IBM EGA 8x14** (*The Ultimate Oldschool PC Font Pack* v2.2, VileR,
  CC BY-SA 4.0), elegida por el usuario, incluida sin modificar con su `LICENSE.TXT`
  original, `README.TXT` y `PROCEDENCIA.md`. **No** está bajo la GPL-3.0-only.
- `fonts.py`: registra la fuente solo para el proceso de NexoTerminal (fontconfig, sin
  instalarla en `/usr/share/fonts` ni en `~/.local/share/fonts`).

### Cambiado
- El perfil «CMD clásico» usa exclusivamente esa fuente, en todo el terminal. Tamaño en
  píxeles absolutos, múltiplos del tamaño nativo (carácter de 8×14, 16×28… px), sin suavizado.
- En ese perfil la negrita se muestra con el color brillante (sin negrita simulada).
- Se mantiene el diseño aprobado de la interfaz (barra de pestañas solo con 2+ pestañas;
  «+» en la barra lateral con una sola).

### Pendiente
- Revisión jurídica de los diseños originales de IBM antes de cualquier publicación.

## [0.3.0-beta.2] — 2026-12-08 — Etapa 3.1: refinamiento de la experiencia de uso

### Corregido
- **Limpiar pantalla** ahora borra también el historial de desplazamiento, como `clear`
  (antes el contenido solo «subía» porque VTE guarda la pantalla borrada). Sigue actuando
  solo en el prompt del shell: nada llega a `sudo`, `ssh`, `read -s` ni a programas
  activos, y el historial de órdenes de Bash no se toca. Si no es seguro, la barra de
  estado lo explica.
- **Preferencias e Historial** mostraban la ventana sin barra de título ni botón de cierre
  (la barra se creaba pero nunca se mostraba). Ahora tienen título y botón de cierre;
  Preferencias y la ayuda de atajos añaden un botón «Cerrar». Escape sigue funcionando.

### Añadido
- **Ctrl+T** abre una pestaña nueva en el prompt; con un programa en primer plano la tecla
  llega a ese programa (nano, vim…). Ctrl+Mayús+T y Ctrl+Mayús+N se mantienen.
- Botón **«+»** visible siempre sin alterar el diseño aprobado: con una pestaña es el primer
  botón de la barra lateral (icono «+»); con dos o más, la barra de pestañas muestra «+» y un
  selector «Nueva pestaña Ctrl+T / Nueva ventana Ctrl+Mayús+N». Las sesiones nuevas heredan
  el directorio actual.
- Estructura de traducción ES/EN: `po/en.po` (parcial, 28 textos), `po/LINGUAS` y prueba de
  validación. La traducción completa es la Etapa 3.2.
- Perfil **CMD clásico**: píxeles definidos (sin suavizado y a tamaños enteros para las
  fuentes VGA 8×16). Se aplica a todo el contenido del terminal.
- `tests/diag_desplegables.py`: diagnóstico manual de los selectores desplegables.
- Pruebas de regresión de la Etapa 3.1 (`tests/test_etapa31.py`, `integracion_etapa31.py`).

### Cambiado
- «Limpiar pantalla e historial» pasa a llamarse **«Eliminar historial de desplazamiento»**
  y solo borra el historial (la pantalla no cambia).
- Se retira el prompt **«CMD retro»** (rutas ficticias `C:\…`). Las preferencias se migran
  solas (formato 3): quien lo usaba vuelve a su prompt original.
- El paquete declara `python3-gi-cairo`, que ya era necesaria.

## [0.3.0-beta.1] — 2026-12-08 — Etapa 3: validación, paquete e instalación local

### Añadido
- Paquete Debian reproducible `dist/nexoterminal_0.3.0~beta.1_all.deb`
  (`packaging/build-deb.sh`):
  - orden `nexoterminal`, entrada de menú bilingüe e icono propio;
  - metadatos AppStream y página de manual;
  - acciones de Nemo «Abrir en NexoTerminal».
- Licencia **GPL-3.0-only** (texto oficial completo), cabeceras SPDX y auditoría de
  licencias (`CREDITS.md`).
- `README.en.md`, `CONTRIBUTING.md`, `SECURITY.md`, plantillas de incidencias y flujo de
  GitHub Actions (preparados; no publicados).
- Validación funcional con Bash real: Tab, git, ssh, sudo, nano, vi, procesos largos, varias
  pestañas, redimensionado, Unicode, enlaces simbólicos y cierre de sesiones activas.
- `tests/soak.py`: prueba de sesión prolongada.

### Corregido (auditoría)
- «Limpiar pantalla» podía enviar Ctrl+L a una lectura del propio shell (`read -s`) y
  añadirlo a la contraseña. Ahora solo se envía cuando readline espera una orden.
- La contraseña de sudo 1.9 (modo raw sin eco) se clasificaba como «programa». Ahora se
  reconoce como contraseña y no se envía nada, ni siquiera con confirmación.
- `TerminalView.insert_text` escribía con `feed_child`; ahora usa el pegado protegido.
- Canal con Bash: se exige un directorio propio, sin enlaces y 0700 (respaldo en `/tmp`
  sin `$XDG_RUNTIME_DIR`). Se cierran los descriptores si falla la apertura.
- La ventana se identifica como `tech.nexoaustral.NexoTerminal` (WM_CLASS), con su propio
  icono: Cinnamon la asocia a su lanzador y permite fijarla al panel.

### Cambiado
- NexoTerminal se niega a ejecutarse como root.

## [0.2.1] — 2026-12-08 — Etapa 2.1: productividad e integración nativa

### Añadido
- **Integración con Bash** solo en las sesiones de NexoTerminal (`--rcfile` propio que lee
  `~/.bashrc` sin modificarlo; avisos por FIFO privada, sin sondeo).
- **Autocompletado**: texto predictivo gris y menú compacto (historial, órdenes del `PATH`,
  alias, funciones, archivos y carpetas). → / Fin / Ctrl+→ / ↓ / Intro / Esc. Nunca ejecuta;
  nada durante contraseñas ni programas interactivos; Tab sigue siendo de Bash.
  Preferencias → Autocompletado.
- **Prompt configurable** (Preferencias → Prompt): seis perfiles, textos validados, colores,
  símbolo, una o dos líneas, vista previa y restaurar el original.
- **Perfil tipográfico «CMD clásico»** (Preferencias → Apariencia).
- **Barra de estado** inferior con mensajes breves e información de la sesión.
- Menú contextual: duplicar pestaña, renombrar pestaña (también doble clic), abrir la
  carpeta en Nemo y guardar la salida como TXT.
- `packaging/`: entrada de menú validada, icono y acciones de Nemo (sin instalar).
- Preparación para publicación: `.gitignore`, `CREDITS.md`, `i18n.py` + `po/`.

### Cambiado
- La disponibilidad (`readiness`) usa el prompt comunicado por Bash cuando hay integración:
  reconoce prompts poco convencionales y el prompt que sigue a una salida sin salto de línea.
- Las ventanas propias (Preferencias, diálogos) usan la variante clara del tema GTK con el
  tema claro, solo dentro de NexoTerminal.

### Corregido
- Las ventanas propias seguían oscuras con el tema claro (desviación 7 de la Etapa 2).

### Descartado a petición del usuario
- Interfaz «NexoTerminal Classic» independiente y `--profile classic`: sustituidos por el
  perfil tipográfico «CMD clásico».

## [0.2.0] — 2026-12-08 — Etapa 2: personalización

### Añadido
- **Preferencias** (Ctrl+, o Configuración → Preferencias…): ventana GTK nativa con las
  secciones Apariencia, Terminal, Atajos, Interfaz, Accesos rápidos y Favoritos. Los cambios
  se aplican al instante en todas las ventanas.
  - Apariencia: tema oscuro/claro/sistema, fuente y tamaño, colores de texto y fondo, paleta
    ANSI (Tango, Solarized, Linux o personalizada de 16 colores), color, forma y parpadeo del
    cursor, negrita brillante y opacidad (solo si el escritorio tiene composición).
  - Terminal: directorio inicial, líneas de desplazamiento (o ilimitadas), timbre,
    confirmación al cerrar, pestañas nuevas (directorio y posición), portapapeles
    (copiar al seleccionar, pegar con el botón central, confirmar pegado de varias líneas).
  - Atajos configurables con detección de conflictos y de combinaciones que el terminal
    necesita (Ctrl+letra, Alt+letra, teclas sin modificador).
  - Interfaz: barra lateral visible, a la izquierda o a la derecha, tamaño de iconos
    (16/20/24 px), herramientas visibles y su orden, pestañas siempre visibles, recordar
    tamaño, posición y maximización de la ventana.
  - Restaurar valores predeterminados (preferencias, accesos y favoritos por separado, con
    confirmación). Exportar e importar la configuración (JSON; importar nunca ejecuta nada).
- **Accesos rápidos** (botón +): menú compacto con formulario para crear, editar, duplicar,
  reordenar y eliminar accesos (nombre, descripción, icono, comando, directorio, modo,
  confirmación, fijar en la barra). Modos: insertar sin ejecutar (predeterminado), ejecutar en
  la terminal actual, pestaña nueva y ejecutar, pestaña nueva en un directorio.
  Siete ejemplos editables, todos en modo «insertar».
- **Disponibilidad de la sesión** (`readiness.py`): antes de escribir en una terminal se
  comprueba el modo del TTY, el proceso en primer plano y la línea del cursor. Se distinguen
  prompt listo, línea a medio escribir o prompt secundario, shell ocupado (funciones,
  `read`), petición de contraseña y programa interactivo. Ejecutar solo ocurre con el prompt
  listo; en una petición de contraseña nunca se escribe nada.
- **Proyectos** (carpeta): directorios favoritos con selector nativo, nombre editable,
  reordenar y eliminar; abrir en pestaña nueva, ir a él desde la sesión actual o insertar
  `cd`. Detecta rutas que no existen, sin permiso o en unidades no montadas; conserva las
  rutas lógicas (`/proyectos`) y nunca crea directorios.
- **Historial** (reloj): ventana de búsqueda sobre el historial del shell (`HISTFILE`),
  filtro de favoritos, copiar, insertar sin ejecutar y marcar favoritos. Solo lectura; oculta
  por defecto las líneas que parecen contener contraseñas o tokens.
- Persistencia XDG en `~/.config/nexoterminal/` (JSON versionado, escritura atómica, 0600),
  recuperación de archivos dañados (se apartan, nunca se borran) y migración de versiones.
  Geometría de la ventana en `~/.local/state/nexoterminal/window.json`.
- Tema claro (`assets/themes/light.json`) y 16 iconos SVG nuevos.
- 35 pruebas unitarias y 21 de integración nuevas.

### Cambiado
- La herramienta «Historial» abre una ventana propia; «Añadir» abre el menú de accesos.
- El texto insertado se envía como pegado entre corchetes (*bracketed paste*): nunca se
  ejecuta aunque contenga saltos de línea.
- Pegar texto de varias líneas pide confirmación (configurable).
- La batería de integración de la Etapa 1 usa una configuración temporal (no lee ni escribe
  la del usuario); sus comprobaciones no cambian.

### Corregido
- Cerrar una pestaña mientras su shell aún arrancaba dejaba ese shell huérfano.
- Avisos `Gtk-CRITICAL` al cerrar pestañas con historial de desplazamiento.

## [0.1.0] — 2026-12-06 — Etapa 1: prototipo funcional

### Añadido
- Ventana principal GTK3 con barra de título integrada (CSD) y tema oscuro NexoAustral.
- Motor `Vte.Terminal` con sesión Bash real por pestaña (PTY propio, `.bashrc` del usuario).
- Barra lateral plegable de 40 px con iconos vectoriales propios y ayudas emergentes:
  nueva terminal, limpiar, copiar, pegar, buscar, historial*, proyectos, añadir*, configuración.
  (*marcadores informativos de la Etapa 2).
- Pestañas: crear, cerrar (con confirmación si hay procesos), reordenar, cambiar con
  Ctrl+RePág/AvPág y Alt+1…9; la barra de pestañas solo aparece con dos o más.
- Directorio de trabajo independiente por pestaña; las nuevas heredan el de la actual.
- Limpiar pantalla seguro (Ctrl+L solo con el shell en reposo) y limpiar historial de
  desplazamiento (no toca la pantalla de programas activos).
- Copiar/pegar con el portapapeles del sistema; búsqueda con mayúsculas y expresiones regulares.
- Acceso a `/proyectos` y a la carpeta personal: abrir en pestaña nueva o insertar `cd`.
- Atajos de teclado de GNOME Terminal y diálogo de ayuda de atajos.
- Zoom de fuente por ventana (Ctrl +/−/0) y pantalla completa (F11).
- Menú contextual del terminal (respeta aplicaciones que capturan el ratón).
- Pruebas unitarias y de integración; script de medición comparativa con GNOME Terminal.
