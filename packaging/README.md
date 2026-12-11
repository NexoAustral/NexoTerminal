# Empaquetado e integración con Linux Mint

## Generar el paquete

```bash
sh packaging/build-deb.sh            # → dist/nexoterminal_<versión>_all.deb + .sha256
```

El paquete es **reproducible**: dos compilaciones del mismo árbol dan el mismo SHA-256.
Se construye con `dpkg-deb`, sin privilegios y sin herramientas adicionales.

## Contenido instalado (solo archivos propios)

| Ruta | Contenido |
|---|---|
| `/usr/bin/nexoterminal` | Enlace al lanzador |
| `/usr/share/nexoterminal/` | Programa (`src/`, `bin/`), recursos (`assets/`) y valores predeterminados (`config/`) |
| `/usr/share/applications/tech.nexoaustral.NexoTerminal.desktop` | Entrada del menú (System;TerminalEmulator), bilingüe, acción «Nueva ventana» |
| `/usr/share/icons/hicolor/scalable/apps/tech.nexoaustral.NexoTerminal.svg` | Icono de la aplicación |
| `/usr/share/metainfo/tech.nexoaustral.NexoTerminal.metainfo.xml` | Metadatos AppStream |
| `/usr/share/nemo/actions/nexoterminal-carpeta.nemo_action` | Nemo: «Open in NexoTerminal» / «Abrir en NexoTerminal» (según el idioma del escritorio) sobre una carpeta (`%F`) |
| `/usr/share/nemo/actions/nexoterminal-aqui.nemo_action` | Nemo: ídem en el espacio vacío (`%P`) |
| `/usr/share/nexoterminal/locale/<idioma>/LC_MESSAGES/nexoterminal.mo` | Traducciones (0.3.0-beta.6: `es`), compiladas desde `po/` al construir |
| `/usr/share/man/man1/nexoterminal.1.gz` | Página de manual |
| `/usr/share/doc/nexoterminal/` | `copyright` (DEP-5), README, CREDITS, registros de cambios |

`postinst` compila el bytecode de Python; `prerm` lo elimina. Ninguno de los dos toca datos
de usuarios. Dependencias de ejecución: `python3`, `python3-gi`, `python3-gi-cairo`,
`gir1.2-gtk-3.0`, `gir1.2-vte-2.91`, `gir1.2-pango-1.0`, `librsvg2-common` (cargador SVG de
GdkPixbuf para los iconos; en GTK solo es «Recommends») y `bash`, todas ya presentes en Linux
Mint 22.3. Sugeridos (no se instalan): `nemo` y `fonts-terminus`. Para compilar el paquete:
`dpkg-deb` y `gettext`. Las dependencias de las pruebas están en `.github/workflows/ci.yml`.

Las dos acciones de Nemo son la **misma** opción en sus dos contextos. No existe ninguna
variante «Classic»: CMD clásico es solo una tipografía en Preferencias. Nemo pasa la ruta
como un argumento independiente, así que espacios, comillas, `$`, Unicode y enlaces
simbólicos llegan intactos a `nexoterminal -d`. Se conserva la opción original «Abrir en
una terminal». GNOME Terminal sigue siendo la terminal predeterminada.

## Instalar y desinstalar

```bash
sudo apt install ./dist/nexoterminal_1.0.0_all.deb          # instalar o actualizar
sudo apt remove nexoterminal                                # desinstalar
```

`apt remove` borra solo los archivos del paquete. Las preferencias de cada usuario se
conservan en `~/.config/nexoterminal` y `~/.local/state/nexoterminal`. Para borrarlas
también (opcional, por usuario):

```bash
rm -rf ~/.config/nexoterminal ~/.local/state/nexoterminal
```

El paquete no crea archivos de configuración en `/etc`, así que `apt purge` equivale a
`apt remove`.

## Volver a la versión anterior

Con el `.deb` de la versión anterior (las betas no se publicaron; quien las tenga las
conserva localmente):

```bash
sudo apt install --allow-downgrades ./nexoterminal_<versión>_all.deb
```

La 1.0.0 no cambia el formato de las preferencias (sigue siendo el 5): volver a la beta.7 o a
la beta.6 conserva todo.

La beta.6 migra las preferencias al formato 5 (idioma de la interfaz) y guarda el archivo
anterior como `preferences.json.v4.bak` (o `.v3.bak` desde la beta.4). La beta.5 lee el
formato 5 sin problemas, pero si guarda algún cambio descarta la clave del idioma, que no
conoce; al volver después a la beta.6 la interfaz se abriría en inglés (se vuelve a elegir
Español en Preferencias → Interfaz → Idioma).

Al volver a una versión anterior a la beta.3, `apt` elimina también la fuente de CMD
clásico (era un archivo del paquete) y ese perfil vuelve a la aproximación vectorial.

La beta.2 migra las preferencias al formato 3 y guarda el archivo anterior como
`~/.config/nexoterminal/preferences.json.v2.bak`. La beta.1 lee el formato 3 sin rechazar
nada; para recuperar exactamente las preferencias previas, copie ese `.v2.bak` sobre
`preferences.json` con NexoTerminal cerrado.
