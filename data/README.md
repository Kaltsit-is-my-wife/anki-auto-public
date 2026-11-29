# Data directory

Only public quality rules belong in this directory (`data/quality/`).

Personal learning data is intentionally excluded from the public repository and
the installable package:

- `data/master/`
- `data/accepted/`
- `data/deferred/`
- `data/reference/`
- `data/raw/`
- `runs/`
- `out/`
- `matieral/`

Keep them in a private data home and point the CLI at it:

```bash
ANKI_AUTO_HOME=/path/to/anki-auto-private anki-auto ...
# or
anki-auto --home /path/to/anki-auto-private ...
```
