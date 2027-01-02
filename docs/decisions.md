# Design Decisions

> Records items not covered by the rule handbook or needing an explicit decision. If this document conflicts with the rule handbook, the handbook wins. Record a new rule here before implementing it.
>
> Related: `docs/key/001-issues-and-fixes.md` (all issues, root causes, and fix evidence).

## 2026-11-28 · P0 implementation decisions

1. **Location and tracking of `accepted.json`**
   - Fixed at `data/accepted/{batch}/accepted.json` and tracked by Git.
   - Rationale: it is the source of truth and must be traceable. The rule handbook §15 did not reserve this directory; this is a supplementary convention.
2. **Semantics of `supplement`**
   - Per rule handbook §7.4/§10.1, a supplement trains the **common meaning**, not the “uncommon sense supplement” from v1.3/v1.4.
   - The `（熟词生义）` marker is not added to supplements; it is controlled only by the main card's `uncommon_sense` flag.
3. **Timing of master-table writes**
   - P0 only produces `runs/{batch}/master_delta.json`; it never appends to `data/master/master.csv` automatically. Accept runs after the cards are confirmed in Anki.
4. **Ownership of historical `SKIP_EX`**
   - Moved out of `convert_v6.py` into `data/quality/skip_examples.json`, matched by `word` + `contains`. It no longer lives in core code.
5. **Front deduplication key**
   - Before comparison, normalize whitespace, quote variants (ASCII vs Chinese quotes), dashes, and ellipses.
   - Rationale: historical master fronts use Chinese quotes while candidate text uses ASCII quotes; without normalization, cross-batch duplicate fronts are missed.
6. **Directory responsibilities**
   - `runs/{batch}/` holds intermediate artifacts and reports; `out/{batch}/` holds delivery txt files. Neither is tracked.
   - Delivery file: `out/{batch}/Anki真题词汇卡_{batch}_例句版.txt`.
7. **Authority of old specs**
   - Specs v1.3 / v1.4 are no longer implementation authorities. Effective rules come from `docs/specs/workflow-llm-handbook-v0-1.md`.
8. **2026-11-28 review baseline**
   - 26 words = 25 new words + `attribute` (already in master, skipped).
   - 27 cards = 23 primary + 4 supplements (herd / spell / nasty / diffuse), 0 fallback.
   - `metric` and `robust` were deferred; they have no clean example left (see below).
   - Zero cross-batch duplicate fronts after the fix; two builds from the same accepted file produce the same sha256.
9. **No default manual pre-filter**: the Eudic export is already a vocabulary book, so the weekly flow does not require deleting words the learner already knows. Optional manual removal of erroneous entries remains allowed.

## 2026-11-28 · Card selection preference and deferred queue

1. **Selection preference**: example + high-quality sense > standalone high-quality sense (fallback card) > example + poor sense. Never choose a poor example merely to avoid a fallback or a deferral.
2. **When good examples are consumed**: if a word has a quality sense but its clean examples are already owned by earlier cards, defer it. Do not force a proper-noun or mismatched example, and do not create a fallback card by default.
3. **Deferred queue**: `data/deferred/deferred.json`, tracked. Each entry records `word`, `deferred_from`, `reason`, `blocked_by` (owner word / batch), available candidates, status, and resolution.
4. **Retry**: a later batch's `plan` marks deferred words that reappear as `deferred_revisits`. If a card is accepted, the entry is resolved; otherwise it stays open.
5. **Card order**: cards resolved from the deferred queue are appended after the normal cards of the current batch.
6. **Exclusions**: candidate generation records every dropped example with a reason (`empty_english`, `skip_rule`, `not_usable_after_truncation`, `cross_batch_duplicate`, `allocated_to_other_word`, `shared_not_needed`, `over_limit`) and the owner for cross-batch and allocation losses. The batch report summarizes these.
7. **Coverage-aware allocation**: implemented. Each word's full passable pool is collected first. If several words share an example, the word with the fewest exclusive passable examples goes first; words with at least `limit` exclusive examples never claim shared examples; other words record the loss as `allocated_to_other_word`. Selected fronts are unique within a batch.
8. **2026-11-28 outcome**: `metric` and `robust` are open in the deferred queue; the batch delivers 27 cards.

## 2026-11-28 · Meaning-first LLM judgment

The LLM's job is to answer “which meaning(s) should the learner memorize for this word?” before assigning examples.

1. **Order**: determine the learning target(s) from Collins senses, candidate examples, and translations; then decide one target or two (primary plus optional supplement); only then assign a different example to each target.
2. **No example-driven sense switching**: if the primary target has no clean example, recommend `defer`. Do not switch to another sense merely because it has an example, and do not use a poor example to avoid deferring.
3. **Supplement**: when the primary target is an uncommon sense, the supplement trains the common sense and must use a different example. If no example exists, return `no_suitable_example` and still produce the primary. The reverse direction (supplementing an uncommon sense when the primary is common) is not enabled.
4. **Code boundary**: code validates IDs and schema and rebuilds English/translation from candidates; it never chooses the sense.
5. **Documentation**: handbook §7.1, §7.2, §7.3, §7.5, and §12.1 were revised to match this order.

## 2026-11-28 · P1 model and payload decisions

1. **Cloud-first**: P1 uses DeepSeek Flash (`deepseek-flash`) at `https://api.deepseek.com`. All calls go to the cloud for now.
2. **Local later**: Ollama is reserved for selected simple tasks, not a full local mode. Candidate tasks include smarter truncation/card-front selection, exam-tag parsing, and repetitive normalization.
3. **Timeout and retries**: 30 seconds, 2 retries, one call per word. Token usage is recorded per call; no dollar cap yet. Multi-word calls are a later optimization.
4. **Payload**: word; Collins parsed senses (`num/pos/zh`); Eudic pure-sense text only when Collins is missing or the raw definition has no `media_title`; full English and Chinese translation for each candidate; source and year; quality flags; previous senses (`batch/type/meaning`, old words only). No exam tags, no excluded-example details, no raw CSV/master, no paths, notes, phonetics, or star ratings.
5. **Candidate dedupe**: candidates are already post-dedupe when sent. Exact duplicates, cross-batch duplicate fronts, shared-example losers, skip-rule matches, and unusable examples are removed before the payload is built.
6. **P1a flow**: `draft` writes `drafts.json`, then automatically writes `accepted.json`. `recommendation=defer` is enqueued automatically; `needs_review=true` cards are accepted but keep the flag. Human review is planned as an interruption between draft and accept in P1b.
7. **English**: P1 sends the full English. Truncation-aware card-front selection is deferred to a later local-model optimization.

## 2026-11-28 · P1a implementation notes

1. **Reasoning budget**: `deepseek-flash` counts reasoning tokens against `max_tokens`. The default is `LLM_MAX_TOKENS=4000`; an empty `content` with `finish_reason="length"` is treated as a failure.
2. **Decisive prompt**: prompt v1 now requires prompt decisions, short reasons, and direct `defer` when all candidates are proper-noun/fragment/option/context-dependent.
3. **Supplement direction enforced in code**: a supplement with an example is rejected when `primary.uncommon_sense=false`; reverse supplements are skipped in accept. Update 2026-12-16: an explicit `supplement.trigger="common_polysemy"` allows two common, high-frequency, semantically distant senses to split into primary + supplement; supplements still enter review.
4. **Forced review**: chosen examples carrying `possible_proper_noun`, `possible_fragment`, `possible_option_fragment`, `possible_context_dependency`, `possible_unbalanced_quote`, or `empty_translation` are marked `needs_review=true` even if the model did not request review.
5. **Cache invalidation**: a cached decision that no longer passes current validation is discarded and refetched.
6. **Evaluation isolation**: the first LLM run wrote `runs/2026-11-28/accepted_llm.json` via `--accepted-out`, preserving the manual `data/accepted/2026-11-28/accepted.json` baseline. Promotion to the canonical accepted path is explicit.
7. **Traceability**: verify loads `drafts.json` only when accepted cards are LLM-origin; the report records the real model, prompt version, failures, and token usage.
8. **P1a result**: 25 words, 0 failures, 26 cards (23 primary + 3 supplement), 2 deferrals (metric, robust), 28,816 total tokens. Primary examples matched the manual baseline for 12 of 23 carded words; review flags: spell primary/supplement and genius primary.

## 2026-11-28 · Reference provenance and review policy

1. **The “manual” baseline is not human-authored.** The 2026-11-28 accepted file was written by Claude in `runs/2026-11-28/author_accepted.py` from the candidate data. It must be treated as a **Claude reference**, not human ground truth. Comparisons against it are model-vs-model.
2. **Human labels come only from the user.** The system must never label AI-authored data as human. Human provenance is created by explicit user review.
3. **Review policy**: A/B outcomes (same or near sense, regardless of example) auto-accept. C/D (different sense), E (deferral), risk flags, supplements, and low-confidence cases go to human review.
4. **Local semantic judge**: A/B vs C/D may be classified by a local small model or embedding judge with a confidence score. It triages only; it never defines the training sense. Calibrate it against a small human-labeled reference set and audit a sample of auto-accepted cards.
5. **Provenance fields**: accepted and reference records carry `authored_by` (`human` / `claude` / `llm`), `reviewed_by`, and `review_status`. Implemented; the 2026-11-28 data was migrated.
6. **Human reference set**: build a small, representative, user-labeled set under `data/reference/` for calibration and evaluation.
7. **P1a remains auto-accept**: every model decision is written to accepted and only records `needs_review`. The A/B/C/D review gate is P1b, not active now.

## 2026-11-28 · Weekly automation entry

1. **Endpoint**: two CSV files → `out/{batch}/Anki真题词汇卡_{batch}_例句版.txt` + report + master update. Anki import remains manual.
2. **Command**: `anki-auto auto --cet <path> --collins <path> [--batch YYYY-MM-DD] [--no-merge]`.
   - Superseded 2026-11-29: weekly defaults to no merge; `--merge` is the opt-in automatic merge; `--no-merge` is a compatibility no-op. See "Unified post-import merge" below.
3. **Input snapshot**: copy the two files into `data/raw/{batch}/input/` as `{batch}_四六级.csv` and `{batch}_科林斯.csv`; record SHA-256. The parent batch directory may keep original exports. Conflicting hashes or extra CSVs in the `input/` directory stop the run. Existing `accepted.json` is backed up before being overwritten.
4. **Master update**: only after the Anki txt is generated and `verify` passes. Merge replaces the batch's rows idempotently, backs up the old master to `runs/{batch}/master_before_merge.csv`, and treats an empty delta as a no-op.
5. **Empty batches**: 0 cards is a valid success; the txt contains only the header and the report explains why.
6. **Partial LLM failures**: keep successful cards, build/verify/merge them, write the failure list, and exit 2. Hard failures exit 1.
7. **Run summary**: write `runs/{batch}/run_summary.json` with inputs, stage codes, cards, tokens, failures, deferred words, and master merge status.

## 2026-11-28 · Provenance migration and canonical alignment

1. **Fields**: `AcceptedCard` now carries `authored_by` (`human` / `claude` / `llm`), `reviewed_by`, and `review_status` (`unreviewed` / `auto-accepted` / `approved` / `overridden`).
2. **Canonical 2026-11-28**: the LLM 26-card result is the canonical `data/accepted/2026-11-28/accepted.json`, marked `authored_by="llm"`, `review_status="auto-accepted"`. This matches the 26 rows already merged into the master and the rebuilt 26-card delivery txt.
3. **Claude reference**: the 27-card Claude-authored version is preserved at `data/reference/2026-11-28/reference.json`, marked `authored_by="claude"`, `review_status="unreviewed"`.
4. **Verify logic**: `verify` uses `authored_by` to decide whether to attach LLM drafts; legacy files without the field fall back to the `model` / `prompt_version` strings.
5. **Reports** show provenance counts (`authored_by`, `review_status`, `reviewed_by`).
6. **Human review later** sets `reviewed_by` and `review_status` (`approved` or `overridden`); no AI-authored card is ever relabeled human.

## 2026-11-28 · Reference set v1 (81 words, candidate)

1. **Location**: `data/reference/reference-set-v1/reference.json`, `review.csv`, and `README.md`.
2. **Composition**: 25 words from 2026-11-28 (23 carded + `metric`/`robust` deferred) plus 56 historical words from the master table. Includes all 25 known hard-case words, 17 supplements, 3 fallback words, 2 deferrals, and 19 uncommon-sense labels.
3. **Provenance**: 25 entries are `proposed_by=claude` (2026-11-28 reference); 56 are `proposed_by=legacy` (historical master). All are `review_status=unreviewed`; this is a **candidate** set, not human ground truth.
4. **Human review**: fill `review.csv` (`approve` / `change` / `defer` / `skip`). After review, use `reviewed_by=user`; approved entries keep their proposer, corrected entries become `authored_by=human` and `review_status=overridden`.
5. **Missing meanings**: `bear` and `layman` had no master meaning; their notes ask the human to fill.
6. **Purpose**: evaluation and calibration of the local A/B-vs-C/D judge. It is not a per-batch review queue.

## 2026-11-28 · P1c example clarity and fallback

1. **Problem**: a correct sense can be paired with an example that does not clearly demonstrate it. The `implicit` sentence “Implicit within Tylor's definition is the concept that…” is a fronted/inverted construction; the sense is right, but the example is poor. A clearer candidate is “implicit gender bias”.
2. **P1c scope (after P1b)**: prompt v2 asks for a per-candidate `sense_fit` / `clarity` / `issues` assessment and chooses the clearest candidate that supports the sense, not merely the first/highest-priority one.
3. **Fallback policy**: when the sense is established but every usable example is poor, produce a **sense-only fallback card** for now. Do not pair a correct sense with a poor example. `defer` remains for absent/consumed examples.
4. **Validation**: `example_quality=poor` with `recommendation=create` is rejected or forced to review/fallback; `recommendation=fallback` requires a meaning and no `example_id`.
5. **Future extension**: when the model returns `fallback` or `defer`, search a configured additional corpus for examples and send the new candidates back to the LLM. Not part of P1c.
6. **Reference set immutability**: never overwrite a reference label because the model chose a different example. The 81-word set stays as generated; `implicit` stays at `ex_0003`. The LLM's `ex_0006` is evidence for the human to mark `change`, not an automatic correction.
7. **Simple inflections are valid**: `-s` / `-es` / `-ed` / `-d` / `-ing` and irregular forms are matched and highlighted; they must not be excluded or penalized as “form differences”. Learners are expected to recognize them. P1c judges example clarity and sense fit, not inflection.
8. **Reference examples may be “stolen”**: a reference sentence may already be owned by another word in the master or another batch. The reference is a benchmark label, not a production card; do not reject it for this reason. Production dedupe/allocation may hide it from the target word, so evaluation must separate sense-level correctness from card-level availability. An exact example mismatch caused by ownership is not a semantic error. Prefer the clearest example; record ownership/acceptable alternatives when known.
9. **Good-example criterion — decoupling**: sentence complexity is not a defect by itself. A sentence is high quality when the target word's own use is simple and immediately extractable, even if the sentence is structurally complex; word learning and sentence analysis are decoupled. `compact` (“The basic compact underlying representative government…”, simple noun 契约 in a complex quote) is high quality. A sentence is poor when the word's role/meaning is entangled with the complex structure and the learner must parse the sentence first (`implicit` ex_0003).
10. **Dictionary-coverage gap supplement**: add `primary.dictionary_coverage` (`covered`/`partial`/`missing`) and `supplement.trigger` (`none`/`uncommon_primary`/`dictionary_gap`). If the primary sense is missing/partial in Collins and one distinct, common/transferable Collins sense has an independent example, supplement that sense with `trigger=dictionary_gap` and `needs_review=true`. Do not supplement rare/low-value senses; use `no_suitable_example` when there is no independent example. Example: `compact` primary `n. 契约，协定` + supplement `v. 把…压实` from the 2018 CET-4 sentence. The 81-word reference set is not modified automatically.
11. **Legacy multi-sense labels must be resolved to one sense**: historical master meanings may contain several senses and rare idioms. `drift` is the example: the legacy reference has `v. 漂移，逐渐移动；（关系）疏远` with the “drift apart” sentence; the production-constrained LLM chose the common `v. 不知不觉进入（某种状态）` with `drifted into a dream-like state`. The reference is corrected by human review; the rare relationship idiom is not forced. The 81-word set remains unchanged automatically.

## 2026-11-29 · Reference Set v1 human review applied

1. **Scope**: all 81 entries were reviewed from `data/reference/review - 副本.xlsx`; 65 approved, 15 overridden, 1 skipped. The xlsx is unchanged; `reference-set-v1/review_applied.json` is the audit.
2. **Authors unchanged**: 25 `proposed_by=claude`, 56 `proposed_by=legacy`; every entry has `reviewed_by=user`. Human changes are in `human_override`, not in the author field.
3. **Change categories**:
   - 7 example-only changes: `implicit`, `whereby`, `vocal`, `ambiguity`, `campaign`, `constituent`, `intermittent`.
   - 3 fallback → normal: `revenge`, `venue`, `humility` (`fallback_expected=false`).
   - 2 defer → normal: `metric`, `robust` (`defer_expected=false`; reference uses the cross-batch-shared examples from merit/thrive).
   - 3 meaning + example: `bear`, `layman`, `drift`.
4. **No-comment reasons added**: `venue` (兜底补真实例句), `layman` (补释义和真题例句), `humility` (兜底补真实例句), `intermittent` (原条目无可用例句).
5. **Skip retained**: `deform` stays at 81 entries with `review_status=skipped`; not removed. The status is a reference-set decision, not a production skip.
6. **Reference vs production**: `whereby` uses cross-batch-shared `ex_0001`; `metric`/`robust` use examples owned by other words. The reference may keep them; production constraints are evaluated separately.

## 2026-11-29 · Number migration unit list expanded

1. `examples.split_content()` now moves a trailing English number (including decimals and thousands separators) into the Chinese translation when the Chinese starts with a common measure word/unit, not only the original `世纪/年代/年/月/日/岁/%/倍` list.
2. Added units include `万/亿/千/百/十/个/次/种/项/条/份/元/美元/英镑/欧元/米/公里/千米/厘米/毫米/平方米/千克/公斤/克/吨/升/毫升/度/摄氏度/天/周/小时/分钟/秒/多/余/左右/以上/以下` and the existing time/percentage units.
3. Historical master/cards are not modified. The first-batch `residence` card remains a historical artifact; the current parser produces the correct split (`1990年...` on the back).
4. Regression coverage: `tests/test_examples.py::test_number_migration_with_measure_words` (`200万`, `3.5亿美元`).
8. **Local GUI (demo)**: `anki-auto gui` / `anki-auto-gui` opens a tkinter window for selecting the two CSVs, optional batch date, and master-merge toggle. It runs `auto` in a background thread and streams the log. The GUI is a demo and will be reworked; all rules and validation remain in the CLI modules. Shared UI-agnostic helpers are `inputs.py` (batch inference and input snapshot) and `run_view.py` (run summary formatting). Root launchers `start.bat` (Windows) and `start.sh` (Git Bash) open the same GUI and contain no business logic.

## 2026-11-29 · P1b review gate and interactive CLI

1. **Review UX**: human review is the interactive terminal command `anki-auto review --batch ...`, not direct CSV editing. It shows the draft, Collins senses, historical senses, and numbered candidates; actions are approve/change/defer/skip/fallback. Every decision is saved immediately; quitting keeps progress. `review --list` is read-only; `--word` and `--all` reopen items.
2. **Machine contract**: `runs/{batch}/review.json` is the review queue. `accepted.json` remains the source of truth; the review service applies decisions to it. While review is pending, `accepted.json` contains only auto-accepted cards and is **provisional**; do not commit it or build from it until `review.json` has zero pending items. `review.json` is not tracked because it is an intermediate artifact. A future GUI or web page must call the same service (`review.py`) and must not reimplement the rules.
3. **Conservative auto-accept (interim)**: until the A/B-vs-C/D semantic judge is implemented, only high-confidence `create` decisions with no risk flag, no supplement, no deferral, and no `needs_review` auto-accept. Everything else enters review. This is stricter than the eventual A/B auto-accept, not a replacement for the judge.
4. **Review reasons are explicit**: `defer`, `llm_needs_review`, `primary_needs_review`, `confidence_<level>`, `risk_<flag>`, `primary_example_missing`, `supplement_<action>`, and `no_candidates`.
5. **Decisions and provenance**: approve keeps the draft (`reviewed_by=user`, `review_status=approved`); change records `overridden` plus `human_override`; fallback creates a sense-only card; defer enqueues; skip closes an open deferred entry. `authored_by` stays `llm` because the draft is the origin; human intervention is recorded in the review fields.
6. **Pipeline gate**: `auto` pauses with exit 3 when review is pending and does not build or merge. After review, `auto --resume --batch ...` builds, verifies, and merges from the existing accepted. `auto --no-review` keeps P1a behavior. `build` refuses while pending items exist.
7. **Draft changes**: re-running `accept` carries a prior human decision only if the draft decision is unchanged and still valid against the current candidates; otherwise the word returns to pending. This avoids silently applying stale overrides.
8. **Fallback resolves deferred**: a fallback card is a real card, so build now resolves an open deferred entry for primary, supplement, or fallback.
9. **Tests**: 129 tests; P1b covers auto/review splitting, approve/change/fallback/defer/skip, the build gate, `auto` pause/resume, and interactive saving.
10. **Dry-run evidence**: on the real 2026-11-28 `drafts.json`/`candidates.json` copied to a temporary directory, the gate auto-accepts 19 words and queues 6 (`metric`, `herd`, `spell`, `diffuse`, `robust`, `genius`). No project data was modified. This matches the intended policy: supplement decisions, deferrals, low confidence, and a risk flag go to review.

## 2026-11-29 · Distribution and GUI architecture (long-term)

This section records direction, not current implementation scope. The current milestone remains the CLI/service foundation.

1. **Product goal**: a public GitHub tool that can be installed and distributed, with enough extension points for future interfaces and providers. Personal learning data is not part of the public package.
2. **Distribution entry point**: the contract is the console script from `[project.scripts]`:
   ```toml
   [project.scripts]
   anki-auto = "anki_auto.cli:main"
   ```
   End users install via `pipx`, `uv tool`, a GitHub Release wheel, or `pip install`; `python -m anki_auto` is the no-PATH fallback. A repository-root launcher or a machine-level shim is a development convenience only and is not part of the product architecture.
3. **GUI direction**: the long-term GUI is React + Tauri. Python remains the application backend and is integrated as a Tauri sidecar. Rust owns the window, file dialogs, process management, and event forwarding; React owns presentation. Neither Rust nor React reimplements business rules.
4. **Layering**: `core` (pure rules) → `services` (orchestration and storage) → `api` (versioned request/result/progress models) → `interfaces` (CLI, Tauri sidecar, future HTTP). The CLI must become a thin adapter; `cmd_auto` orchestration moves to a service.
5. **GUI protocol**: prefer JSON/JSONL over stdio between Tauri and the Python sidecar. `--json` returns a final result; `--jsonl` emits progress/log/result events. A local HTTP API is a later option, not the first implementation. Machine output goes to stdout; human logs go to stderr; exit codes remain stable (`0` success, `1` hard failure, `2` partial LLM failure, `3` review pending).
6. **CLI splitting policy**: separating orchestration from the CLI is mandatory now; splitting `cli.py` into `cli/commands/*` is useful but not a prerequisite for Tauri. A third-party command/plugin registry is deferred until there is real external demand.
7. **Paths and resources**: package resources (prompts, quality rules) ship inside the wheel and are read with `importlib.resources`; user data (master, accepted, deferred, runs, out, config) lives in a user home selected by `ANKI_AUTO_HOME` or `--home`. The current repository root remains the development default so existing data is not moved implicitly. `init`, `doctor`, and `config` will manage the home. `PROJECT_ROOT = parents[2]` must not be the installed-runtime assumption.
8. **Public repository hygiene**: `data/master`, `data/accepted`, `matieral/`, `runs/`, `out/`, and `.env` are personal data and must not enter the public repo or wheel. The wheel contains code and package resources only. Add a license, English README, CI matrix, wheel/sdist build, and release smoke tests before announcing distribution.
9. **Phasing**: (a) CLI entrypoint, paths/home, and service extraction; (b) JSON/JSONL protocol and thin CLI; (c) packaging and release automation; (d) Tauri GUI. P1c and the A/B semantic judge are feature work and do not block this architecture phase.
10. **Progress (2026-11-29)**: `python -m anki_auto`, repository-root launchers, `--home` / `ANKI_AUTO_HOME`, `init` / `doctor` / `config`, the `weekly` alias, packaged prompt resources, `services/stages.py`, `services/weekly.py`, `api/models.py`, `--json`/`--jsonl` progress output, and the `cli/` package (`parser.py`, `helpers.py`, `commands/*`) are implemented. The CLI is now a thin adapter for the weekly flow. Package metadata (MIT, README), CI matrix, and GitHub Release workflow are also in place; the first public release is pending.

## 2026-11-29 · Project renamed to anki-auto (AA)

1. **Canonical names**: distribution/project `anki-auto`, console command `anki-auto`, GUI command `anki-auto-gui`, Python import package `anki_auto`. The abbreviation is **AA** (Anki Auto); `A&A` is not used because `&` has shell and URL escaping risk.
2. **Pre-release rename**: the old `vocab-cards` / `vocab-cards-gui` console names and `vocab_cards` import package are removed rather than kept as aliases. There are no public releases or external users yet; this is the cheapest point to rename. If a compatibility window is needed later, it can be added as an explicit alias.
3. **Paths**: the default user-data directory is `anki-auto`; the environment variable is `ANKI_AUTO_HOME`. Source checkouts still use the repository root as the development home, so existing repository data does not move.
4. **Entry points**: `pyproject.toml` exposes `anki-auto = "anki_auto.cli:main"` and `anki-auto-gui = "anki_auto.gui:main"`; `python -m anki_auto` remains the PATH-free fallback. Repository launchers are `anki-auto` and `anki-auto.bat`.
5. **Packaging data**: the prompt resource moved with the package and is declared as `anki_auto = ["resources/prompts/*.md"]`.
6. **Scope**: source, tests, launchers, README (English and Chinese), CLAUDE.md, and active docs were updated. Historical personal assets under `matieral/` and user data are not modified.
7. **Verification**: the rename must pass the full test suite and a wheel/clean-venv smoke test before packaging work continues.

## 2026-11-29 · Packaging and release scaffolding

1. **License**: MIT; see `LICENSE`. The package metadata declares MIT and includes the license file.
2. **Package metadata**: `anki-auto` with `readme = "README.md"`, English description, authors, keywords, classifiers, Python 3.11–3.13, and the existing `anki-auto` / `anki-auto-gui` entry points.
3. **Distribution files**: `MANIFEST.in` includes `LICENSE`, both READMEs, `CHANGELOG.md`, and the packaged prompt resources. The wheel contains code and resources only; user data and `matieral/` never enter it.
4. **CI**: GitHub Actions tests Windows/Linux/macOS × Python 3.11–3.13, runs `pytest` and `ruff`, then builds wheel/sdist, runs `twine check`, installs the wheel, and smoke-tests `anki-auto init/doctor` and both CLI entrypoints.
5. **Release**: a `v*` tag runs the release workflow, checks that the tag matches `pyproject.toml`, builds and validates artifacts in a clean venv, then creates a GitHub Release with the wheel and sdist. PyPI is intentionally deferred.
6. **Local build caveat**: the project venv may have an older setuptools; use the default isolated `python -m build` (or upgrade setuptools) rather than `--no-isolation`. CI uses the default isolated build.
7. **Verification**: a wheel build with the new metadata produced `Name: anki-auto`, `License: MIT`, `Requires-Python: >=3.11`, `License-File: LICENSE`, and the README as the long description.

## 2026-11-29 · Personal data separated from the public repository

1. **Private home**: personal learning data and migration assets were moved out of the repository to a sibling private home (`anki-auto`). It now contains `data/master/`, `data/accepted/`, `data/deferred/`, `data/reference/`, `data/raw/`, `matieral/`, `runs/`, and `out/`.
2. **Public repository**: only code, documentation, tests, and public quality rules remain. `data/quality/skip_examples.json` stays public; `data/README.md` documents the policy.
3. **Ignore rules**: `.gitignore` now excludes the entire personal data paths and `matieral/`, not only selected subdirectories.
4. **Usage**: point the CLI at the private home with `--home` or `ANKI_AUTO_HOME`. A source checkout that omits this intentionally sees an empty data home and cannot read personal master/accepted files.
5. **History caveat**: moving files removes them from the current tree, but earlier Git history still contains them. A public release must use a fresh repository or rewrite history; that operation belongs to the project owner.

## 2026-11-29 · Root start launchers removed

1. **Removed**: `start.bat` and `start.sh` at the repository root.
2. **Rationale**: they were thin development conveniences that only ran `python -m anki_auto.cli gui`. The GUI is already reachable through `anki-auto gui` and the packaged `anki-auto-gui` entry point, and the repository root keeps `anki-auto` / `anki-auto.bat` as CLI launchers. The tkinter window is a demo scheduled for replacement by the Tauri GUI.
3. **Docs**: `docs/specs/project-plan-v0-1.md` §P2 no longer lists root start launchers. The earlier 2026-11-29 GUI entry above is left unchanged as a historical record.

## 2026-11-29 · Repository collaboration rules consolidated into key document 002

1. **New key document**: `docs/key/002-public-private-collaboration.md` records the public repository, private data home, and legacy repository roles; runtime `--home` / `ANKI_AUTO_HOME` resolution; secret loading; data flow; and the hard data/secret/Git rules.
2. **AGENTS.md removed**: the root handoff note duplicated `CLAUDE.md` and `docs/`. Its repository-roles and agent rules are now covered by 002, `CLAUDE.md`, and the business specifications; the root file was deleted instead of kept as a second copy.
3. **Index**: `docs/README.md` lists 002 in both the reading order and the document index.

## 2026-11-29 · Release preparation: schema version and packaging metadata

1. **Machine contracts**: `accepted.json` and `review.json` carry `schema_version: 1`. Files without the field load as version 1 for backward compatibility; new writes include it.
2. **Packaging metadata**: `pyproject.toml` uses SPDX `license = "MIT"` and `license-files = ["LICENSE"]`; the deprecated MIT classifier is removed; the build requires setuptools>=77.
3. **Packaged quality rules**: `skip_examples.json` ships under `anki_auto/resources/quality/`; `data/quality/` remains the public copy. The loader prefers a `{home}/data/quality/` override, then the packaged resource.
4. **Release scope**: the first public tag remains `v0.1.0`; PyPI publishing remains deferred; adding the GitHub remote, committing, pushing, and tagging belong to the project owner.

## 2026-11-29 · v0.1.0 published

1. **Release**: `v0.1.0` is published at https://github.com/Kaltsit-is-my-wife/anki-auto-public/releases/tag/v0.1.0 with the wheel and sdist assets.
2. **Publish fix**: the first tag run failed because the `publish` job had no repository context. `--repo "$GITHUB_REPOSITORY"` fixed it; the tag was moved from `3afc376` to `460b483` before the successful rerun.
3. **Post-release metadata**: `[project.urls]`, release install instructions, and current-state documentation were added on `main`. These docs/metadata changes do not require a new tag; future releases will include the new project URLs.

## 2026-11-29 · P1c-1 clarity, fallback, and schema 2

1. **Prompt v2**: `card_decision_v2` asks for per-candidate `sense_fit` / `clarity` / `issues` and primary `example_quality` / `example_issues` / `target_usage_clarity` / `sentence_complexity` / `decoupled`. Ties prefer no risk flags, fewer issues, shorter self-contained sentences, lower sentence complexity, and only then source/year.
2. **Schema 2**: `accepted.json` and `review.json` move to `schema_version=2`; the new fields are optional, so older files remain readable.
3. **Fallback**: `recommendation=fallback` produces a sense-only card. `create` with `example_quality=poor` is rejected; fallback requires a meaning, no example, and no supplement.
4. **Review and reports**: fallback and `decoupled=false` examples enter human review; the review CLI shows quality and per-candidate assessments; reports include clarity, decoupling, complexity, and issue counts.
5. **Validation**: the first v2 draft chose the long `implicit` `ex_0005` sentence; a tie-break rule (no risk flags → fewer issues → shorter/self-contained → lower complexity → source/year) was added. The rerun selected `ex_0006` (“implicit gender bias”) and marked `ex_0003` poor with fronted-structure/proper-noun/abstract-definition issues; `metric` still deferred. `compact` and `drift` remain P1c-2.
6. **Reasoning budget**: the full v2 batch exceeded the old 4000-token cap on several words. The default is now 12000; a length-truncated response can escalate to 24000 from that default. A private `.env` at 4000 reaches 16000 with the default two retries, which handled the current batch.

## 2026-11-29 · SQLite exception for the local dictionary corpus

1. **Decision**: SQLite (`sqlite3` stdlib) is allowed only as a local, read-only, derived corpus cache for the local dictionary lookup feature.
2. **Scope**: the database lives under `{private_home}/corpus/`; it is never the source of truth, never enters the public repository or wheel, and can be rebuilt from the dictionary files.
3. **Rationale**: the corpus has hundreds of thousands of entries and multiple future dictionary formats; an indexed single-file cache is the simplest reliable design. The general ban on application databases remains.
4. **Constraints**: schema/version and parser version are recorded; the build uses a temporary file plus atomic replacement; there are no application writes after build; dictionary files and the corpus stay private.
5. **Alternatives**: a stdlib key-value/offset index was considered but requires more custom code and has weaker tooling.
6. **Multi-dictionary**: each dictionary gets a stable `dict_id`, format adapter, priority, and metadata row; adding a dictionary must not change the card pipeline.

## 2026-11-29 · Independent MDX 2.x reader (no GPL dependency)

1. **Problem**: `mdict-utils` declares MIT in its package metadata/PyPI entry, but its bundled `readmdict.py` header explicitly says GPLv3 (and the package also ships an Anti-996 license). The MIT metadata cannot relicense that source file. No clean drop-in MDX reader was found on PyPI (`readmdict` has the same GPL header; `mdict`/`pymdict` are unrelated).
2. **Decision**: implement an independent minimal MDX 2.x reader in `src/anki_auto/corpus/adapters/mdx_reader.py`. `mdict-utils` is not imported, bundled, or required at runtime.
3. **RIPEMD-128**: the key-info decryption helper is the MIT-licensed `zhansliu/writemdict` implementation, vendored in `_ripemd128.py` with attribution and `THIRD_PARTY_NOTICES.md`.
4. **Validation**: the independent reader produced 34,414 entries byte-for-byte identical to the mdict-utils output during development; `corpus inspect`/`build` pass after uninstalling `mdict-utils`.
5. **Scope**: engine 2.x, unencrypted key/record blocks, zlib/raw compression. LZO blocks and encrypted record blocks raise clear errors instead of guessing. Re-inspect after a dictionary engine/version update.

## 2026-11-29 · Lookup uses the existing LLM decision pipeline

1. **Input**: the user supplies only a word or a word list; there is no manual CET/Collins picker.
2. **Candidate material**: after lookup and deduplication, all CET examples and Collins senses are sent to the existing LLM decision stage.
3. **Decision**: the LLM chooses the meaning(s) and example(s), including supplement/fallback/defer, exactly as in the weekly CSV path.
4. **Human role**: the existing review queue remains the only human intervention for flagged cases; `--no-review` remains the P1a bypass. The lookup entry does not add a second card-building path.
5. **Output**: lookup batches reuse `words.json` / `plan.json` / `candidates.json` / `drafts.json` / `accepted.json` and the existing build/verify/export code.
6. **All deduped material**: lookup sends every passable CET example and all Collins senses to the LLM after master/cross-batch/within-batch deduplication. The weekly five-candidate cap does not apply to lookup.
7. **Old words**: if the word already exists in the master, report the existing record and stop. `--force` reprocesses it explicitly.
8. **Review**: the review gate is on by default; `--no-review` is the full-auto bypass. There is no `--no-preview` flag.
9. **Export**: lookup does not merge the master automatically. The Anki txt / candidate export is produced first; `--merge` is explicit. The export management policy is still to be decided.

## 2026-11-29 · Notebook defers LLM processing

1. **No immediate LLM on lookup**: `lookup WORD` only queries the corpus, parses CET examples/Collins senses, and displays records. It does not call the LLM, build cards, or export.
2. **No automatic notebook add**: `lookup` does not mutate the notebook. The user adds words explicitly with `notebook add`.
3. **Notebook storage**: `{private_home}/notebook/notebook.json`; it is an input list, not the fact source. Status values are `pending`, `review_pending`, `processed`, `skipped`, `deferred`, `failed`.
4. **Deferred processing**: `notebook process` runs the existing per-word LLM pipeline over pending entries (implemented 2026-11-29). Each word still gets its own LLM call; there is no multi-word prompt or shared decision array. Old words are skipped unless `--force`; a pending review exits 3 and `--resume --batch` completes build/verify.
5. **Query/statistics entry**: `notebook list` and `notebook stats` are the read-only way to check counts and item status at any time.
6. **Weekly flow unchanged**: the CSV weekly flow keeps its immediate processing behavior; notebook processing is separate and manual.

## 2026-11-29 · Export manifest and explicit master merge

1. **Export manifest**: after a successful notebook build/verify, `runs/{batch}/export_manifest.json` records accepted/txt hashes, card counts, verification status, export time, merge time, backup path, and master before/after counts.
2. **Explicit merge**: `anki-auto merge --batch NAME` is run only after the Anki txt has been imported. It backs up the master, merges the batch idempotently, and updates the manifest with `merged_at` and `import_confirmed=true`. `notebook merge` is an alias.
3. **Dry run**: `--dry-run` projects master counts without modifying it; a rerun of an already merged batch projects no net change because the batch rows are replaced.
4. **Empty batches**: 0-card batches are marked `empty` in `anki-auto exports` and cannot be merged.
5. **Unmerged dedupe**: accepted batches not yet present in the master participate in plan/candidate deduplication and cross-batch front verification until they are merged.
6. **No automatic merge**: notebook processing and weekly flows do not merge the master automatically; merge is an explicit post-import action.
7. **Unified post-import merge (2026-11-29)**: `anki-auto merge --batch` is the general command; `notebook merge` is an alias. `weekly`/`auto` default to no merge, `--merge` opts into the old automatic post-verify merge, and `--no-merge` is retained as a compatibility no-op. The master is updated only after the user confirms the Anki import.
8. **Optional LLM concurrency (2026-12-02)**: `notebook process`, `draft`, and `weekly` accept `--concurrency N` (`1..20`, default `10`). It parallelizes per-word requests only; cache keys, output order, failure lists, and accepted-card order remain deterministic. The cap is client-side and does not imply a provider quota.

## 2026-12-26 · Supplement Repair Pass (Longman evidence)

1. **Trigger**: after the first LLM draft, run a second focused call only when the primary is usable and the supplement is `no_suitable_example`/`needs_review` without an example, and the word has Longman bilingual examples.
2. **Evidence pack**: send only the fixed primary context, Collins senses, and up to 8 Longman bilingual examples (source/example_id/en/zh); Longman definitions are not sent.
3. **Prompt**: `supplement_repair_v1.md`; the model may create a supplement only from the evidence IDs or return `no_suitable_example`.
4. **Merge into draft**: selected Longman evidence is appended to the word's candidates, `supplement.trigger` is derived (`common_polysemy` for a common primary, `uncommon_sense` for an uncommon primary), and supplement cards still enter review.
5. **Safety**: primary is never modified; failed/invalid repair keeps the original no-suitable state; `manifest` is the first intended evaluation target; `ballot` already had Longman candidates because its primary CET example was owned by another word.

## 2026-12-26 · Explicit same-word replacement plan

1. **Detection**: a forced re-run records old master rows in `Plan.replacements` (`word`, `old_batch`, `old_type`, `old_front_en`, `old_meaning`, `classification=same_word_replacement`).
2. **Verify classification**: same-word/same-front replacement duplicates are warnings with the old owner; different-word duplicates remain hard errors. The report includes `replacements` and `same_word_replacement_fronts`.
3. **Merge**: `merge_delta` removes the recorded old `(word, batch)` rows atomically with adding the new batch rows; `merge_batch` writes `replacement_rows_removed` into the manifest and uses the normal backup.
4. **Fallback safety**: without an explicit replacement record, the old cross-batch duplicate error remains. `engagement` was the first real case; its old `2026-10-18` row was replaced after explicit authorization.

## 2026-12-20 · Example generation-date suffix in Anki txt

1. **Format**: every non-fallback card's English example in the final Anki txt ends with `[YYYY-MM-DD]`.
2. **Date source**: the batch generation date (the `YYYY-MM-DD` in the batch name; otherwise the build date), not the Anki import date.
3. **Scope**: the suffix is only for the txt front. `front_en_plain`, master `front_en`, and cross-batch dedup use the undated English sentence; `pairs_from_cards_file()` strips the suffix before duplicate checks.
4. **Fallback cards**: no English example, so no date suffix.
5. **Existing txt files**: not rewritten automatically; a new build/rebuild gets the suffix.

## 2026-12-16 · Common-polysemy splitting (prompt v3)

1. **Problem**: `trial` is commonly tested in both “审判/审讯” and “试验/测试”; the senses are frequent and semantically far apart. Prompt v2 only described common+uncommon supplements, so the LLM chose one sense (legal) and the experiment sense would be lost.
2. **Prompt v3**: `card_decision_v3` explicitly asks the LLM to split two common, high-frequency, semantically distant senses when each has an independent clear example, and adds `supplement.trigger` (`none` / `uncommon_sense` / `common_polysemy`).
3. **Code guard**: reverse supplements remain rejected by default; the common-polysemy split is accepted only with `trigger="common_polysemy"`. Supplement cards still enter the review queue.
4. **Held card**: the `trial` legal primary remains in `2026-12-16-trial`; the experiment supplement is stored in `{private_home}/data/holding/held_cards.json` and is not in master or Anki until the weekend conversion.
5. **Issue record**: P46 in `docs/key/001-issues-and-fixes.md`.

## 2026-12-12 · Local Ollama 4B evaluation

Tested `qwen35-4b` on 10 words from the human-reviewed 2026-11-28 reference set, using the same candidates and prompt v2 through Ollama native `/api/chat` with `think:false`, `format:json`, temperature 0, and 16k context.

- JSON parse/schema: 10/10.
- Business-rule validation: 5/10.
- Exact primary example match: 2/10.
- Among the 5 valid results, sense choices matched the reference.
- Latency: about 5–6 seconds/word; 3.4 GB VRAM.
- Failure modes: reverse supplements when `uncommon_sense=false` (shallow, diffuse, spell, herd), and an over-conservative fallback for genius.

**Decision**: do not delegate production card decisions to the local 4B model. Cloud remains the production LLM; 4B may be used only for local experiments or review suggestions. Revisit only with a stronger model, stronger structured-output constraints, and a larger reference evaluation. This does not change the current cloud-only P1 default.

## 2026-12-05 · Pure-word CSV and review UI

1. **Pure-word entry**: `anki-auto words --csv PATH --batch NAME` reads a UTF-8 word-list CSV (header `单词`/`word`/`生词`, or a single column), snapshots it under `data/raw/{batch}/input/`, adds words to the notebook, and runs the corpus-backed per-word pipeline. No CET/Collins CSV is required.
2. **Column detection**: the word column is found by header, never by a hard-coded index; multi-column CSVs without a recognized word header are rejected.
3. **Scope**: the entry processes only the CSV's words (`only_words`), not unrelated pending notebook entries; old master words are skipped unless `--force`.
4. **Review UI**: `review --gui` is a local tkinter presentation layer over `review.py`; all decisions are applied by `apply_decision` and saved immediately to the same review/accepted/deferred files. No business rules live in the UI.
5. **Longman fallback (2026-12-05)**: Longman 6th is an explicit `fallback` dictionary role (`cet`/`collins`/`fallback`), not inferred from MDX format. Only adjacent `<expen>/<expcn>` bilingual examples are used. Fallback examples are eligible only when the CET pool has no selected candidate after deduplication and quality filtering; Longman never overrides primary sources. Fallback candidates carry `fallback_used`/`fallback_source`, use the `longman:ex_*` namespace, and force the review reason `fallback_example`.

## 2027-01-02 · User data home migration

1. **Location**: the personal data home moved from `D:\01_Projects\me\anki-auto-private` to `D:\02_Study\英语一\生词本\anki-auto`; the old directory no longer exists.
2. **Environment**: the Windows user environment variable `ANKI_AUTO_HOME` points to the new home. The private `.env` moved with the home; no path settings were inside it.
3. **Path references**: 35 JSON/Markdown/text files under the new home had old absolute paths rewritten (231 replacements); public docs were updated to the new home path and `/path/to/anki-auto`.
4. **Data**: corpus and dictionaries moved without rebuilding; master, accepted, out, runs, reruns, notebook, holding/discarded remain intact.
5. **Deferred optimization**: per-entry zlib compression of corpus HTML is recorded in `docs/specs/project-plan-v0-1.md` P3, not part of this migration.

## 2027-01-02 · Approve-primary review action

1. **Action**: `ReviewDecision.action="approve_primary"` approves the draft primary card and drops the draft supplement; it is exposed as `p` in the terminal review and “仅保留主卡 (p)” in the GUI.
2. **Provenance**: accepted primary cards use `review_status="overridden"`, `reviewed_by="user"`, and `human_override.action="approve_primary"` with the dropped supplement ID/meaning recorded.
3. **Use case**: `rhyme` and `vibrant` from 2027-01-02 had usable primary cards but unnecessary supplements; their supplements were dropped without deferring the primary cards. `distill` and `atmospheric` remain deferred because their supplement evidence is insufficient.

### 2027-01-02 · Change dialog supplement fields

- Removed the GUI change-dialog “丢弃草稿补卡” checkbox; dropping a supplement now uses the explicit “仅保留主卡 (p)” action (`approve_primary`).
- Added supplement example and supplement meaning selectors to the change dialog so a reviewer can keep, replace, or add a supplement independently of the primary card.
- The service-level `drop_supplement` field and the CLI `change` drop path remain for compatibility.
