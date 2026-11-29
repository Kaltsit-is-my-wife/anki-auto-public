# anki-auto

**English** | [简体中文](README.zh-CN.md)

Abbreviation: **AA** (Anki Auto).

Turn two weekly Eudic vocabulary-book CSV exports into personalized real-exam
Anki cards, with a human review gate for uncertain LLM decisions.

```text
CSV → inspect → plan → candidates → draft (LLM) → accept/review
    → build → verify → master merge
```

The deterministic rules, candidate allocation, card formatting, deduplication,
deferred queue, and validation are code. The LLM chooses meanings and examples
only from the supplied candidates. `accepted.json` is the source of truth; the
Anki txt and the master table are derived artifacts.

> Status: `v0.1.0` is released on GitHub. The CLI is the current interface; a
> React + Tauri GUI is planned.

## CLI overview

All commands accept `--home DIR`; real personal data should use the private
home (or `ANKI_AUTO_HOME`).

| Command | Purpose |
|---|---|
| `anki-auto init` / `doctor` / `config` | Create/check/inspect the data home |
| `anki-auto corpus inspect` / `build` | Inspect or rebuild the private dictionary corpus |
| `anki-auto lookup WORD` | Show CET examples, Collins senses, and existing master records |
| `anki-auto notebook add/list/stats/remove` | Manage the deferred word notebook |
| `anki-auto weekly --cet ... --collins ...` | Full weekly batch: draft, review, build, verify, merge |
| `anki-auto review --batch ...` | Interactive review queue |
| `anki-auto draft` / `accept` / `build` / `verify` | Individual pipeline stages |
| `anki-auto gui` | Local tkinter demo window |

`lookup` is currently data-only (M2); LLM selection/build/export for lookup is
M3/M4. See [Local dictionary corpus and lookup](#local-dictionary-corpus-and-lookup).

## Requirements

- Python 3.11+
- An API key for the configured OpenAI-compatible LLM endpoint (DeepSeek Flash
  by default)

## Install from a release

Download the wheel or sdist from the
[GitHub Releases page](https://github.com/Kaltsit-is-my-wife/anki-auto-public/releases)
and install the wheel:

```bash
python -m pip install anki_auto-0.1.0-py3-none-any.whl
```

Then run `anki-auto init`, `anki-auto doctor`, and point `--home` or
`ANKI_AUTO_HOME` at your data directory. PyPI publishing is not enabled yet.

## Install for development

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1
# Windows Git Bash
source .venv/Scripts/activate
# Linux / macOS
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env
```

Put `LLM_API_KEY` in `.env` (or set it in the environment). Never commit `.env`.
After activation, the `anki-auto` console script is available. Without
activation, use `python -m anki_auto`.

Repository-root launchers also work during development:

```bash
./anki-auto ...          # Git Bash
.\anki-auto.bat ...      # cmd / PowerShell
python -m anki_auto ...  # any shell, after activation
```

## Data home

By default, a source checkout uses the repository root as its data home; an
installed build uses the platform user-data directory. Override it with:

```bash
anki-auto --home /path/to/data ...
# or
ANKI_AUTO_HOME=/path/to/data anki-auto ...
```

A home contains:

```text
home/
├─ .env
├─ data/
│  ├─ master/master.csv
│  ├─ accepted/{batch}/accepted.json
│  ├─ deferred/deferred.json
│  └─ raw/{batch}/input/
├─ runs/{batch}/             # drafts, review.json, reports, LLM cache
├─ out/{batch}/              # Anki txt
└─ notebook/notebook.json    # deferred word notebook (not the fact source)
```

When using a public checkout, keep personal data outside the repository:

```bash
ANKI_AUTO_HOME=/path/to/anki-auto-private anki-auto ...
```

Only public quality rules belong in the repository under `data/quality/`.

## Local dictionary corpus and lookup

M1 builds a private, read-only SQLite corpus from the Eudic `.eudic` and Collins
`.mdx` dictionaries. M2 adds a word lookup that shows the parsed CET examples,
Collins senses, and any existing master record.

### Build the corpus

```bash
anki-auto --home /path/to/anki-auto-private corpus inspect
anki-auto --home /path/to/anki-auto-private corpus build
```

- `corpus inspect` scans and samples the dictionaries without building.
- `corpus build` writes `home/corpus/corpus.sqlite` and rebuilds the whole
  corpus; it does not perform a partial per-dictionary build.
- Reports are written to `home/corpus/inspect_report.json` and
  `home/corpus/build_report.json`.

Expected layout:

```text
home/
├─ dictionaries/
│  ├─ cet/       # Eudic .eudic
│  └─ collins/   # .mdx + .mdd (.mdd ignored)
└─ corpus/
   └─ corpus.sqlite
```

The corpus and dictionary files stay private and are never committed. MDX
reading uses the bundled independent reader; there is no `mdict-utils`
dependency. `ANKI_AUTO_DICTIONARIES` can point at a different dictionary root.

### Look up a word

```bash
anki-auto --home /path/to/anki-auto-private lookup implicit
anki-auto --home /path/to/anki-auto-private lookup implicit --json
```

The human output groups:

- CET exam examples with source, English, and Chinese translation;
- Collins senses with part of speech and Chinese meaning;
- existing master records for the word, if any.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | word found |
| `1` | word not found, or corpus/configuration error |

Useful notes in the output:

- `master_exists`: the word is already in the master; M3 will report it and stop
  by default, with `--force` to reprocess.
- `matched_variant:...`: a conservative inflection fallback was used.
- `not_in_corpus`: no CET or Collins record was found.

**M2 scope**: lookup is data-only. It does not call the LLM, build cards, or
export Anki yet. Lookup does **not** add the word to the notebook automatically.

### Notebook (M3a)

Use the notebook to defer LLM processing. Add words explicitly:

```bash
anki-auto --home /path/to/anki-auto-private notebook add implicit metric
anki-auto --home /path/to/anki-auto-private notebook list
anki-auto --home /path/to/anki-auto-private notebook list --status pending --json
anki-auto --home /path/to/anki-auto-private notebook stats
anki-auto --home /path/to/anki-auto-private notebook remove metric
```

- Storage: `home/notebook/notebook.json`; it is an input list, not the fact
  source.
- Statuses: `pending`, `review_pending`, `processed`, `skipped`, `deferred`,
  `failed`.
- `notebook list` / `stats` are the read-only query/statistics entry points.
- `notebook process` is **M3b**. It will process pending entries through the
  existing per-word LLM pipeline (one call per word), then review/build/verify.
  It is not implemented yet.

M3 will send all deduplicated CET examples and Collins senses to the existing
LLM decision/review/build pipeline, with no manual CET/Collins picker. M4 will
add Anki export; export does not merge the master unless `--merge` is explicit.

Troubleshooting:

- Missing corpus: run `corpus build` first.
- Missing word: check spelling; derived forms that are not dictionary headwords
  are reported as missing.
- Windows console mojibake: prefix `PYTHONUTF8=1`, or redirect `--json` output to
  a UTF-8 file.

## First-time setup

```bash
anki-auto init       # create the home, empty master table, directories
anki-auto doctor     # check Python, home, prompts, master, API key, tkinter
anki-auto config     # print effective paths and non-secret settings
```

`doctor` and `config` also accept `--json`.

## Weekly workflow

```bash
anki-auto weekly \
  --cet "四六级.csv" \
  --collins "科林斯.csv" \
  --batch 2026-12-05
```

`weekly` is the primary command; `auto` is an alias. `--batch` is optional and is
inferred from the filenames when omitted.

If some decisions need human review, the command exits with code `3`, writes
`runs/{batch}/review.json`, and does **not** build cards or update the master.
Review the queue:

```bash
anki-auto review --batch 2026-12-05
anki-auto review --batch 2026-12-05 --list   # read-only overview
```

Then continue:

```bash
anki-auto auto --resume --batch 2026-12-05
```

`--no-review` explicitly bypasses the review gate and auto-accepts every model
decision (P1a behavior). `--no-merge` builds and verifies the cards without
updating `data/master/master.csv`.

Machine-readable output:

```bash
anki-auto weekly ... --json    # final WeeklyResult JSON
anki-auto weekly ... --jsonl   # progress/result events, one JSON per line
```

## Interactive review

For each queued word, `review` shows the draft, Collins senses, historical
senses, and numbered candidate examples.

| Key | Action |
|---|---|
| `a` | approve the draft (a draft deferral becomes a queued deferral) |
| `c` | change the example and/or meaning |
| `f` | create a sense-only fallback card |
| `d` | defer to the deferred queue |
| `s` | skip this word (a reason is required) |
| `b` / `n` | previous / next item |
| `?` | help |
| `q` | save and quit |

Every decision is saved immediately. Other review options:

```bash
anki-auto review --batch 2026-12-05 --word metric
anki-auto review --batch 2026-12-05 --all
anki-auto review --batch 2026-12-05 --accepted runs/2026-12-05/accepted_llm.json
```

While review is pending, `accepted.json` contains only auto-accepted cards and
is **provisional**. Do not build from it or commit it until the queue is empty.

## Individual stages

Useful for debugging, evaluation, or retrying one stage without the LLM:

```bash
anki-auto inspect    --batch 2026-12-05
anki-auto plan       --batch 2026-12-05
anki-auto candidates --batch 2026-12-05
anki-auto draft      --batch 2026-12-05
anki-auto accept     --batch 2026-12-05
anki-auto build      --batch 2026-12-05
anki-auto verify     --batch 2026-12-05
anki-auto run        --batch 2026-12-05   # inspect → plan → candidates
```

Useful variants:

```bash
anki-auto draft --batch 2026-12-05 --word metric --no-accept
anki-auto draft --batch 2026-12-05 --no-review
anki-auto accept --batch 2026-12-05 --no-review
anki-auto build --batch 2026-12-05 --accepted runs/2026-12-05/accepted_llm.json
```

`build` refuses to run while `review.json` has pending items.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | success, including a 0-card batch |
| `1` | hard failure |
| `2` | partial LLM failure; successful outputs are retained |
| `3` | human review pending |

## Outputs

```text
out/{batch}/Anki真题词汇卡_{batch}_例句版.txt   # import into Anki manually
runs/{batch}/report.md                         # human-readable report
runs/{batch}/report.json                       # machine-readable report
runs/{batch}/run_summary.json                  # run summary, tokens, review counts
data/accepted/{batch}/accepted.json            # source of truth
data/master/master.csv                         # updated only after verify
```

`accepted.json` and `review.json` carry `schema_version: 2`; files without the
field remain readable because the P1c fields are optional.

Anki import is still manual.

## GUI

`anki-auto gui` opens the current tkinter demo. It is a thin wrapper around the
weekly flow and will be replaced by a React + Tauri interface; the Python
services and JSON contracts are designed to be reused by that GUI. The CLI
remains the headless/fallback interface.

## Development

```bash
pytest
ruff check src tests
```

The deterministic regression suite covers parsing, word forms, deduplication,
allocation, card formatting, review decisions, deferred words, and the weekly
orchestration. LLM tests use `MockLLMClient` and make no network calls.

## Documentation

- [Documentation index](docs/README.md)
- [Issues and fixes](docs/key/001-issues-and-fixes.md)
- [Project plan](docs/specs/project-plan-v0-1.md)
- [Workflow and LLM handbook](docs/specs/workflow-llm-handbook-v0-1.md)
- [Changelog](CHANGELOG.md)
- [Design decisions](docs/decisions.md)

Reference data and personal learning records are intentionally not part of the
installable package. Do not publish `data/master/`, `data/accepted/`,
`matieral/`, `runs/`, `out/`, or `.env`.

## License

MIT. See [LICENSE](LICENSE).
