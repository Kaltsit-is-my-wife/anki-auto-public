# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
semantic versioning.

## [Unreleased]

### Added

- P1c-1: per-candidate clarity assessment, decoupled fallback cards, and
  clarity/decoupling report metrics.
- Review queue and CLI display example quality, assessment issues, and
  decoupling information.
- M1 local dictionary corpus: `anki-auto corpus inspect/build`, a
  multi-dictionary SQLite store, and Eudic `.eudic` / Collins MDX adapters.
  Collins uses an independent MDX 2.x reader.
- M2 lookup data layer and `anki-auto lookup WORD [--json]`; the lookup
  pipeline/export remains M3.
- M3a private word notebook with `add`, `list`, `stats`, and `remove`;
  `lookup` does not auto-add words.
- M3b `notebook process`: pending words go through the existing per-word
  LLM/review/build/verify pipeline; `--force`, `--no-review`, `--retry-failed`,
  and `--resume` are supported.
- M4 export/merge management: `exports`, `merge --dry-run`, `merge`, export
  manifests, and deduplication against unmerged accepted batches.
- Unified post-import merge: `weekly`/`auto` no longer merge by default;
  `--merge` is an explicit opt-in. `notebook merge`/`notebook exports` remain
  aliases of the general commands.
- Optional LLM concurrency: `--concurrency N` (`1..20`, default `10`) for
  `notebook process`, `draft`, and `weekly`; output order stays deterministic.
- `words --csv`: corpus-backed pure-word weekly entry; no CET/Collins CSV
  required.
- `review --gui`: local tkinter review window, presentation-only over the
  existing review service.
- Longman 6th fallback dictionary: explicit `fallback` role, bilingual
  example-only extraction, fallback candidates only when CET has no selected
  candidate, and forced review reason `fallback_example`.
- Prompt v3 common-polysemy splitting: `supplement.trigger=common_polysemy`
  permits two common, high-frequency, semantically distant senses to become
  primary + supplement; reverse supplements remain rejected by default.
- Review UI includes per-reason explanations and a built-in review handbook.
- Anki txt non-fallback English examples now end with the batch generation date
  `[YYYY-MM-DD]`; dedup/master keep the undated canonical sentence.
- Supplement Repair Pass: when a supplement lacks an example, a focused second
  call uses Longman bilingual evidence; primary remains unchanged and repair
  supplements still require review.

### Changed

- Replaced the optional GPL-licensed `mdict-utils` reader with an independent
  MIT MDX 2.x reader; the RIPEMD-128 helper is attributed in
  `THIRD_PARTY_NOTICES.md`.
- `accepted.json` and `review.json` use `schema_version = 2`; the new fields
  are optional, so older files remain readable.
- The LLM prompt is now `card_decision_v2`.

## [0.1.0] - 2026-11-29

### Added

- Deterministic Eudic CSV parsing, candidate generation, coverage-aware
  allocation, deduplication, card building, validation, and master updates.
- LLM drafting with DeepSeek Flash and an OpenAI-compatible client; candidates
  and example IDs are validated before use.
- P1b interactive review gate: approve/change/fallback/defer/skip, review
  provenance, `review.json`, and `auto --resume`.
- Project CLI with `init`, `doctor`, `config`, `weekly`/`auto`, `review`, and
  individual pipeline stages.
- `--home` / `ANKI_AUTO_HOME` data-home support and packaged prompt resources.
- Versioned `accepted.json` and `review.json` machine contracts
  (`schema_version = 1`).
- Packaged public quality rules so installed builds keep the skip rules; a
  data-home copy under `data/quality/` overrides the packaged file.
- Package entry points for `anki-auto` and `anki-auto-gui`.
- CI and GitHub Release workflows for wheels, sdists, and installation smoke
  tests.

### Notes

- This is a pre-release. The Anki import remains manual.
- Personal learning data and historical migration assets are not included in
  the installable package.
