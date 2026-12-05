# Local Dictionary Corpus Integration v0.1

> Status: draft
> Owner: project owner
> Last reviewed: 2026-11-29
> Supersedes: none
> Related: `docs/specs/workflow-llm-handbook-v0-1.md`, `docs/specs/asset-inventory-2026-11-28.md`, `docs/specs/project-plan-v0-1.md`, `docs/key/002-public-private-collaboration.md`

## 1. Purpose and scope

This document is an incremental design for adding a local dictionary corpus and a
word-lookup entry to the existing card pipeline. It does not replace the rule
handbook; card format, LLM boundaries, review rules, deduplication, and hard
validation remain authoritative there.

The plan adds:

1. A lookup entry: input a word or a word list, read dictionary entries locally,
   reuse the existing parser/candidate/card pipeline.
2. A larger example pool from the dictionary entries already used by Eudic,
   instead of relying only on weekly CSV exports.
3. A retained CSV batch entry; both entries must share the same parsing,
   candidate, LLM, review, build, and verify code.

The plan does not:

- fetch online dictionary APIs;
- use MDD audio/image resources;
- change card output rules (the rule handbook remains authoritative);
- bypass master deduplication or human review.

## 2. Data sources

| Source | Format | Role | Status |
|---|---|---|---|
| CET / real-exam dictionary | Eudic official `.eudic` file | Primary exam examples and exam context | Production adapter implemented (18,850 entries) |
| Collins dictionary | `.mdx` + `.mdd` pair | Senses and supplement material | Independent MDX reader verified (34,414 entries); MDD ignored |
| Longman 6th | `.mdx` | Bilingual example fallback only | MDX 2.0, UTF-8, 157,387 entries; only `<expen>/<expcn>` pairs are used |

Requirements:

- Use the exact files currently loaded in the project owner's Eudic setup.
- Do not substitute a downloaded "same-name newer version"; entry structure and
  source labels may differ.
- Record each file name and SHA-256 in corpus metadata.
- The `.eudic` format is not assumed to be MDX-compatible. If M0 finds no reliable
  parser, keep the CET CSV path for CET material and use the MDX only for
  Collins until a safe `.eudic` reader is identified.

## 3. Architecture

```text
source adapters
  ├─ eudic_source   (.eudic)  ─┐
  └─ mdx_source     (.mdx)    ─┴→ normalized entries (word + raw HTML)
                                      ↓
                               corpus build / index
                                      ↓
word input → lookup → parser reuse → plan → candidates → draft
          → review → build → verify → user imports Anki → explicit merge
```

- Source adapters isolate format-specific extraction. They return a normalized
  `word` and the original entry HTML; they do not make card decisions.
- The CET CSV entry remains a supported path. It reads the word list and, when
  needed, uses CSV definitions as fallback material when the local corpus has no
  entry.
- `parse_examples` / `parse_collins` and later stages are reused; do not create a
  second card-building pipeline.
- The LLM receives only the word, parsed senses, and candidate examples; never
  the raw HTML dump, dictionary files, or the full corpus.

## 4. Corpus storage (Option A selected: SQLite)

A local read-only corpus is needed because exact lookup over hundreds of
thousands of entries should not re-parse the source files on every run.

### Option A: SQLite (selected 2026-11-29)

- Python stdlib `sqlite3`; single-file read-only cache.
- Fast indexed lookup, transactional build, simple backup.
- The general `CLAUDE.md` rule still bans application databases. The owner
  approved a narrow exception: SQLite is a derived, read-only corpus cache in
  the private home; it is never the source of truth and never enters the public
  repository. The decision is recorded in `docs/decisions.md`.
- Scope: `{private_home}/corpus/`; rebuildable from the dictionary files;
  schema/parser versions recorded; build uses a temporary file plus atomic
  replacement; no application writes after build.

Minimal multi-dictionary schema:

```sql
CREATE TABLE dictionaries (
    dict_id TEXT PRIMARY KEY,       -- stable id, e.g. 'cet-exam' | 'collins'
    display_name TEXT NOT NULL,
    format TEXT NOT NULL,           -- 'eudic' | 'mdx' | future formats
    priority INTEGER NOT NULL DEFAULT 100,
    enabled INTEGER NOT NULL DEFAULT 1,
    source_hash TEXT,               -- source file SHA-256
    entry_count INTEGER DEFAULT 0,
    parser_version TEXT,
    built_at TEXT
);

CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    dict_id TEXT NOT NULL REFERENCES dictionaries(dict_id),
    word TEXT NOT NULL,
    word_norm TEXT NOT NULL,
    entry_html TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE INDEX idx_entries_lookup ON entries(dict_id, word_norm);
CREATE INDEX idx_entries_word ON entries(word_norm);

CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT                     -- schema_version, corpus build time, source paths
);
```

Adding a dictionary means inserting a `dictionaries` row and rebuilding only
that dictionary's entries; the card pipeline does not change. Lookup queries all
enabled dictionaries in priority order and returns results with their
`dict_id`/display name so provenance is visible.

### Option B: stdlib key-value or offset index (not selected)

- `dbm` / `shelve` or a custom offset table plus a raw HTML blob.
- Avoids SQLite but requires more custom code, has cross-platform `dbm` backend
  caveats, and needs its own rebuild/corruption handling.
- Retained as an alternative if the SQLite exception is ever withdrawn.

The storage decision was made on 2026-11-29: Option A. Implementation starts
only after M0 format inspection.

## 5. Corpus inspect and build

### 5.1 Inspect first

`corpus inspect` must run before any full build:

1. Read format metadata (entry count, encoding, format version where available).
2. Sample 30–50 entries and compare with known CSV material:
   - CET `.eudic`: `media_title="...">` blocks, exam tags, Chinese/English
     layout, source/year fields.
   - Collins `.mdx`: numbered `[POS]` senses, `★` prefixes, `See also` handling.
3. Use known historical words from parsed assets for a first sanity check.
4. If the sampled structure does not match, stop and report; do not build.

### 5.2 Build

- Store the original HTML without destructive cleaning; parser upgrades can
  rebuild from the stored HTML.
- Normalize `word_norm` conservatively (lowercase, trim whitespace).
- Keep duplicate headwords and mark them; lookup defaults to the last entry,
  matching Eudic's overwrite behavior, and reports duplicates.
- Use a temporary file plus atomic replacement so a half-built corpus is never
  queried.
- Produce `build_report` with entry counts, duplicates, anomaly samples, source
  hashes, parser version, and build time.

### 5.3 Storage location

Dictionaries and corpus artifacts belong to the private data home, not the public
repository:

```text
anki-auto-private/
├─ dictionaries/     # .eudic, .mdx, .mdd
└─ corpus/           # corpus index/database, build reports
```

Add `*.mdx`, `*.mdd`, `*.eudic`, and `*.sqlite` to the public `.gitignore` as a
defensive measure, but do not rely on ignore rules as the only protection.

## 6. Lookup behavior

- Normalize the query and look up `word_norm`.
- If not found, try conservative inflection reduction (reuse `make_forms`
  reverse logic, e.g. `curricula → curriculum`).
- If still missing, report "not in corpus" explicitly; never fabricate or
  silently switch to an online source.
- Support multi-word keys by exact match in v0.1; no fuzzy search.
- Ignore `sound://`, image references, and MDD resources during parsing.
- If an entry has no example but has a sense, use the existing fallback rules and
  list it for review.

## 7. Entry points and CLI

Proposed command surface (names may change before implementation):

```text
anki-auto corpus inspect --source eudic|collins
anki-auto corpus build
anki-auto lookup WORD --json
anki-auto notebook add WORD...
anki-auto notebook list [--status ...] [--json]
anki-auto notebook stats [--json]
anki-auto notebook remove WORD...
anki-auto notebook process [--force] [--no-review] [--retry-failed] [--batch NAME]
anki-auto notebook process --resume --batch NAME
anki-auto exports
anki-auto merge --batch NAME
anki-auto weekly --cet ... --collins ...   # retained CSV entry
```

- The lookup entry runs `lookup → parse → plan → candidates → draft → review →
  build → verify` and uses the same batch/home/artifact conventions.
- **The human supplies only the word or word list.** There is no per-card
  CET/Collins picker: after lookup and deduplication, all CET examples and
  Collins senses are candidate material, and the existing LLM decision stage
  chooses the meaning(s) and example(s).
- **All deduped examples are sent.** The weekly five-candidate cap does not
  apply to lookup; every passable CET example and all Collins senses go to the
  LLM after master/cross-batch/within-batch deduplication.
- **Old words**: if the word is already in the master, report the existing
  record and stop; `--force` reprocesses it explicitly.
- **Deferred processing**: `lookup` does not call the LLM or add the word to
  the notebook automatically. `notebook add` accumulates words; `notebook
  process` later runs the existing per-word LLM pipeline over pending entries.
  The notebook is an input list, not the fact source.
- The review queue remains the only human intervention for flagged cases
  (low confidence, risk, supplement, fallback, or deferral); `--no-review`
  keeps the existing P1a bypass (there is no `--no-preview` flag).
- **Export does not merge the master automatically.** Lookup writes the Anki
  txt / candidate first; `--merge` is explicit. The export management policy is
  still to be decided.
- Batch ids may use a date plus an entry marker (for example
  `YYYY-MM-DD-lookup`) so lookup and CSV runs do not collide.
- The single-word and word-list paths must use the same code after `parse`.

## 8. Relationship to existing assets

| Asset | Treatment |
|---|---|
| Historical parsed JSON (`parsed_v5.json`, `parsed_v6.json`, etc.) | Acceptance baseline for corpus parsing; keep read-only in private material |
| Master table | Continue to drive deduplication and cross-batch front checks |
| Rule handbook v0.1 | Card format, LLM boundary, review, and validation remain authoritative |
| Weekly CSV exports | Retained as an optional batch entry, not the only source |
| MDD bundle | Ignored in v0.1 |

The historical parsed JSON files are in the private material package
(`matieral/词卡项目迁移资产包_2026-11-28/parsed/`).

## 9. Acceptance

### 9.1 Corpus acceptance

1. Take words from the 2026-11-21 and 2026-11-14 batches.
2. Look them up through the new corpus and parse them.
3. Compare with `parsed_v5.json` / `parsed_v6.json`:
   - English example text match rate ≥ 95%, allowing known historical CJK
     split/punctuation fixes;
   - source and year fields exactly match;
   - list every difference with a cause (dictionary version / parser rule /
     genuine anomaly).
4. Spot-check Collins sense counts and fields.
5. Do not switch the main pipeline until the acceptance passes.

### 9.2 Lookup end-to-end acceptance

- 10 unprocessed words: lookup → LLM decision → review/build → all hard
  validations pass; no manual CET/Collins picker is required.
- 5 processed words: correctly skipped and reported.
- 3 words absent from the corpus: explicit missing report, no fabrication.
- Repeated runs of the same word produce the same result (cache works).
- CSV regression: run the 2026-11-21 CSV through the new pipeline and confirm the
  card structure follows the existing rules.

## 10. Milestones

| Phase | Content | Dependency |
|---|---|---|
| M0 | Inspect the provided Collins `.mdx` + `.mdd` and CET `.eudic` files; confirm format support | M0a/M0b complete 2026-11-29 (findings in 13.10/13.11); M1 next |
| M1 | Corpus build + index + build report; §9.1 acceptance (complete 2026-11-29; Longman added 2026-12-05: 210,651 entries, ~1,100 MiB) | M0 |
| M2 | Lookup data layer + `lookup WORD --json` (complete 2026-11-29) | M1 |
| M3a | Notebook storage + `add/list/stats/remove` (complete 2026-11-29) | M2 |
| M3b | `notebook process`: per-word LLM → review → build/verify (complete 2026-11-29) | M3a |
| M4 | Export/merge management: manifest, explicit master merge, unmerged-batch dedupe (complete 2026-11-29) | M3b |

## 11. Open items

1. Review and productionize the `.eudic` prototype parser; do not rely on the
   encrypted header index.
2. Confirm that the CSV batch entry remains supported long term (recommended).
3. Decide whether the dictionary root stays `{home}/dictionaries` or becomes
   configurable via `ANKI_AUTO_DICTIONARIES`.
4. LLM provider/model is already decided for the existing pipeline: DeepSeek
   Flash. It is not an open item for this plan.

## 12. Compliance and data policy

- Dictionaries and corpus databases are for personal local study only.
- Never commit `.eudic`, `.mdx`, `.mdd`, corpus databases, or bulk extracted
  entries to the public repository or any public artifact.
- Do not distribute dictionaries, databases, or bulk example exports.
- Send only minimal per-word material to the LLM API; never upload a whole
  dictionary or corpus.
- Card deliveries contain the learner's cards, not bulk dictionary content.

## 13. Implementation blueprint

This section turns the plan into concrete modules and work packages. Names may
change slightly during implementation, but the boundaries should remain.

### 13.1 Module layout

```text
src/anki_auto/
├─ corpus/
│  ├─ __init__.py
│  ├─ models.py          # DictionaryMeta, SourceInfo, RawEntry, BuildReport
│  ├─ registry.py        # extension/format → adapter registry
│  ├─ store.py           # SQLite schema, build connection, read-only lookup
│  ├─ inspect.py         # scan, sample, format probe, inspect report
│  ├─ build.py           # M1 full build; per-dictionary incremental later
│  ├─ lookup.py          # exact lookup, conservative forms, merged results
│  └─ adapters/
│     ├─ base.py         # DictionaryAdapter Protocol
│     ├─ mdx.py          # Collins MDX; MDD ignored
│     ├─ mdx_reader.py   # independent MDX 2.x reader
│     ├─ _ripemd128.py   # MIT RIPEMD-128 helper for key info
│     └─ eudic.py        # CET .eudic production adapter
├─ cli/commands/corpus.py
└─ cli/commands/lookup.py
```

Do not put format detection, SQL, or CLI presentation into `planner.py` or
`services/stages.py`. The corpus package is independent of card generation.

### 13.2 Adapter interface

```python
class DictionaryAdapter(Protocol):
    format: str
    extensions: tuple[str, ...]

    def inspect(self, path: Path) -> SourceInfo: ...
    def iter_entries(self, path: Path) -> Iterator[RawEntry]: ...
```

- `RawEntry` contains `dict_id`, `word`, `word_norm`, `entry_html`,
  `entry_hash`, and the source file.
- Adapters never make card decisions and never call the LLM.
- `MdxAdapter` reads the MDX header/encoding and iterates entries; the `.mdd`
  sibling is ignored in v0.1.
- `EudicAdapter` was confirmed feasible by the M0b prototype. Productionize the
  prototype parser behind the adapter interface; keep CET on CSV until the
  adapter passes the same acceptance checks.

### 13.3 Settings and dictionary registry

Add to `Settings`:

- `dictionaries_root`: default `{home}/dictionaries`;
- `corpus_path`: default `{home}/corpus/corpus.sqlite`;
- optional `ANKI_AUTO_DICTIONARIES` override for a dictionary root on another
  drive.

Dictionary folders are stable ASCII ids:

```text
{home}/dictionaries/
├─ cet-exam/          # dict_id = cet-exam
│  └─ <official .eudic>
├─ collins/           # dict_id = collins
│  ├─ <collins>.mdx
│  └─ <collins>.mdd
└─ <future-dict>/
   └─ ...
```

The folder name is the `dict_id`. A folder may contain one primary source file
plus companion files; multiple competing primary files are an inspect error.
`priority` and `enabled` are stored in SQLite, not edited by hand.

### 13.4 Build and lookup workflow

Build:

1. Scan `dictionaries_root` and resolve an adapter by extension.
2. Run inspect; refuse to build unsupported or structurally changed sources.
3. Build into a temporary SQLite file, then `os.replace` the live corpus.
4. Insert one `dictionaries` row per source and its entries; record source
   hash, entry count, parser version, and schema version.
5. Write `corpus/build_report.json`.

Lookup:

1. Normalize the query and select enabled dictionaries ordered by priority.
2. Exact `word_norm` lookup first.
3. Conservative fallback: irregular plural reverse map and simple suffixes
   (`-s`, `-es`, `-ed`, `-ing`); no aggressive stemming.
4. Return all matches with `dict_id` and display name; missing words are an
   explicit report, never a fabricated result.

### 13.5 Pipeline integration

Add a `records_from_lookup()` boundary that converts lookup results into the
same `WordRecord` shape used by the CSV path. It must reuse the existing
`parse_examples` / `parse_collins` functions; do not write a second parser or
card builder.

A lookup batch writes the same artifacts:

```text
runs/{batch}/words.json
runs/{batch}/plan.json
runs/{batch}/candidates.json
runs/{batch}/drafts.json
```

Use a batch id such as `YYYY-MM-DD-lookup` so lookup and CSV batches cannot
collide. After `candidates.json`, call the existing draft/review/build/verify
services unchanged.

The lookup entry has **no manual CET/Collins selection step**. It sends all
deduplicated CET examples and Collins senses to the existing LLM decision
stage; the model chooses the meaning(s) and example(s), and the existing review
gate handles low-confidence/risk/supplement/fallback cases. Lookup calls
`build_candidates` with no five-item cap, unlike the weekly flow. If the word
already exists in the master, the default is to report the existing record and
stop; `--force` reprocesses it. Export does not merge the master unless
`--merge` is explicit.

### 13.6 CLI surface

```bash
anki-auto corpus inspect [--dict-id collins]
anki-auto corpus build                 # M1 full rebuild; no per-dictionary build yet
anki-auto lookup implicit --json
anki-auto lookup --words-file words.txt --batch 2026-11-29-lookup   # M3
```

- `corpus` commands manage the private index only.
- `lookup --words-file` runs the full card pipeline through the existing
  service layer.
- `--home` / `ANKI_AUTO_HOME` continue to select the data home;
  `ANKI_AUTO_DICTIONARIES` optionally selects a different dictionary root.
- Machine-readable output uses `--json`; human logs go to stderr.

### 13.7 Tests and CI

- Unit tests use fake adapters and synthetic entries; real dictionaries never
  enter CI.
- Store tests cover schema creation, duplicate headwords, priority ordering,
  build report, and atomic replacement.
- Lookup tests cover exact match, irregular plural fallback, missing words, and
  disabled dictionaries.
- Integration tests prove `records_from_lookup()` produces the same
  `WordRecord` contract as the CSV path for a small fixture.
- Real MDX/`.eudic` acceptance is a manual M0/M1 step, not a CI dependency.

### 13.8 M0a and M0b

**M0a — Collins MDX inspect (completed 2026-11-29; findings in 13.10)**

1. Evaluate an MDX reader library against the actual file
   (`dictionaries/collins/*.mdx`).
2. Read header metadata: encoding, format version, encryption flag, entry count.
3. Sample 30–50 entries and inspect HTML structure: numbered `[POS]` senses,
   `★` prefixes, `See also`, script/style/resource links.
4. Look up known words (`implicit`, `metric`, `shallow`, `spell`, `compact`,
   `drift`) and compare the extracted HTML/senses with CSV material.
5. Record the report in the private home (`corpus/m0a_mdx_report.json`), not in
   the public repository.

**M0b — CET `.eudic` inspect (completed 2026-11-29; findings in 13.11)**

The prototype parser confirmed the format is readable without modifying Eudic:
zlib-compressed 16 KiB blocks reconstruct the HTML stream, and entries expose
native English/Chinese example fields. The remaining work is productionization,
not format discovery.

### 13.9 Risks

- The independent MDX reader targets engine 2.x with zlib/raw blocks; LZO,
  encrypted record blocks, and future engine versions raise clear errors and
  require a new reader/inspect pass.
- The `.eudic` parser is reverse-engineered and tied to this dictionary version;
  review it before production use, record the source hash, and re-run M0 after
  dictionary updates.
- Dictionary and corpus files are copyrighted personal-use material; they must
  stay in the private home and never enter CI, the public repo, or the wheel.
- SQLite is allowed only as the private read-only corpus cache; do not let it
  become an application database or a second source of truth.

### 13.10 M0a findings (2026-11-29)

The Collins MDX (`柯林斯高阶英汉双解学习词典.mdx`) was inspected in M0a with
`mdict-utils 1.3.14` as a development oracle; production now uses the
independent reader:

- 34,414 entries; engine 2.0; UTF-8; no passcode required.
- Load 0.047 s; full iteration 2.283 s.
- Entries are styled HTML (`<span>`, `class=`, `style=` on every entry).
  Passing raw HTML to `parse_collins_senses` returns 0 senses; stripping tags
  and entities first makes the existing parser work.
- 2026-11-28 CSV comparison: `implicit`, `metric`, `shallow`, and `spell`
  matched exactly.
- `parsed_v6.json` (85 words): 78 exact; 3 missing (`curricula`, `excavation`,
  `fertility`); 4 with more MDX senses (`absorb`, `bond`, `contest`,
  `curriculum`).
- `parsed_v5.json` (27 words): 23 exact; 1 missing (`violation`); 3 with more
  MDX senses (`expectancy`, `issue`, `literate`).
- Missing words are mostly derived nouns or plural forms not used as MDX
  headwords. Lookup must report missing headwords and may use conservative
  plural fallback; do not use aggressive derivational stemming.

License resolution: `mdict-utils` was removed as a runtime dependency. The
production reader is independent; only its RIPEMD-128 helper is adapted from
the MIT-licensed `zhansliu/writemdict`, with attribution in
`THIRD_PARTY_NOTICES.md`. The independent reader reproduced all 34,414 entries
byte-for-byte during development and works after `mdict-utils` is uninstalled.

The private report is at `{private_home}/corpus/m0a_mdx_report.json` and
`m0a_mdx_report.md`. M0b findings are in 13.11.

### 13.11 M0b findings (2026-11-29)

The CET `.eudic` file (`en_tiku.eudic`, 94,715,691 B) was inspected with the
owner-provided prototype parser; the results were reproduced locally.

- **Structure**: an encrypted/obscured header (~133,787 B) is skipped; the data
  area is one 270,778,368 B HTML stream split into 16,384 B zlib blocks
  (16,527 blocks, seamless); the tail resource index is ignored.
- **Entries**: 18,850 extracted, no duplicate `word_norm`; the prototype SQLite
  is 271.1 MB.
- **Entry format**: separator `<script src="eures://en_tiku.js">`; word header
  `eudic_tiku_wordrepeat`; examples use `media_title`, `<p class="line">`, and
  `<p class="exp">`. English and Chinese are already separated, so this entry
  does not need the CSV CJK split rules.
- **Same-source acceptance**:
  - `parsed_v6.json`: 83/85 words found (`revenge`, `venue` are the two fallback
    words); 1,111 exact + 86 prefix / 1,214 examples = **98.6%**.
  - `parsed_v5.json`: 27/27 words found; 458 exact + 34 prefix / 514 examples =
    **95.7%**.
  - 2026-11-28 batch: all 25 words found; 94/97 candidate examples matched; the
    3 missing are CSV-era fragments/truncated candidates.
- **Productionization notes**: replace the prototype schema with the
  multi-dictionary schema; add `entry_hash`, `dict_id='cet-exam'`, parser
  version, and atomic build; make word extraction more robust than a hardcoded
  Chinese phrase; parse source/year/priority from `media_title`; optionally
  parse exam tags (`data-pos`, `data-lijutype`); review the prototype parser
  before moving it into `corpus/adapters/eudic.py`.
- **Format risk**: reverse-engineered and tied to this fixed dictionary version;
  record the source SHA-256 and re-run M0 after updates. The encrypted header
  index is not needed.
- **Private prototype**: `dictionaries/cet/build_tiku_corpus.py`, report
  `dictionaries/cet/en_tiku词典解析验证报告_2026-11-29.md`, DB
  `corpus/corpus_tiku.sqlite`.

### 13.12 M1 findings (2026-11-29)

`anki-auto corpus inspect/build` and the SQLite store are implemented.

- Corpus: `{private_home}/corpus/corpus.sqlite`, ~1,100 MiB, 210,651 entries
  (CET 18,850 + Collins 34,414 + Longman 157,387); `PRAGMA integrity_check` is
  `ok`. Longman reports 4,265 duplicate normalized headwords; lookup keeps the
  last entry per dictionary and only exposes bilingual examples.
- Schema: multi-dictionary `dictionaries` / `entries` / `meta`; source hashes,
  parser versions, priorities, `entry_hash`; no null hashes.
- Duplicate `word_norm` is kept and counted: CET 0, Collins 2 (`a`/`A`,
  `Pole`/`pole`). M2 lookup will use the last entry by default.
- Acceptance: `parsed_v6` 98.6%, `parsed_v5` 95.7%, 2026-11-28 candidate
  coverage 94/97 (96.9%).
- Build writes `inspect_report.json` and `build_report.json`; M1 always does a
  full rebuild (per-dictionary incremental build is deferred), and the primary
  replacement path is atomic. On Windows, a direct replace can be blocked by a
  file handle, so the store falls back to moving the old corpus aside, moving
  the new one in, and deleting the backup. A complete temporary database is
  kept if both attempts fail.
- Collins uses the independent MDX 2.x reader (`anki-auto-mdx-v2`); no
  `mdict-utils` import or runtime dependency remains.
- M2 is next: read-only lookup, conservative form fallback, and the CLI.

### 13.13 M2 findings (2026-11-29)

The lookup data layer and single-word CLI are implemented:

- `corpus/lookup.py` queries enabled dictionaries by `word_norm`, parses CET
  `media_title`/`line`/`exp` examples into existing `Example` objects, and
  parses Collins HTML into `Sense` objects.
- Conservative fallback handles irregular plurals and simple suffixes; derived
  nouns that are not headwords are reported as missing.
- `anki-auto lookup WORD [--json]` displays CET examples, Collins senses, and
  existing master records.
- `planner.build_candidates` accepts `limit=None`; lookup will use it to send
  all deduplicated examples instead of the weekly five-item cap.
- Real `implicit` lookup: 8 CET examples + 3 Collins senses, plus the existing
  master record note.
- The lookup path still ends at parsed records; M3 wires it into the existing
  plan → draft → review → build/verify pipeline before export.

### 13.14 M3a findings (2026-11-29)

The notebook management layer is implemented:

- `notebook.py` stores `{private_home}/notebook/notebook.json` with entries
  `word`, `added_at`, `status`, `batch`, `note`, `updated_at`.
- Statuses: `pending`, `review_pending`, `processed`, `skipped`, `deferred`,
  `failed`.
- `notebook add` is case-insensitive for duplicates and keeps the user's
  original spelling; `lookup` never adds words automatically.
- `notebook list` / `notebook stats` provide the read-only query and count
  entry; `--json` is available for both.
- `notebook remove` removes entries case-insensitively.
- `notebook process` runs the existing per-word LLM pipeline over pending
  entries. Each word gets its own LLM call; no multi-word prompt or shared
  decision array is used.
- `--retry-failed` reprocesses only entries marked `failed` (for example after
  network timeouts), without touching pending or provisional entries.
- Weekly CSV processing remains unchanged and separate from the notebook.

### 13.15 M3b findings (2026-11-29)

`notebook process` is implemented:

- Reads `pending` notebook entries; each word is looked up, deduplicated, and
  placed in a generated lookup batch.
- Builds `words.json`, `plan.json`, and `candidates.json` under
  `runs/{batch}/`, using `build_candidates(limit=None)` so every passable CET
  example and all Collins senses are sent.
- Calls the existing `run_draft` per word; no multi-word LLM request is used.
  `--concurrency 1..20` (default 10) runs the per-word calls concurrently while
  preserving deterministic draft/failure order.
- The review gate is on by default; a pending queue exits 3. The command prints
  the `review` and `--resume` commands.
- `notebook process --resume --batch NAME` runs build/verify after review and
  updates notebook statuses.
- Old words are skipped unless `--force`; forced words are removed from the
  master front-owner set for this batch.
- `--retry-failed` reprocesses only failed entries.
- Output is the existing Anki txt; `notebook process` does not merge the master.
  The explicit follow-up is `anki-auto merge --batch NAME` after import.
- Notebook statuses are updated to `processed`, `review_pending`, `skipped`,
  `deferred`, or `failed` as appropriate.

### 13.16 M4 findings (2026-11-29)

Export and merge management is implemented:

- `anki-auto exports` lists accepted batches as `merged`, `exported`, `empty`,
  or `no_output` (`notebook exports` is an alias).
- `anki-auto merge --batch NAME` runs after the Anki txt is imported. It backs
  up the master, merges the batch idempotently, and writes
  `runs/{batch}/export_manifest.json` with accepted/txt hashes, card counts,
  verification status, merge time, backup path, and master before/after counts.
- `--dry-run` shows the projected master counts without modifying it; rerunning
  a merged batch projects no net change because the batch rows are replaced.
- 0-card batches are marked `empty` and cannot be merged.
- Unmerged accepted batches participate in plan/candidate deduplication and
  cross-batch front verification, so later batches cannot silently reuse their
  sentences.
- Processing still never merges the master automatically; merge is an explicit
  post-import action. `weekly`/`auto` also default to no merge; `--merge` is an
  opt-in automation escape hatch.

### 13.17 Pure-word CSV and review UI (2026-12-05)

- `anki-auto words --csv PATH --batch NAME` accepts a UTF-8 word-list CSV. The
  word column is located by header (`单词`/`word`/`生词`); a single column may
  omit the header. The file is snapshotted under `data/raw/{batch}/input/`.
- Words are added to the notebook and processed through the corpus-backed
  one-word-per-request pipeline; no CET/Collins CSV is required. Old words are
  skipped unless `--force`.
- `--concurrency N` defaults to 10 (max 20) and preserves deterministic output
  order.
- `review --gui` opens a local tkinter review window. It is presentation-only;
  decisions still go through `review.apply_decision`, with the same
  review/accepted/deferred files as the terminal UI.
- The 2026-12-05 batch was 45 words (43 new; `commit` and `trigger` already in
  the master) and is the first production run of this entry.

### 13.18 Longman fallback integration (2026-12-05)

- The third dictionary is `longman` (Longman 6th MDX): 157,387 entries, MDX 2.0,
  UTF-8, unencrypted. The corpus is rebuilt with CET + Collins + Longman:
  210,651 entries, ~1,100 MiB.
- Dictionary roles are explicit: `cet` (primary examples), `collins` (senses),
  `longman` (fallback). `lookup_word` no longer infers a role from the file
  format, so any MDX dictionary cannot silently become a Collins source.
- Longman parsing only keeps adjacent `<expen>/<expcn>` bilingual examples.
  English-only corpus examples in `<ul class="exas">` are ignored.
- `WordRecord` carries `fallback_examples`; `LookupResult` exposes them
  separately. `build_candidates` uses fallback examples only when the primary
  CET pool has no selected candidate after deduplication and quality filtering.
  Longman never overrides CET/Collins.
- Fallback candidates carry the Longman source (namespace `longman:ex_*`), set
  `WordCandidates.fallback_used/fallback_source`, and force the review reason
  `fallback_example`; fallback cards are never silently auto-accepted.
- Verification: `lookup renege` returns the Longman bilingual example; an
  in-memory rebuild of the 1205 candidate pool shows `renege` using
  `longman:ex_0001` when its CET example is already owned by another word.

## 14. Conclusion

Parsing Eudic-compatible local dictionaries into a private corpus is a viable
path: both the Collins MDX and the CET `.eudic` files are readable, the material
is same-source, and the parser can be reused. The implementation adds only
source adapters, corpus build/lookup, and a lookup entry; it does not change the
card pipeline. The dictionary files are in the private home, and the storage
decision is SQLite (Option A). M0a, M0b, and M1 are complete: the multi-dictionary
corpus is built and passes the sense/example acceptance checks. M2 lookup, M3a
notebook management, M3b `notebook process`, and M4 export/merge management are
complete. The MDX reader is an independent MIT implementation with no GPL
dependency; the reverse-engineered `.eudic` parser remains tied to its fixed
dictionary version and should be
reviewed/re-inspected when that dictionary updates.
