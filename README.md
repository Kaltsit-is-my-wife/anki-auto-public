# anki-auto

**English** | [简体中文](README.zh-CN.md)

Abbreviation: **AA** (Anki Auto).

Turn two weekly Eudic vocabulary-book CSV exports into personalized real-exam
Anki cards, with a human review gate for uncertain LLM decisions.

```text
CSV → inspect → plan → candidates → draft (LLM) → accept/review
    → build → verify → import Anki → explicit merge
```

The deterministic rules, candidate allocation, card formatting, deduplication,
deferred queue, and validation are code. The LLM chooses meanings and examples
only from the supplied candidates. `accepted.json` is the source of truth; the
Anki txt and the master table are derived artifacts.

> Status: Includes **Anki Auto Studio** (zero-dependency local web workspace), Tkinter desktop GUI, and full CLI, with a built-in `--demo` mode and standalone Windows `.exe` packaging.

## Quick start (pick any option)

### Option A: Windows standalone executable (no Python required)
Download `anki-auto-studio-windows.exe` from GitHub Releases (or GitHub Actions artifacts) and double-click it to launch the web workspace, or try the zero-config 3-word demo:
```cmd
anki-auto-studio-windows.exe --demo
```

### Option B: Clone / Download ZIP and run one-click launcher
- **Windows**: Double-click `start-studio.bat` in the repository root (auto-creates `.venv`, installs the package on first run, and opens Studio; pass `--demo` for a no-API-key preview).
- **macOS / Linux**:
  ```bash
  chmod +x start-studio.sh
  ./start-studio.sh         # normal mode
  ./start-studio.sh --demo  # zero-config 3-word demo
  ```

### Option C: Install via pip
```bash
pip install -e .
anki-auto studio --demo   # zero-config 3-word demo (no API key needed)
anki-auto studio          # launch the modern web workspace
```

## CLI overview

All commands accept `--home DIR`; real personal data should use the private
home (or `ANKI_AUTO_HOME`).

| Command | Purpose |
|---|---|
| `anki-auto studio` / `anki-auto-studio` | Launch Anki Auto Studio web workspace (`--demo` for offline demo) |
| `anki-auto init` / `doctor` / `config` | Create/check/inspect the data home |
| `anki-auto corpus inspect` / `build` | Inspect or rebuild the private dictionary corpus |
| `anki-auto lookup WORD` | Show CET examples, Collins senses, and existing master records |
| `anki-auto notebook add/list/stats/remove/process` | Manage and process the notebook |
| `anki-auto words --csv ...` | Pure-word CSV → corpus lookup → per-word LLM |
| `anki-auto review --batch ... --gui` | Local review UI |
| `anki-auto merge --batch ...` | Merge the master after importing the txt into Anki |
| `anki-auto exports` | Inspect exported/merged/empty batch status |
| `anki-auto weekly --cet ... --collins ...` | Full weekly batch: draft, review, build, verify |
| `anki-auto review --batch ...` | Interactive review queue |
| `anki-auto draft` / `accept` / `build` / `verify` | Individual pipeline stages |
| `anki-auto gui` | Tkinter window for the weekly workflow |

`lookup` is data-only; LLM selection and building go through `notebook process`.
See [Local dictionary corpus and lookup](#local-dictionary-corpus-and-lookup).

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

M1 builds a private, read-only SQLite corpus from the Eudic `.eudic`, Collins
`.mdx`, and Longman `.mdx` dictionaries. M2 adds a word lookup that shows the
parsed CET examples, Collins senses, Longman bilingual fallback examples, and
any existing master record.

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
│  ├─ collins/   # .mdx + .mdd (.mdd ignored)
│  └─ longman/   # .mdx; bilingual examples only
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
- Longman bilingual fallback examples;
- existing master records for the word, if any.

Longman is a fallback source only: its examples are used when the CET pool has
no usable candidate after deduplication/quality filtering. Fallback cards are
marked `fallback_used`, carry the Longman source, and always enter review. The
dictionary role is explicit (`cet` / `collins` / `fallback`), not inferred from
the file format.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | word found |
| `1` | word not found, or corpus/configuration error |

Useful notes in the output:

- `master_exists`: the word is already in the master; `notebook process` skips
  it by default, with `--force` to reprocess.
- `matched_variant:...`: a conservative inflection fallback was used.
- `not_in_corpus`: no CET or Collins record was found.

**M2 scope**: lookup is data-only. It does not call the LLM, build cards, or
export Anki yet. Lookup does **not** add the word to the notebook automatically.

### Notebook (M3a/M3b)

Use the notebook to defer LLM processing. Add words explicitly:

```bash
anki-auto --home /path/to/anki-auto-private notebook add implicit metric
anki-auto --home /path/to/anki-auto-private notebook list
anki-auto --home /path/to/anki-auto-private notebook list --status pending --json
anki-auto --home /path/to/anki-auto-private notebook stats
anki-auto --home /path/to/anki-auto-private notebook remove metric
```

Process pending words when enough have accumulated:

```bash
anki-auto --home /path/to/anki-auto-private notebook process
anki-auto --home /path/to/anki-auto-private notebook process --batch 2026-11-29-notebook
anki-auto --home /path/to/anki-auto-private notebook process --force
anki-auto --home /path/to/anki-auto-private notebook process --no-review
anki-auto --home /path/to/anki-auto-private notebook process --retry-failed
anki-auto --home /path/to/anki-auto-private notebook process --concurrency 10
```

`notebook process` reads `pending` entries and, for each word:

1. looks up CET examples and Collins senses;
2. applies master/cross-batch/within-batch deduplication;
3. sends all passable CET examples and Collins senses to the existing LLM
   decision stage — **one call per word**, no multi-word prompt;
4. routes flagged decisions through the review gate (default) or accepts all
   with `--no-review`;
5. builds and verifies the Anki txt.

If review is pending, the command exits `3`; review, then resume:

```bash
anki-auto --home /path/to/anki-auto-private review --batch <batch>
anki-auto --home /path/to/anki-auto-private notebook process --resume --batch <batch>
```

- Storage: `home/notebook/notebook.json`; it is an input list, not the fact
  source.
- Statuses: `pending`, `review_pending`, `processed`, `skipped`, `deferred`,
  `failed`.
- Old words are skipped by default; `--force` reprocesses them.
- `--retry-failed` reprocesses only entries marked `failed` (for example after
  a network timeout), without touching pending or provisional entries.
- `--concurrency N` runs the per-word LLM calls concurrently (`1`–`20`,
  default `10`). Results, cache entries, failures, and accepted-card order remain
  deterministic; the cap is a client-side limit, not a provider guarantee.
- `notebook list` / `stats` are the read-only query/statistics entry points.
- Processing never merges the master automatically.

### Pure-word CSV workflow

For weekly exports that contain only a word list, use the corpus-backed entry:

```bash
anki-auto --home /path/to/anki-auto-private words \
  --csv "待导出DE_2026-12-05_纯单词.csv" \
  --batch 2026-12-05 --concurrency 10
```

- The CSV must be UTF-8; a single column is accepted without a header, otherwise
  the header must contain `单词` / `word` / `生词`.
- The CSV is snapshotted under `data/raw/{batch}/input/{batch}_纯单词.csv`.
- Words are added to the notebook, looked up in the local corpus, deduplicated
  against the master, and sent through the existing one-word-per-request LLM
  pipeline. No CET/Collins CSV is required.
- Old words are skipped by default; `--force` reprocesses them.
- Review pending exits `3`; review in the terminal or with `--gui`, then:
  `notebook process --resume --batch <batch>`.

### Review UI

```bash
anki-auto --home /path/to/anki-auto-private review --batch <batch> --gui
```

The local tkinter UI is presentation-only and reuses `review.py` for every
decision. It shows the draft, Collins senses, candidates, and historical master
records; actions are approve, change, fallback, defer, and skip. Every decision is
saved to `review.json`, `accepted.json`, and `deferred.json` immediately.

### Export and merge management (M4)

```bash
anki-auto --home /path/to/anki-auto-private exports
anki-auto --home /path/to/anki-auto-private merge --batch <batch> --dry-run
anki-auto --home /path/to/anki-auto-private merge --batch <batch>
```

- `exports` lists accepted batches with `merged`, `exported`, `empty`,
  or `no_output` status.
- `merge` is run **after** the Anki txt has been imported. It backs up
  the master, merges the batch idempotently, and writes
  `runs/{batch}/export_manifest.json` with accepted/txt hashes, card counts,
  verification status, merge time, and backup path.
- `--dry-run` shows the master before/after counts without modifying it.
- 0-card batches are marked `empty` and cannot be merged.
- Unmerged accepted batches participate in cross-batch front deduplication, so
  a later batch cannot silently reuse their sentences.
- `notebook merge` / `notebook exports` remain as aliases.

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
  --batch 2026-12-05 --concurrency 10
```

`weekly` is the primary command; `auto` is an alias. `--batch` is optional and is
inferred from the filenames when omitted. `--concurrency N` (1–20, default 10)
runs the per-word LLM calls in parallel; the output order and review results
remain deterministic.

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
decision (P1a behavior). By default `weekly` does **not** update the master:
after importing the txt into Anki, run:

```bash
anki-auto merge --batch 2026-12-05
```

`--merge` opts into an automatic post-verify merge; `--no-merge` is kept for
backward compatibility and now means the default. `notebook merge` remains an
alias for `anki-auto merge`.

Machine-readable output:

```bash
anki-auto weekly ... --json    # final WeeklyResult JSON
anki-auto weekly ... --jsonl   # progress/result events, one JSON per line
```

## Interactive review

For a local window instead of the terminal, add `--gui`:
`anki-auto review --batch <batch> --gui`.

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
anki-auto draft --batch 2026-12-05 --concurrency 10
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

## GUI and Web Studio

- **Anki Auto Studio (recommended)**: Run `anki-auto studio` (or `anki-auto studio --demo` with no API key) for the full local web workspace covering dual-CSV drafting, live card-flip review, notebook/word-list import, local corpus lookup, export/merge management, and in-app `.env` API configuration + theme customization.
- **Tkinter desktop window**: Run `anki-auto gui` and select both weekly CSVs. If a batch requires review, use
**打开审核** to review its drafts, then **继续生成** to build and verify the cards.
Use **打开导出目录** to find the text file and import it into Anki. To resume after
restarting the app, enter the saved batch and select **继续批次**. Configure the
same data home for both sessions.

Both interfaces share the exact same OOP backend services and review decisions as the CLI.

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
- [Software Engineering Course Overview & 5 Modeling Docs](docs/specs/se-00-course-overview-v0-1.md)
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
