# Contribuir a NexoTerminal / Contributing

Gracias por tu interés. NexoTerminal es un proyecto de NexoAustral bajo **GPL-3.0-only**:
al enviar una contribución aceptas publicarla bajo esa licencia.

## Principios no negociables
- Python 3 + GTK 3 + VTE 2.91. Sin Electron, web ni dependencias nuevas sin discutirlo antes.
- Seguridad de la sesión: nunca enviar texto a un programa en primer plano ni a una petición
  de contraseña; insertar con `paste_text` (pegado protegido); ejecutar solo en estado `READY`.
- Nunca modificar `~/.bashrc`, el historial de Bash ni archivos del usuario fuera de
  `~/.config/nexoterminal` y `~/.local/state/nexoterminal`.
- Rendimiento: sin sondeos, temporizadores periódicos ni hilos; nada bloquea el hilo de GTK.
- Sin telemetría ni conexiones de red.
- Estilos solo con clases `nexo-*`; iconos SVG propios (24 px, trazo 1,8, `currentColor`).

## Flujo
1. Abre una incidencia describiendo el cambio antes de programarlo.
2. Un módulo por responsabilidad (ver `PROJECT.md`, en español). Cabecera SPDX en archivos nuevos:
   `# SPDX-License-Identifier: GPL-3.0-only`.
3. Textos de interfaz **en inglés** con `i18n._()` (son los originales); las traducciones
   están en `po/` (`sh po/update.sh`, traducir, `sh po/compile.sh`). Ver `docs/i18n.md`.
4. Ejecuta las pruebas (abren ventanas unos segundos; necesitan sesión gráfica o `xvfb-run`;
   las de clics reales usan un `Xephyr` privado y las de Wayland un `muffin` o `mutter`
   anidado; la lista completa de dependencias de prueba está en `.github/workflows/ci.yml`):
   ```bash
   python3 -m unittest discover -s tests -p "test_*.py" -v
   sh packaging/build-deb.sh
   ```
5. No modifiques pruebas existentes para que pasen: corrige el código o explica por qué la
   prueba era incorrecta.

## Contributing (English)
Open an issue first, keep the safety principles above, add tests, run the full suite and
write new UI strings in English marked with `_()` (translations live in `po/`, see
`docs/i18n.md`). Building and the tests need `gettext` (`msgfmt`); run `sh po/compile.sh`
before the tests. Contributions are accepted under GPL-3.0-only.
