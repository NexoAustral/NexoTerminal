# Translations / Traducciones

NexoTerminal is written in **English** (the `msgid` strings in the source code); English
is the default interface language. Each other language is a GNU gettext catalog here.

| File | Purpose |
|---|---|
| `nexoterminal.pot` | Template: every interface text, extracted from `src/nexoterminal/*.py` |
| `es.po` | Spanish (second official language, complete) |
| `LINGUAS` | Languages that are compiled and installed |
| `update.sh` | Regenerates the template and merges it into each `.po` (`xgettext`, `msgmerge`) |
| `compile.sh [DEST]` | Compiles each `.po` into `DEST/<lang>/LC_MESSAGES/nexoterminal.mo` (`msgfmt --check`) |

```bash
sh po/update.sh          # after changing interface texts in the code
sh po/compile.sh         # → locale/ (used when running from source; not versioned)
```

Build-time tools only (package `gettext`); nothing extra is needed at run time.

Adding a language (no code changes): see [docs/i18n.md](../docs/i18n.md).

---

Español: el código está escrito en **inglés** (los `msgid`) y el inglés es el idioma
predeterminado. `es.po` es la traducción completa al español. Para añadir un idioma, ver
[docs/i18n.md](../docs/i18n.md).
