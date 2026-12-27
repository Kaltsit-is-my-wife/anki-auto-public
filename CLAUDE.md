# CLAUDE.md

This file describes the project for Claude Code when working in this repository. **Business rules are defined by the two documents under `docs/`**; this file only provides navigation, summaries, and engineering conventions, and does not redefine rules.

## 1. What this project is

It converts weekly CSV exports from the Eudic vocabulary book into personalized real-exam flashcards that can be imported into Anki. Canonical project/command name: `anki-auto`; Python import package: `anki_auto`; abbreviation: **AA** (Anki Auto).

Current state: **P0 is complete, P1a is implemented, P1b's human-review gate and interactive CLI are implemented, and the one-command weekly entry is available** (the 2026-11-28 batch: 25 words, 26 cards, 2 deferrals, 0 LLM failures; 197 tests pass). The Git repository is initialized on `main`; `v0.1.0` is released on GitHub. P1c-1 (clarity, fallback, schema 2) is implemented; the A/B-vs-C/D semantic judge and P1c-2 (dictionary-gap supplement, drift) remain next.

Target pipeline:

```text
CSV → inspect → plan → candidates → draft(LLM) → accept/review gate → build → verify → import → explicit merge
```

One-line principle: **code owns every deterministic rule, the LLM owns semantic judgment, and humans review only low-confidence or high-risk results; `accepted.json` is the source of truth, while the Anki txt and master table are derived artifacts.**

## 2. Authoritative documents (read before starting work)

### 2.1 Key documents (numbered documents, read first)

- `docs/README.md`: the single documentation index and the documentation-management rules. Read it first.
- `docs/key/001-issues-and-fixes.md`: every issue, root cause, fix, and evidence before and after repository creation; read it before any card-production task.
- `docs/key/002-public-private-collaboration.md`: public repository, private data home, and legacy repository boundaries; data, secret, and Git rules.
- `docs/key/003-skill-installation-and-management.md`: skill discovery, evaluation, installation, audit gates, global vs project scope, and cleanup.
- Convention: files named with a three-digit prefix, `NNN-title.md`, are **key documents**. They live under `docs/key/`, stand alone, and are read and referenced first. New ones are numbered sequentially; numbers are never reused or skipped.
- **Create a numbered document only when the user explicitly requests it.** Suggest a numbered document; do not create one unilaterally.
- File and directory names under `docs/` are English kebab-case (hyphen-separated; no underscores, spaces, or Chinese characters in names). Content language is unrestricted.
- If a numbered document conflicts with the rule handbook, the rule handbook wins for business rules.

### 2.2 Business specifications

| Document | Purpose |
|---|---|
| `docs/specs/workflow-llm-handbook-v0-1.md` | Engineering specification: pipeline, data contracts, LLM boundaries, prompts, validation, architecture, milestones |
| `docs/specs/project-plan-v0-1.md` | Project roadmap, LLM division of labor, P1 evaluation and acceptance criteria |
| `docs/specs/asset-inventory-2026-11-28.md` | Historical asset inventory, migration order, historical defects that must become tests |

- Where the two documents overlap, the rule handbook wins for engineering rules and the inventory wins for asset facts.
- If documentation and code disagree, change the documentation first, then the code. Never drift from the documentation silently.
- **Do not reference, restore, or cite old specs v1.3 / v1.4** (withdrawn; their effective rules were merged into the rule handbook).
- Historical scripts and card snapshots outside `docs/` are migration references and debugging samples only. They are not normative and are not golden output.

## 3. Directories and assets

```text
docs/                            # authoritative documents
├─ README.md                     # single index + documentation-management rules
├─ key/
│  └─ 001-issues-and-fixes.md    # key document: issues and fixes
├─ specs/
│  ├─ workflow-llm-handbook-v0-1.md
│  └─ asset-inventory-2026-11-28.md
├─ decisions.md                  # design decisions
└─ archive/
   └─ README.md                  # policy for superseded documents
```

Personal data is intentionally outside the public repository:

```text
../anki-auto-private/            # external private home; not tracked
├─ matieral/词卡项目迁移资产包_2026-11-28/
├─ data/master/                  # personal master table
├─ data/accepted/{batch}/        # accepted cards
├─ data/deferred/deferred.json
├─ data/reference/               # reference sets and human review artifacts
├─ data/raw/                     # original CSV exports
├─ runs/                         # drafts, review.json, reports, LLM cache
├─ out/                          # Anki txt files
└─ notebook/notebook.json        # deferred word notebook (not the fact source)
```

Use `--home` / `ANKI_AUTO_HOME` to point the CLI at the private home. The public
source checkout no longer uses its own `data/master` or `runs/`; `data/quality/`
is the only public data directory.

Implemented structure:

```text
pyproject.toml / .env.example
src/anki_auto/      # config, models, eudic_parser, examples, wordforms,
                      # dedup, planner, card_builder, validators, master, reports,
                      # deferred, llm_client, llm_decision, review, review_cli,
                      # inputs, run_view, notebook, gui, __main__
                      # corpus/ (models, registry, store, inspect, build,
                      #          lookup, adapters/eudic.py, adapters/mdx.py,
                      #          adapters/longman.py, adapters/mdx_reader.py)
                      # api/ (request/result/progress contracts)
                      # services/ (stages.py, weekly.py orchestration)
                      # cli/ (parser.py, helpers.py, commands/*)
src/anki_auto/resources/prompts/card_decision_v3.md  # active system prompt (v1/v2 retained for history)
src/anki_auto/resources/prompts/supplement_repair_v1.md  # second-pass supplement repair prompt
anki-auto.bat / anki-auto  # repo-root dev launchers; not business logic
tests/                # 197 regression tests (§17 defect table)
data/README.md        # public data policy
data/quality/skip_examples.json  # historical skip rules (public)
LICENSE / CHANGELOG.md / MANIFEST.in
.github/workflows/    # CI and release workflows
```

## 3.1 Common commands

```bash
# CLI entry from the repository root:
#   cmd:        .\anki-auto.bat ...
#   PowerShell: .\anki-auto.bat ...
#   Git Bash:   ./anki-auto ...
# After installation, the bare `anki-auto` console script works globally.
# The installed package exposes the same `anki-auto` console script;
# `python -m anki_auto` is the PATH-free fallback.
# Use --home DIR or ANKI_AUTO_HOME to point at another data directory.

# First-time / environment checks.
anki-auto init
anki-auto doctor
anki-auto config

# Pure-word CSV (corpus-backed; no CET/Collins CSV needed).
anki-auto --home D:\01_Projects\me\anki-auto-private words \
  --csv "待导出DE_2026-12-05_纯单词.csv" --batch 2026-12-05 --concurrency 10

# Local dictionary corpus (private home; SQLite read-only cache).
anki-auto --home D:\01_Projects\me\anki-auto-private corpus inspect
anki-auto --home D:\01_Projects\me\anki-auto-private corpus build
anki-auto --home D:\01_Projects\me\anki-auto-private lookup implicit
anki-auto --home D:\01_Projects\me\anki-auto-private lookup implicit --json
anki-auto --home D:\01_Projects\me\anki-auto-private notebook add implicit metric
anki-auto --home D:\01_Projects\me\anki-auto-private notebook list
anki-auto --home D:\01_Projects\me\anki-auto-private notebook stats
anki-auto --home D:\01_Projects\me\anki-auto-private notebook process
anki-auto --home D:\01_Projects\me\anki-auto-private notebook process --retry-failed
anki-auto --home D:\01_Projects\me\anki-auto-private notebook process --concurrency 10
anki-auto --home D:\01_Projects\me\anki-auto-private notebook process --resume --batch <batch>
anki-auto --home D:\01_Projects\me\anki-auto-private exports
anki-auto --home D:\01_Projects\me\anki-auto-private merge --batch <batch> --dry-run
anki-auto --home D:\01_Projects\me\anki-auto-private merge --batch <batch>

# One-command weekly flow (auto is an alias): two CSVs → review queue →
# Anki txt + report. Master merge is explicit after Anki import.
anki-auto weekly --cet 四六级.csv --collins 科林斯.csv \
  [--batch YYYY-MM-DD] [--concurrency 1..20] [--merge] [--no-review] [--json | --jsonl]

# After importing the txt into Anki:
anki-auto merge --batch YYYY-MM-DD --dry-run
anki-auto merge --batch YYYY-MM-DD
anki-auto exports

# If weekly exits 3, review the queue interactively, then resume.
anki-auto review --batch 2026-11-28
anki-auto review --batch 2026-11-28 --list
anki-auto review --batch 2026-11-28 --gui
anki-auto auto --resume --batch 2026-11-28

# Local GUI (thin wrapper around weekly; same rules, no business logic).
anki-auto gui
# Or the installed entry point:
.venv/Scripts/anki-auto-gui.exe

anki-auto run --batch 2026-11-28

# P1b: LLM drafts; safe cards auto-accept, others enter review.json.
anki-auto draft --batch 2026-11-28
# Smoke test or compare without overwriting the Claude-reference baseline:
anki-auto draft --batch 2026-11-28 --word metric --no-accept
anki-auto draft --batch 2026-11-28 \
  --accepted-out runs/2026-11-28/accepted_llm.json
# P1a behavior: bypass the review gate and auto-accept every decision.
anki-auto draft --batch 2026-11-28 --no-review
# Re-run accept from drafts without calling the model:
anki-auto accept --batch 2026-11-28

anki-auto build --batch 2026-11-28
anki-auto verify --batch 2026-11-28

# Development fallbacks:
.venv/Scripts/python.exe -m anki_auto --version
.venv/Scripts/python.exe -m pytest
```

`anki-auto` resolves to the repository-root launcher during development and to the installed console script after packaging. `--home` (or `ANKI_AUTO_HOME`) selects the data directory; without it, a source checkout uses the repository root and an installed build uses the platform user-data directory. `prompts/` is a packaged resource under `src/anki_auto/resources/prompts/`, not a runtime path relative to the current directory.

`inspect / plan / candidates` can run individually; their artifacts go to `runs/{batch}/`. `draft` writes `drafts.json`, raw responses, and cache under `runs/{batch}/`; it writes `accepted.json` and `review.json` unless `--no-accept` is used. Safe decisions auto-accept; deferred, low-confidence, risk-flagged, supplemented, and `needs_review` decisions go to `runs/{batch}/review.json`. `build` reads only `accepted.json`, refuses while the review queue is pending, and never reverse-engineers decisions from txt. `verify` exits non-zero on failure and records model/prompt/token usage when the accepted cards are LLM-origin.

`review` is the interactive terminal review. It shows each word's draft, Collins senses, historical senses, numbered candidates, example quality, clarity/decoupling, and per-candidate assessments; actions are approve (`a`), change (`c`), fallback (`f`), defer (`d`), and skip (`s`). It saves `review.json` and `accepted.json` after every decision, so quitting and resuming is safe. `--list` prints the queue; `--word` reopens one word; `--all` includes already-decided items. It never asks the user to edit a CSV. While review is pending, `accepted.json` contains only auto-accepted cards and is provisional: do not commit it or build from it until the queue is empty.

`auto`/`weekly` copies the two CSVs to `data/raw/{batch}/input/` with standard names, runs every stage, and writes `out/{batch}/Anki真题词汇卡_{batch}_例句版.txt`, verifies it, and stops. It does **not** merge the master by default; after importing the txt into Anki, run `anki-auto merge --batch ...` (idempotent by batch, backup + export manifest). `--merge` opts into the old automatic post-verify merge. If review is pending it stops after drafting, writes `run_summary.json` with `status=review_pending`, and exits 3; no txt or master update is produced. `auto --resume --batch ...` reuses the existing `accepted.json` and continues without merging unless `--merge` is passed. `auto --no-review` bypasses the gate (P1a behavior). The orchestration lives in `services/weekly.py`; the CLI is an adapter. `--json` prints the final `WeeklyResult` and `--jsonl` streams progress/result events for GUI/sidecar use. Existing `accepted.json` is backed up to `runs/{batch}/accepted_before_auto_*.json` before being overwritten. It writes `runs/{batch}/run_summary.json`, which separates fresh API tokens (`tokens`), cached tokens (`cached_tokens`), `api_calls`, `cache_hits`, and review counts. Exit codes: 0 success (including 0 cards), 3 review pending, 2 partial LLM failures with partial outputs, 1 hard failure. Anki import remains manual.

`gui` opens a local tkinter window to choose the two CSVs, an optional batch date, and an opt-in automatic master merge (default off). It runs `auto` in a background thread, streams the log, and opens the output folder/report. It is a **demo** and will be reworked; no business logic lives in the GUI. When `auto` returns 3, it tells the user to run `review` and `auto --resume` in a terminal. Shared, UI-agnostic helpers live in `inputs.py` (batch inference and input snapshot) and `run_view.py` (run summary formatting), so a future UI can reuse them without touching the rules.

## 4. Pipeline review batch: 2026-11-28

End-to-end validation uses the new 2026-11-28 batch (not in the migration package; present on this machine):

```text
D:\02_Study\英语一\生词本\raw\待导出DE‘_2026-11-28_四六级.csv   # 26 words, 3 columns: #/单词/释义
D:\02_Study\英语一\生词本\raw\待导出DE‘_2026-11-28_科林斯.csv   # 26 words, 3 columns
```

This batch is **3-column**, so historical 4/5/6-column indices must not be reused. Header inspection is mandatory.

## 5. Non-negotiable hard rules (summary; the rule handbook is authoritative)

- **Input**: run `inspect` on every CSV; locate “word” and “definition” by header; never hard-code column indices; always use `encoding="utf-8-sig"`; stop and report on structural anomalies.
- **Splitting**: character class `[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]`; apply Chinese-punctuation and number migration.
- **Examples**: truncate to 240 characters first (word-boundary cut plus `…`), then insert the `<span>` highlight. If the target word disappears after truncation, the example is unusable. Use `\b` word boundaries, case-insensitive matching, and irregular forms.
- **Output**: UTF-8 without BOM, `\n` newlines, two header lines, exactly one tab per line, zero ASCII double quotes in the whole file, paired `<span>`/`<b>` tags. Non-fallback cards append `[YYYY-MM-DD]` to the English example in the txt (batch generation date, not import date); `front_en_plain`, master and dedup keep the undated English.
- **Deduplication**: compare new batches with the master first; skip old words by default; detect duplicate fronts within the batch and across batches.
- **Selection preference**: example + high-quality sense > standalone high-quality sense (fallback) > example + poor sense. Never choose a poor example just to avoid a fallback or a deferral.
- **Simple inflections are valid**: `-s` / `-es` / `-ed` / `-d` / `-ing` and irregular forms are matched and highlighted; do not exclude or penalize them as form differences. Learners are expected to recognize them.
- **Good example = decoupled**: a complex sentence can be high quality if the target word's own use is simple and immediately extractable; word learning and sentence analysis should be decoupled. Do not penalize sentence complexity per se; penalize cases where the word's role is entangled with the structure (`implicit` ex_0003 vs `compact`).
- **Dictionary-coverage gap supplement**: if the primary sense is missing/partial in Collins and a distinct Collins sense has an independent example, allow a supplement with `trigger=dictionary_gap` and `needs_review=true`; do not force rare senses.
- **Deferred queue**: when a word's clean examples are already owned by earlier cards, defer it in `data/deferred/deferred.json` instead of forcing a bad example. Later batches retry it; a resolved card is appended after that batch's normal cards. Candidate output must record every excluded example with its reason and, for cross-batch duplicates, the owner.
- **Coverage-aware allocation**: when several words in one batch share an example, the word with the fewest exclusive passable examples gets it first. Words with enough exclusive examples skip shared ones (`shared_not_needed`); losing words record `allocated_to_other_word`. Selected fronts never repeat within a batch.
- **LLM boundary**: choose only from candidate `example_id`s; never invent or rewrite examples, translations, sources, or years. Return `no_suitable_example` when no material exists; never force a supplement. Set `needs_review=true` when uncertain.
- **LLM meaning-first**: decide which meaning(s) the learner should memorize from the Collins senses and candidate examples, then assign a different example to each meaning. If the primary meaning has no clean example, recommend `defer`; never switch senses or use a poor example just because an example exists.
- **Legacy multi-sense labels**: historical master meanings may contain several senses and rare idioms. The card must train one contextual sense; prefer a common/transferable Collins sense when a clear example exists, and do not force a rare idiom (e.g., `drift` “drift apart” vs common `drifted into a dream-like state`).
- **LLM review guards**: supplements normally pair an uncommon primary with a common supplement; an explicit `supplement.trigger="common_polysemy"` allows two common, high-frequency, semantically distant senses to split into primary + supplement (for example `trial`: 审判 vs 试验/测试). Code rejects reverse supplements unless this trigger is set; supplement cards still enter review. Chosen examples with `possible_proper_noun`, `possible_fragment`, `possible_option_fragment`, `possible_context_dependency`, `possible_unbalanced_quote`, or `empty_translation` are forced to `needs_review`.
- **Source of truth**: `accepted.json`. Both the Anki txt and the master delta are generated from it; never reverse-engineer decisions from txt.
- **Provenance**: every accepted card records `authored_by` (`human` / `claude` / `llm`), `reviewed_by`, and `review_status`. The 2026-11-28 canonical accepted is the LLM 26-card version (`auto-accepted`); the 27-card Claude reference lives in the private home at `data/reference/2026-11-28/reference.json` (`unreviewed`); the 81-word reference set is human-reviewed (65 approved, 15 overridden, 1 skipped; `reviewed_by=user`; authors unchanged). Verify uses `authored_by` to decide whether to attach LLM drafts.
- **Reference sets are immutable to model output.** Never overwrite a reference label because the LLM chose a different example. For `implicit`, keep the reference `ex_0003` as the human-decision trace; the LLM's `ex_0006` is evidence for review, not an automatic correction.
- **Reference examples are labels, not cards.** They may be owned by another word; cross-batch dedupe/allocation does not invalidate them. Evaluate sense-level correctness separately from card-level availability; an exact example mismatch caused by ownership is not a semantic error.
- **Master update**: only after the Anki txt is generated, `verify` passes, and the user confirms the txt has been imported into Anki. Merge by batch idempotently, back up the old master, write the export manifest, and treat an empty delta as a no-op. `merge` is explicit; `--merge` is an opt-in automation escape hatch.
- Historical cards already imported into Anki are never rerun or overwritten.

## 6. Technology stack

Python 3.11+; standard library `csv/re/json/argparse`; `pydantic` (data and LLM JSON validation), `httpx`, `python-dotenv`, `pytest`; `ruff` optional. Do not introduce pandas / FastAPI / React / a vector database. SQLite is allowed only for the local read-only dictionary corpus cache in the private home; it is never an application database or source of truth (see `docs/decisions.md`).

LLM: DeepSeek Flash (`deepseek-flash`) through the OpenAI-compatible endpoint `https://api.deepseek.com`; cloud-only for P1. Local Ollama is a later option for selected simple tasks, not a full local mode.

## 7. Engineering conventions

- Communicate with the user in Chinese. New documentation is written in English; the two existing Chinese business specs remain in Chinese unless a decision says otherwise. Code identifiers are English.
- Secrets belong only in `.env` (not tracked); `.env.example` contains placeholders only. Never commit secrets, personal CSVs, or `runs/` artifacts.
- Confirm before deleting or overwriting assets. Treat the private home's `matieral/` and `data/raw/` as read-only historical assets; never edit them in place.
- Do not modify rules under `docs/` without confirmation. When a rule gap is found, confirm with the user first, then record it in `decisions.md`.
- Do not create a numbered/key document unless the user explicitly asks; suggest it instead.
- The weekly input is already a vocabulary book. Do not require a "delete known words" step by default; optional manual correction remains allowed.
- **Never label AI-authored accepted or reference data as “human” or “manual”.** Record provenance (`authored_by`, `reviewed_by`, `review_status`). Human labels come only from explicit user review.
- **Review policy (P1b active)**: A/B same-sense outcomes may auto-accept; C/D (different sense), E (deferral), risk flags, supplements, and low-confidence cases go to human review. Until the local A/B-vs-C/D semantic judge is implemented, the gate is stricter than A/B: only high-confidence, risk-free, single-card creates auto-accept; everything else enters `review.json`. The judge is a follow-up that will refine the queue, not remove the human gate. `--no-review` is an explicit P1a-compatible bypass.
- Git is initialized on `main`. Configure `.gitignore` / `.gitattributes` per rule handbook §16.
- **Git operations belong to the user.** Never run `git commit` or `git push` unless the user explicitly asks. All commits and pushes are performed by the user. The assistant may suggest when to commit and provide a commit message.
- Branch names follow `<type>/<short-kebab-description>` (`feat`, `fix`, `docs`, `refactor`, `test`, `chore`); lowercase English, hyphen-separated. Create a branch only when the user explicitly asks.
- Current milestone: **P1a, P1b, and P1c-1 are implemented** with DeepSeek Flash (`deepseek-flash`). `auto` drafts, auto-accepts only safe cards, and pauses with exit 3 when review is pending; `review` is an interactive terminal queue; `auto --resume` completes build/verify; master merge is explicit after import (or opt-in with `--merge`). Partial LLM failures exit 2 with partial outputs; 0-card batches are valid. The 2026-11-28 run produced 26 cards, 2 deferrals, 0 failures, and 28,816 tokens under P1a; a real weekly P1b review-batch validation is still pending. P1c-1 adds prompt v2, per-candidate clarity assessment, schema 2, and sense-only fallback; prompt v3 adds explicit common-polysemy splitting via `supplement.trigger=common_polysemy`; Supplement Repair Pass adds a focused Longman-evidence second pass when a supplement lacks examples. Next: P1c-2 (`dictionary_coverage` / `dictionary_gap`, `compact`, `drift`) and the A/B-vs-C/D semantic judge; alternative-corpus retrieval for fallback/defer is a future extension. See `docs/specs/project-plan-v0-1.md`.
- CLI foundation (2026-11-29): `python -m anki_auto`, repository-root `anki-auto` launchers, `--home` / `ANKI_AUTO_HOME`, `init` / `doctor` / `config`, the `weekly` alias, packaged prompt resources, `services/weekly.py` + `api/models.py` JSON/JSONL protocol, and the `cli/` package (`parser.py`, `helpers.py`, `commands/*`). Packaging metadata, MIT license, CI, and GitHub Release workflow are in place; `v0.1.0` is published. Next: P1c-2 (`dictionary_coverage` / `dictionary_gap`, `compact`, `drift`) and the A/B semantic judge; the Tauri sidecar remains future work.
- Local dictionary corpus (2026-11-29; Longman added 2026-12-05): M0a/M0b verified both dictionary formats; M1 `corpus inspect/build` and the multi-dictionary SQLite store are implemented. The private corpus is ~1,100 MiB with 210,651 entries (CET 18,850 + Collins 34,414 + Longman 157,387); CET/Collins acceptance passes 98.6% / 95.7% / 96.9%. Collins and Longman use an independent MDX 2.x reader with no `mdict-utils` dependency. Longman is an explicit `fallback` source: only bilingual `<expen>/<expcn>` examples are used, only when the primary CET pool has no selected candidate after deduplication/quality filtering; fallback candidates force review. M2 lookup, M3a notebook storage (`add/list/stats/remove`), M3b `notebook process` (per-word LLM/review/build/verify), and M4 export/merge management (`exports`, `merge`, export manifest, unmerged-batch dedupe) are implemented. Per-word LLM calls support optional concurrency (`--concurrency 1..20`, default 10) with deterministic output order. `words --csv` provides the corpus-backed pure-word entry, and `review --gui` opens a local presentation-only review window. Weekly and notebook processing never merge the master automatically; merge is an explicit post-import action (`--merge` is opt-in). See `docs/specs/local-dictionary-corpus-integration-v0-1.md`.
- Long-term direction (not current implementation scope): a distributable public CLI and a React + Tauri GUI that reuses the Python service layer. The CLI remains first-class as headless mode/sidecar/fallback. See `docs/specs/project-plan-v0-1.md` §14 and `docs/decisions.md` "Distribution and GUI architecture (long-term)".
