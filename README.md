# NexoTerminal

[![CI](https://github.com/NexoAustral/NexoTerminal/actions/workflows/ci.yml/badge.svg)](https://github.com/NexoAustral/NexoTerminal/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/NexoAustral/NexoTerminal)](https://github.com/NexoAustral/NexoTerminal/releases/latest)
[![License: GPL-3.0-only](https://img.shields.io/github/license/NexoAustral/NexoTerminal)](LICENSE)

A native, lightweight and modern terminal emulator for Linux by **NexoAustral**
(<https://nexoaustral.tech>), made for Linux Mint (Cinnamon). It uses the same engine as
GNOME Terminal (VTE) and adds a minimal tool sidebar, safe quick launchers, inline suggestions
that never execute anything, a configurable prompt and a status bar.

> Version 1.0.0. License: **GPL-3.0-only** (the bundled PxPlus font: CC BY-SA 4.0, see [Credits](#credits-and-third-party-licenses)).
> Español: [README.es.md](README.es.md).

## Screenshots

| | |
|---|---|
| ![Main window](docs/screenshots/en-main-window.png) | ![Quick launchers](docs/screenshots/en-quick-launchers.png) |
| ![Preferences: appearance](docs/screenshots/en-preferences-appearance.png) | ![Preferences: language](docs/screenshots/en-preferences-language.png) |
| ![About NexoTerminal](docs/screenshots/en-about.png) | ![About: credits](docs/screenshots/en-about-credits.png) |

Real screenshots of NexoTerminal 1.0.0 (Nexo Dark scheme). The prompt uses the
«Custom» profile with the visible names `user@nexoaustral`.

## Interface language

NexoTerminal is available in **English** (the original and default language) and **Spanish**.
Choose it in Preferences → Interface → **Language**: English (Default), Español or System
language (English is used when the system language has no translation). The choice is saved
at once and applied when NexoTerminal starts. While the selected language differs from the
active one, a yellow warning and a green **Restart now** button appear below the selector:
it restarts NexoTerminal in an orderly way (it asks first if programs are running, as when
closing a window). Nothing is closed until you press it.

- A new installation starts in English, whatever the system language is.
- Upgrading from an earlier version keeps the Spanish interface.
- The interface language never changes the system language or the locale environment
  (`LANG`, `LANGUAGE`, `LC_*`) of the programs running in the terminal.
- Translations use GNU gettext (`po/`); to add a language, see [docs/i18n.md](docs/i18n.md).

## Requirements and compatibility

- **Verified:** Linux Mint 22.3 (Cinnamon, X11) with Python 3.12, GTK 3.24, VTE 0.76 and
  Bash 5.2.
- **Wayland (native GTK backend, without XWayland):** the automated tests pass in an
  isolated Wayland compositor (Cinnamon's `muffin`, nested) with real keyboard input:
  shortcuts, menus, new windows, clipboard and primary selection with other Wayland
  clients, clipboard kept after closing, «Classic CMD» font, transparency and restart. **Not
  yet verified in a real Wayland desktop session.** Known differences: the window position
  is decided by the compositor (it is neither restored nor saved), and a window cannot take
  the focus by itself.
- **Not verified yet:** other distributions (including Ubuntu and Debian, which share the
  package format) and other desktops. Reports are welcome.
- Run time: `python3` (≥ 3.10), `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`,
  `gir1.2-vte-2.91`, `gir1.2-pango-1.0`, `librsvg2-common` (SVG icons)
  and `bash` (≥ 5.1), all already present on Linux Mint 22.3.
- Build time only: `dpkg-deb` and `gettext` (`msgfmt`).

## Download and install

The recommended way to install NexoTerminal is the `.deb` package published on
**[GitHub Releases](https://github.com/NexoAustral/NexoTerminal/releases/latest)**. Each
release includes the installer and its SHA-256 checksum file:

- `nexoterminal_1.0.0_all.deb`
- `nexoterminal_1.0.0_all.deb.sha256`

Download both files into the same folder, verify the checksum and install:

```bash
sha256sum -c nexoterminal_1.0.0_all.deb.sha256    # must print: nexoterminal_1.0.0_all.deb: OK
sudo apt install ./nexoterminal_1.0.0_all.deb
```

Do not install the package if the check does not print `OK`: download it again from the
Releases page. Use `apt` (not `dpkg -i`) so that the dependencies are installed
automatically. The package is built for Linux Mint 22.3; see
[Requirements and compatibility](#requirements-and-compatibility) for other systems.

### Alternative: build the package from source

The build needs no root privileges, uses an explicit list of files and is reproducible (two
builds of the same source produce the same file).

```bash
sh packaging/build-deb.sh                     # → dist/nexoterminal_1.0.0_all.deb
(cd dist && sha256sum -c nexoterminal_1.0.0_all.deb.sha256)
sudo apt install ./dist/nexoterminal_1.0.0_all.deb
```

### What the package installs

The package installs:
- the `nexoterminal` command;
- a menu entry (System Tools), which can be pinned to the Cinnamon panel;
- its own icon;
- the Nemo action «Open in NexoTerminal», on a folder or on the folder background;
- the translation catalogs.

It installs only its own files. GNOME Terminal stays installed and remains the default
terminal. NexoTerminal does not run as root: use `sudo` inside the terminal.

### Uninstall

```bash
sudo apt remove nexoterminal
```

Preferences (`~/.config/nexoterminal`, `~/.local/state/nexoterminal`) are kept. To delete
them: `rm -rf ~/.config/nexoterminal ~/.local/state/nexoterminal`.

## Run without installing

From the project folder (any location, any user):

```bash
sh po/compile.sh          # translations (without them the interface is shown in English)
./bin/nexoterminal
```

| Option | Effect |
|---|---|
| `-d DIR`, `--working-directory DIR` | Initial directory (default: the directory it is started from, or the one in Preferences) |
| `--separate` | Independent process (does not reuse a running instance) |
| `--version` | Shows the version |

Alternative: `PYTHONPATH=src python3 -m nexoterminal` (from the project folder).

## Autocompletion

While typing at the Bash prompt, suggestions appear from the history, the commands in `PATH`,
aliases and functions, and files and folders:

| Key | Effect |
|---|---|
| → or End (at the end of the line) | Accepts the grey predictive text |
| Ctrl+→ | Accepts only the next word |
| ↓ | Enters the menu; ↑/↓ to move |
| Enter or → (in the menu) | Types the chosen option (**does not run it**) |
| Esc | Closes the menu |
| Tab | Still Bash's normal completion |

Suggestions are never executed and do not appear during passwords, `sudo`, `ssh`, editors,
`htop`, Claude Code or any other program. History lines that look like they contain secrets
are excluded: this filter is **heuristic** and cannot guarantee it detects them all.
Configure it in Preferences → Autocompletion (predictive text and menu separately).

## Prompt

Preferences → Prompt: profiles Classic Linux, Minimal, NexoAustral, Custom and User’s
original (the one from `~/.bashrc`, the default). User and host shown, hidden or with another
visible name; full, short or current-folder path (always the real Linux path); colours, final
symbol and one or two lines, with a preview. It is only visual: it does not change the user,
host, permissions or `~/.bashrc`. New tabs show it when they open. In tabs already open, the
visible prompt is redrawn at once **only if Bash is waiting at its primary prompt**, even with
a half-typed command: the text and the cursor position are kept, nothing is executed, nothing
is added to the history and `$?` is preserved. With a running program, a password, a
secondary prompt (`>`), a Ctrl+R search or a multi-line paste, nothing is sent and the new
prompt appears at the next one.

## Colour schemes

Preferences → Appearance → Colors → **Color scheme**: Nexo Dark (default), Nexo Light,
Dracula, Solarized Dark, Solarized Light, Nord, Retro Green, CMD Clásico and Custom. Each
scheme defines background, text, cursor, selection, the 16 ANSI colours and the colours of the
predefined prompt profiles and suggestions. It applies at once to every open tab and is kept
after a restart; a compact preview shows the result. Changing one colour of a predefined
scheme switches to «Custom» with the other values unchanged. The interface theme, the terminal
scheme and the font profile are independent. Programs still choose their own ANSI colours;
NexoTerminal does not alter them. VTE 0.76 does not allow choosing the link colour.
Preferences from earlier versions (own colours or palette) are converted automatically into
an equivalent scheme.

## «Classic CMD» font profile

Preferences → Appearance → Font profile. It uses the bundled **PxPlus IBM EGA 8x14** font
(*The Ultimate Oldschool PC Font Pack*, VileR, **CC BY-SA 4.0**, not GPL; see `CREDITS.md` and
`assets/fonts/pxplus-ibm-ega-8x14/`) for the whole terminal content. The font is loaded only
inside NexoTerminal: it is not installed in the system and does not appear in other programs.

- The size is still configurable and snaps to the nearest exact multiple: 14 px characters
  (≈10.5 pt at 96 dpi), 28 px (≈21 pt), 42 px… so every design pixel covers whole screen
  pixels, without smoothing. With zoom (Ctrl++ / Ctrl+−), only 1×, 2× and 3× stay sharp.
- Bold is shown with the bright colour, as in the DOS console (the font has no bold, and
  synthetic bold looks blurry).
- Characters the font lacks (e.g. Japanese or emoji) are drawn with the system fonts. Bash,
  UTF-8 and the real paths do not change.
- Returning to the standard profile brings back the previous font.
- If the font cannot be loaded, Liberation Mono is used as an approximation.

## Status bar and other features

- Bottom bar (Preferences → Interface): short messages («Text copied», «Command sent to the
  terminal»…) for 3 configurable seconds and, on the right, the shell, UTF-8, the number of
  tabs and «Running» while the tab runs a command.
- Terminal context menu: copy, paste, find, clear, new tab, **duplicate tab** (same
  directory), **rename tab** (also by double-clicking the tab), **open the folder in Nemo**
  and **save output as…** (TXT, native file chooser).
- Mint and Nemo integration in `packaging/` (see its README).

## Sidebar

| Icon | Function |
|---|---|
| Terminal | New tab |
| Eraser | Clear screen (right-click: also the scrollback) |
| Copy / Paste | System clipboard |
| Magnifier | Find in the output (case and regular expressions optional) |
| Clock | Command history: search, copy, insert without running, favourites |
| Folder | Projects: favourite directories (new tab, go there or insert `cd`) |
| + | Quick launchers: your own commands (create, edit, duplicate, reorder, delete) |
| Gear | Zoom, collapse the sidebar, **Preferences…** (Ctrl+,), shortcuts and **About NexoTerminal** |

The sidebar collapses with the button on the left of the title bar or with **Ctrl+Shift+B**.
In Preferences → Interface it can be moved to the right, its icon size changed, and the tools
shown and their order chosen. Quick launchers marked «Show in the sidebar» appear as their own
icons in the sidebar (scrollable if there are many).

## Quick launchers: nothing runs by accident

| Mode | What it does |
|---|---|
| Insert without running (default) | Types the command on the line; you run it with Enter |
| Run in the current terminal | Only if the shell is waiting for commands with an empty line; otherwise it sends nothing and offers a new tab |
| Open a new tab and run | Opens a tab (in its directory, if any) and runs it when the shell is ready |
| Open a new tab in the folder | Opens the tab in the directory; a command, if any, is only inserted |

Before writing into a terminal, NexoTerminal checks its state:

- **Prompt ready:** inserting and running are allowed.
- **Half-typed line or secondary prompt (`>`):** inserting is allowed; running is not.
- **Busy shell or interactive program** (vim, ssh, htop, Claude Code…): inserting asks for
  confirmation and running is not allowed.
- **Password prompt** (sudo, `read -s`): nothing is ever sent.

Each launcher can ask for confirmation showing the exact command. Imported launchers that run
something always arrive with confirmation enabled. Nothing runs at startup.

## History

Reads the shell history file (`$HISTFILE`, usually `~/.bash_history`) **without modifying it**
and without logging keystrokes. Lines that look like they contain passwords or tokens are
hidden by default. Bash writes that file when each session closes, so commands from tabs that
are still open appear only after they close (Bash behaviour).

## Safe clearing

- **Clear screen** (Ctrl+Shift+L): like `clear`, it clears the screen **and** the tab's
  scrollback. It acts only if the shell is waiting for commands: what is typed on the line is
  kept and nothing is executed; Bash's command history is not touched. With a running program,
  `sudo`, `ssh` or a shell read (`read -s`) nothing is sent and the status bar explains why.
- **Clear scrollback** (Ctrl+Shift+K): deletes only what scrolled off the screen; it also
  works with a running program, without sending it anything or touching its screen.

## Copy and paste

- **Copy** (Ctrl+Shift+C or the sidebar button) uses the system clipboard (CLIPBOARD).
  **Paste** (Ctrl+Shift+V or the button) pastes directly, without confirmation and whatever
  the number of lines. The text is not modified and no Enter is added.
- At the Bash prompt the paste is bracketed: the lines stay on the command line and nothing
  runs until you press Enter. Programs receive the paste as in any terminal.
- Selecting with the mouse only changes the primary selection (PRIMARY, the middle-button
  one), never what was copied with Copy. The «Copy on select» option, off by default, also
  copies every selection to the clipboard.
- What was copied stays available when switching tabs or windows, when closing the source tab
  or window, when minimizing and in other applications. When NexoTerminal closes, GTK hands it
  to the system clipboard manager (`csd-clipboard` on Cinnamon), which keeps it until
  something else is copied. NexoTerminal does not store the clipboard on disk or keep a
  clipboard history.

## Shortcuts (GNOME Terminal compatible, configurable)

| Shortcut | Action |
|---|---|
| Ctrl+T or Ctrl+Shift+T | New tab (Ctrl+T only at the prompt: in nano, vim… the key goes to the program) |
| Ctrl+Shift+N | New independent window |
| Ctrl+Shift+W / Q | Close tab / window |
| Ctrl+Shift+C / V | Copy / Paste |
| Ctrl+Shift+F, G, H | Find, next, previous |
| Ctrl+Shift+L / K | Clear screen / clear scrollback |
| Ctrl+Shift+B | Show or hide the sidebar |
| Ctrl+, | Preferences |
| Ctrl+PgUp / PgDn | Previous / next tab |
| Ctrl+Shift+PgUp / PgDn | Move tab |
| Alt+1 … Alt+9 | Switch to tab N |
| Ctrl++ / Ctrl+− / Ctrl+0 | Zoom |
| F11 | Full screen |

History, Projects, Quick launchers and New Launcher have no default shortcut; they can be
assigned in Preferences → Keyboard Shortcuts. Repeated combinations and those that terminal
programs need (Ctrl+letter, Alt+letter, keys without a modifier) are rejected.

## Configuration

| File | Contents |
|---|---|
| `~/.config/nexoterminal/preferences.json` | Only the preferences that differ from the defaults |
| `~/.config/nexoterminal/launchers.json` | Quick launchers (created on the first change) |
| `~/.config/nexoterminal/favorites.json` | Favourite directories and commands |
| `~/.local/state/nexoterminal/window.json` | Window size and position (when it closes) |
| `$XDG_RUNTIME_DIR/nexoterminal/` | Temporary channels with Bash (FIFO, 0700; removed when the tab closes) |

The files are versioned JSON, with 0600 permissions and atomic writes. A damaged file is set
aside as `*.corrupto-DATE` (never deleted) and the defaults are used, with a notice.
NexoTerminal writes nothing until something is changed. To export or import the
configuration, use the buttons at the bottom of Preferences.

## Tests

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v   # opens windows for a few seconds
python3 tests/measure_performance.py 60                  # comparison with GNOME Terminal
python3 tests/snapshot.py /tmp/capture.png               # capture for visual review
```

The tests use a temporary configuration and history: they do not touch the user's. They need
a graphical session (or `xvfb-run`) and compiled translations (`sh po/compile.sh`); the suites
that click or restart the application run only inside a private `Xephyr` server, and the
Wayland suite inside a nested `muffin` or `mutter` compositor; they are skipped when those
programs are not installed.

## About NexoTerminal

Gear → **About NexoTerminal** opens the standard GTK window with the version, a short
description, the copyright, the links to <https://nexoaustral.tech> and to the source code,
the third-party credits and, under **License**, the full texts of the GPL-3.0 and of the
font's CC BY-SA 4.0 license. Links open in the default browser only when clicked.

## Privacy

No telemetry, no network connections of its own, no background services, no periodic
timers. It does not modify `~/.bashrc` or the Bash history.

## License

Copyright © 2026 NexoAustral. NexoTerminal's code, icons, themes and packaging files are free
software under the **GNU General Public License v3.0 only** (`GPL-3.0-only`, see
[LICENSE](LICENSE)).

## Credits and third-party licenses

- **PxPlus IBM EGA 8x14** font, used by the «Classic CMD» font profile: adaptation by
  **VileR**, from [The Ultimate Oldschool PC Font Pack](https://int10h.org/oldschool-pc-fonts/)
  ([readme](https://int10h.org/oldschool-pc-fonts/readme/)), licensed under
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and distributed unmodified
  with its original license and notices (`assets/fonts/pxplus-ibm-ega-8x14/`). It is **not**
  covered by the GPL.
- Its glyphs reproduce the character set of the IBM EGA adapter (1984). VileR's license
  covers the adaptation; the legal status of the original IBM designs may differ between
  countries and has not been established. NexoTerminal is an independent project, not
  affiliated with, sponsored or endorsed by IBM or by VileR.
- Details: [NOTICE.md](NOTICE.md), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) and
  [CREDITS.md](CREDITS.md).

Third-party components and fonts:
[CREDITS.md](CREDITS.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md). Security:
[SECURITY.md](SECURITY.md).

Technical decisions: [PROJECT.md](PROJECT.md) (Spanish) · Translations:
[docs/i18n.md](docs/i18n.md) · Packaging: [packaging/README.md](packaging/README.md) (Spanish) ·
Changes: [CHANGELOG.md](CHANGELOG.md) (Spanish).
