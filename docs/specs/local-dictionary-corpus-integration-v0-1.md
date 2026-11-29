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
| CET / real-exam dictionary | Eudic official `.eudic` file | Primary exam examples and exam context | Must inspect; the format is proprietary/undocumented |
| Collins dictionary | `.mdx` + `.mdd` pair | Senses and supplement material | Parse the MDX; ignore the MDD audio/image bundle for now |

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
          → review → build → verify → master merge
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
anki-auto lookup --word WORD
anki-auto lookup --words-file WORDS.txt
anki-auto weekly --cet ... --collins ...   # retained CSV entry
```

- The lookup entry runs `lookup → parse → plan → candidates → draft → review →
  build → verify` and uses the same batch/home/artifact conventions.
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

- 10 unprocessed words: lookup → select → card → all hard validations pass.
- 5 processed words: correctly skipped and reported.
- 3 words absent from the corpus: explicit missing report, no fabrication.
- Repeated runs of the same word produce the same result (cache works).
- CSV regression: run the 2026-11-21 CSV through the new pipeline and confirm the
  card structure follows the existing rules.

## 10. Milestones

| Phase | Content | Dependency |
|---|---|---|
| M0 | Inspect the provided Collins `.mdx` + `.mdd` and CET `.eudic` files; confirm format support | Files provided; storage selected (SQLite); `.eudic` format inspection pending |
| M1 | Corpus build + index + build report; §9.1 acceptance | M0 |
| M2 | Lookup + parser reuse; word/words-file CLI | M1 |
| M3 | Integrate with plan → draft → review → build pipeline | M2 |
| M4 | CSV dual entry + full regression + documentation update | M3 |

## 11. Open items

1. Inspect whether the `.eudic` format can be parsed safely; if not, keep CET on
   CSV until a safe reader exists.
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

## 13. Conclusion

Parsing Eudic-compatible local dictionaries into a private corpus is a viable
path: the material is same-source, the parser can be reused, and the example pool
expands. The implementation adds only source adapters, corpus build/lookup, and a
lookup entry; it does not change the card pipeline. The dictionary files are now
in the private home, and the storage decision is SQLite (Option A). The remaining
M0 blocker is inspecting the proprietary `.eudic` format; if it cannot be parsed
safely, CET stays on CSV while the Collins MDX path proceeds.
