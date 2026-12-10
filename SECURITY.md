# Política de seguridad / Security policy

## Versiones con soporte
| Versión | Soporte |
|---|---|
| 1.0.x | Sí |
| 0.3.x (betas, no publicadas) | No: actualiza a 1.0.x |
| < 0.3 | No |

## Informar de una vulnerabilidad
No abras una incidencia pública. Usa **«Report a vulnerability»** (avisos de seguridad
privados de GitHub) en el repositorio <https://github.com/NexoAustral/NexoTerminal>.
Indica versión, distribución, pasos para reproducirlo e impacto. Responderemos lo antes
posible y publicaremos la corrección con crédito, si lo deseas.

## Qué nos interesa especialmente
- Texto que llegue a una contraseña o a un programa en primer plano sin acción del usuario.
- Ejecución de órdenes sin confirmación (accesos rápidos, sugerencias, importación).
- Inyección a través del prompt personalizado, nombres de directorios o acciones de Nemo.
- Fugas de historial sensible o del portapapeles.
- Problemas de permisos en `~/.config/nexoterminal` o en el canal con Bash
  (`$XDG_RUNTIME_DIR/nexoterminal`).

## Diseño
NexoTerminal no abre conexiones de red, no envía telemetría, no se ejecuta como root y no
modifica `~/.bashrc`. Ver `PROJECT.md` (decisiones D35–D47 y auditoría de la Etapa 3).

---
**English:** supported versions: **1.0.x** (the unpublished 0.3.x betas are not supported).
Please report vulnerabilities privately through GitHub Security Advisories ("Report a
vulnerability") in <https://github.com/NexoAustral/NexoTerminal>, not through public issues.
Include the version, distribution, steps to reproduce and impact.
