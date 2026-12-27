# 001 · Issues and Resolutions Log

> Document ID: 001  
> Document type: Key document (numbered document)  
> Started: 2026-11-28  
> Status: Living document  
> Scope: The entire Eudic vocabulary book → Anki real-exam flashcard pipeline (historical batches + P0 prototype)  
> Reading note: **Read this before any card-production task**, then read `docs/specs/workflow-llm-handbook-v0-1.md`. This document records the pitfalls and the defenses built for them. Business rules are defined by the rule handbook.

## 0. Numbered-document convention

1. Documents whose names start with a three-digit number, in the form `NNN-title.md`, are **key documents**. They live under `docs/key/` and are never mixed with ordinary documents.
2. Key documents must be read first and referenced first. New key documents are numbered sequentially (001, 002, ...); numbers are never reused or skipped.
3. If a numbered document conflicts with the rule handbook, **the rule handbook wins for business rules**. This document records only problem facts, fixes, and evidence.
4. Every fix must land in at least one of: a code rule, a test case, a data validation, a human checklist, or an explicit record. "Just be careful" is not a fix.

## 1. Overview

| Group | Content | Count |
|---|---|---:|
| H | Historical card-production defects (before this repository) | 20 |
| P | Problems found during P0/P1 development | 37 |
| E | Engineering environment and tooling problems | 6 |
| D | Open decisions | 10 |

Status values: **Fixed** = code/test defense exists; **Mitigated** = avoided through process or validation; **Open** = needs a user decision or a later milestone.

---

# 2. Historical card-production defects (before this repository)

These come from specs v1.0–v1.4, six historical batches, and the asset inventory. All have been converted into code rules or tests in the new prototype.

## H01 · ASCII double quotes caused Anki to swallow cards
- **Symptom**: The 2026-10-24 card file contained 27 ASCII double quotes. Cards for claim, entity, ignite, and indicate began with `"`, so Anki treated the quote as a field wrapper and merged following cards across lines.
- **Root cause**: ASCII `"` was not escaped before output; the Anki text importer interpreted a leading quote as CSV quoting.
- **Fix**: `card_builder.fix_quotes()` alternates opening/closing Chinese quotes (`“ ”`); the validator checks that the whole file contains zero ASCII double quotes.
- **Evidence**: `tests/test_card_builder.py::test_fix_quotes_alternates`, `test_ascii_quotes_removed_from_card`; `tests/test_validators.py::test_ascii_double_quote_fails`.
- **Status**: Fixed.

## H02 · Missing tab between front and back blanked an entire batch
- **Symptom**: The 2026-11-09 batch once lacked the tab between fields; every back side imported empty, and the batch had to be regenerated.
- **Root cause**: Card lines were concatenated without enforcing `front + "\t" + back`.
- **Fix**: `render_cards_text()` always emits the tab; the validator requires exactly one tab per data line and non-empty fields.
- **Evidence**: `tests/test_validators.py::test_extra_tab_fails`, `tests/test_pipeline.py::test_end_to_end_build_and_validate`.
- **Status**: Fixed.

## H03 · CSV column index drift
- **Symptom**: The first batch had 6 columns (definition at index 4); later batches had 4 or 5 columns (definition at index 2 or 3); the 2026-11-28 batch has 3 columns.
- **Root cause**: Historical scripts hard-coded `r[2]` or other positions, so any export-format change shifted the wrong column into use.
- **Fix**: `eudic_parser.inspect_file()` reads the header and locates “word” and “definition” by name. If the header is unrecognized, it falls back to historical indices for the known column count and records a warning. Inconsistent column counts set `ok=False` and stop the formal conversion.
- **Evidence**: `tests/test_inspect.py` covers 3/4/5/6 columns, unknown-header fallback, and inconsistent row lengths.
- **Status**: Fixed.

## H04 · Number split into the English front ("17世纪")
- **Symptom**: The English side ended with `...in the 17` while the Chinese side began with `世纪的中国...`; the number stayed on the wrong side.
- **Root cause**: Splitting at the first Chinese character leaves a number that belongs to the Chinese side on the English side.
- **Fix**: `examples.split_content()` moves a trailing number from English to Chinese when the Chinese side starts with `世纪/年代/年/月/日/岁/%/倍` (century/decade/year/month/day/age/percent/times).
- **Evidence**: `tests/test_examples.py::test_number_migration_to_chinese`.
- **Status**: Fixed.

## H05 · Chinese book-title marks left on the English side (fascination / 《开放思想》)
- **Symptom**: `author of "The Open Mind". 《` + `开放思想》一书的作者…`; the Chinese title mark stayed at the end of the front English.
- **Root cause**: Before v1.4, the split character class contained only Chinese characters, not CJK punctuation.
- **Fix**: The split class was extended to `[一-鿿　-〿＀-￯]` (Chinese characters + CJK punctuation + full-width characters), with punctuation migration as a fallback.
- **Evidence**: `tests/test_examples.py::test_book_title_punctuation_migration`.
- **Status**: Fixed.

## H06 · Opening Chinese quotes left on the English side
- **Symptom**: When the translation began with `“`, the curly quote was not in the split class and remained at the end of the English sentence.
- **Root cause**: `“”` share code points with English curly quotes; adding them to the first split class could wrongly split English.
- **Fix**: After splitting, trailing Chinese punctuation (`《》“”‘’（）【】`, etc.) is moved to the start of the Chinese translation. These characters are not added to the first split class.
- **Evidence**: `tests/test_examples.py::test_book_title_punctuation_migration`.
- **Status**: Fixed.

## H07 · Highlighting before truncation cut `<span>` tags
- **Symptom**: Early cards had HTML tags sliced in half at the 240-character boundary, producing broken imports.
- **Root cause**: Wrong processing order.
- **Fix**: Enforce **truncate first, then highlight**. If the target word disappears after truncation, the example is unusable and `build_card()` returns `None`. The validator checks tag pairing and that the highlighted text matches the word.
- **Evidence**: `tests/test_card_builder.py::test_truncate_happens_before_highlight`, `test_highlight_applied_after_truncation`; `tests/test_validators.py::test_cut_span_fails`.
- **Status**: Fixed.

## H08 · Missed inflected forms
- **Symptom**: Historical cases such as `commit → committed` (consonant doubling), `curriculum → curricula`, `bear → borne/born`, `overtake → overtaken`, and `layman → laymen` failed to match, so the target word was not highlighted.
- **Root cause**: Incomplete form generation and no standalone irregular table.
- **Fix**: `wordforms.make_forms()` covers +s/es/ed/d/ing, e-drop, y→ies/ied, and consonant doubling; irregular verbs and plurals are maintained in `IRREGULAR_FORMS` and `IRREGULAR_PLURALS`. Matching sorts by descending length and then alphabetically, guaranteeing determinism.
- **Evidence**: All parameterized cases in `tests/test_wordforms.py`.
- **Status**: Fixed.

## H09 · Proper-noun sentences used as ordinary-sense material (e.g. heritage)
- **Symptom**: Institution names, work titles, and personal names were selected as fronts, so the context tested the proper noun rather than the common sense.
- **Root cause**: The script took the first example by priority and could not detect proper nouns.
- **Fix**: Code only adds a `possible_proper_noun` flag; it never deletes semantically. Example selection belongs to the LLM plus human review (manual `accepted.json` in P0).
- **Evidence**: `examples.quality_flags()`; `metric` and `robust` in the 2026-11-28 batch entered the review list.
- **Status**: Mitigated (human review).

## H10 · Option fragments and subject-less fragments
- **Symptom**: Fragments such as `A) They feel hostile...`, `Question 13`, and bare noun phrases were selected as fronts.
- **Root cause**: Historical scripts had no quality flags.
- **Fix**: Strip trailing `A)–E)` markers during parsing; emit `possible_option_fragment`, `possible_fragment`, and `possible_context_dependency` flags. Candidates stay in the pool but are not treated as high-priority quality cards.
- **Evidence**: `tests/test_examples.py::test_option_tail_markers_removed`; `examples.quality_flags()`.
- **Status**: Mitigated (flags + human review).

## H11 · Multiple words in one batch sharing the same front
- **Symptom**: conceal / lip shared `Nature gave us lips to conceal our teeth...`; consensus / legislation and gesture / holistic / utterance also produced duplicate fronts.
- **Root cause**: Each word was processed independently, with no batch-wide front set.
- **Fix**: Flag `shared_example` during candidate generation; detect duplicate fronts within the batch during build/verify and fail validation unless explicitly exempted.
- **Evidence**: `planner.build_candidates()`; duplicate-front detection in `validators`; `tests/test_validators.py::test_duplicate_front_fails`.
- **Status**: Fixed.

## H12 · Cross-batch duplicate fronts
- **Symptom**: Sentences for drift / Southern California, explicit, minor, obsess, sovereign, lucrative, excavation, constituent, and others had already been used by other words; v6 registered them manually in `SKIP_EX`.
- **Root cause**: No cross-batch front check; reliance on human memory.
- **Fix**: Hard-filter candidates against the master front set; check again during build/verify. Historical `SKIP_EX` was moved to `data/quality/skip_examples.json`.
- **Evidence**: `dedup.find_cross_batch_duplicates()`; `tests/test_dedup.py`; the 2026-11-28 build caught two (P02); after the quote-normalization fix the count is zero.
- **Status**: Fixed.

## H13 · Sense–example mismatch (stall, marshal)
- **Symptom**: stall once used the wrong sense and later needed a dedicated “stagnation” card; marshal's main card tested “fire chief / police chief” but the back gave “field marshal”, and no suitable supplement example existed.
- **Root cause**: The script mechanically took the first dictionary sense and did not understand context.
- **Fix**: `meaning` in `accepted.json` must be determined by the selected example's context; `uncommon_sense` is tracked separately; supplements must use a different example; when no material exists, output `no_suitable_example`; `needs_review` goes into the human queue.
- **Evidence**: Rule handbook §10 data contract; in the 2026-11-28 manual accepted file, herd / spell / nasty / diffuse have separate uncommon and common-meaning cards.
- **Status**: Mitigated (human review + future LLM).

## H14 · Examples with empty translations were wrongly excluded (deform)
- **Symptom**: Examples with `zh=""` were historically discarded, although some still had learning value.
- **Root cause**: Treating “no translation” as “unusable”.
- **Fix**: Allow empty `zh`; do not drop a candidate for an empty translation; omit `<br>` on the back; validation rejects a `<br>` with an empty translation.
- **Evidence**: `tests/test_examples.py::test_empty_translation_is_kept`; `tests/test_card_builder.py::test_empty_translation_has_no_br`.
- **Status**: Fixed.

## H15 · Reprocessing already-handled words
- **Symptom**: envisage, implement, expectancy, explicit, minor, manipulate, obsess, stall, and others appeared in multiple batches in the master table.
- **Root cause**: New batches were not compared with the master table first.
- **Fix**: `planner.build_plan()` skips old words by default and lists them; old-word/new-context cases only produce a reminder, never an automatic card.
- **Evidence**: `attribute` was correctly skipped in the 2026-11-28 batch.
- **Status**: Mitigated.

## H16 · Supplement cards forced or reusing the main example
- **Symptom**: To hit a supplement quota, some supplements reused the main card's sentence or used a sentence that did not match the intended sense.
- **Root cause**: v1.3 generated supplements mechanically from the second example by priority.
- **Fix**: A supplement must use a different `example_id`; when no suitable material exists, emit `no_suitable_example` and list it under “missing supplement”; the builder rejects same-word/same-sentence combinations.
- **Evidence**: `cli._build_cards()`; `tests/test_pipeline.py::test_supplement_cannot_reuse_primary_example`.
- **Status**: Fixed.

## H17 · Master table reverse-engineered from card txt; inconsistent field names
- **Symptom**: `rebuild_master.py` inferred types and fields from txt; in five parsed JSON files, `parsed.json` uses `collins` while the others use `senses`.
- **Root cause**: No structured source of truth; parser fields evolved over time.
- **Fix**: `accepted.json` is the source of truth; both the Anki txt and the master delta are derived from it. Historical JSON is preserved unchanged; a compatibility adapter can be added later (D07).
- **Evidence**: `master.build_delta()`; `data/accepted/2026-11-28/accepted.json`.
- **Status**: Fixed for the P0 path; historical JSON adapter still pending.

## H18 · One script per batch with hard-coded paths and semantic config
- **Symptom**: convert_v2–v6 each hard-coded batch paths, `BACK`, `SENSE_EXTRA`, `EXTRA`, and `SKIP_EX`.
- **Root cause**: Scripts were copied and evolved per batch; there was no unified CLI or data layer.
- **Fix**: A single `anki-auto` CLI plus `Settings` path conventions; batch data lives under `data/`; skip rules are externalized to JSON; old scripts are reference only, and no v7/v8 will be stacked on them.
- **Evidence**: `src/anki_auto/cli.py`, `config.py`.
- **Status**: Fixed.

## H19 · Missing card text for the first 349-word batch
- **Symptom**: The 2026-10-18 cards were generated only on a Windows desktop and are missing on both the cloud computer and this machine; the master records came from the original CSV.
- **Root cause**: The file was never included in the asset package backup.
- **Fix**: Keep the 349 master word records; this does not block the prototype. Backing up the original file is tracked as D04.
- **Evidence**: Asset inventory §2.3.
- **Status**: Open (user needs to back up the file).

## H20 · Early card snapshots cannot serve as golden output
- **Symptom**: The 2026-10-24 file has 27 ASCII quotes, four cards starting with a quote, and duplicate fronts; the 2026-10-31 file has conceal/lip sharing one sentence.
- **Root cause**: Snapshots preserve historical anomalies.
- **Fix**: Historical cards are debug samples and regression corpora only; standard output uses small, human-confirmed fixtures.
- **Evidence**: Fixtures under `tests/` and rule handbook §17.
- **Status**: Mitigated.

---

# 3. P0 migration and development issues

## P01 · The last example swallowed the entire Collins dictionary text
- **Symptom**: In the first candidate digest, the last candidate for intangible, controversy, sacrifice, spell, and others had the whole Collins entry (`★☆☆☆☆ 1 [ADJ...]`) inside `zh`.
- **Root cause**: The CET and Collins raw definitions were concatenated before searching for `media_title`. The final chunk then extended to the end of the combined string and absorbed the second dictionary entry.
- **Fix**: `parse_examples(*raw_definitions)` scans each source separately, then merges, deduplicates, sorts, and numbers.
- **Evidence**: `tests/test_examples.py::test_multiple_raw_definitions_do_not_leak_dictionary_text`; zero leaks after regenerating candidates.
- **Status**: Fixed.

## P02 · Cross-batch duplicate missed because of quote style
- **Symptom**: On the first 2026-11-28 build, `constitutional` collided with the 2026-10-24 `discrimination` card, and `spell` collided with the 2026-11-21 `prominence` card; candidate generation had not blocked either.
- **Root cause**: Historical master fronts use Chinese quotes `“ ”`, while candidate source text uses ASCII `"`. The dedupe key only collapsed whitespace, so the keys differed.
- **Fix**: `normalize_front()` normalizes whitespace, quote variants, dashes, and ellipses. Both `constitutional` and `spell` were switched to different examples.
- **Evidence**: `tests/test_examples.py::test_front_key_normalizes_quote_variants`; `tests/test_dedup.py::test_cross_batch_duplicate_ignores_quote_style`; zero cross-batch duplicates after the fix.
- **Status**: Fixed.

## P03 · Collins `See also` sense discarded entirely
- **Symptom**: `sacrifice` sense 1 started with `See also:self-sacrifice; 牺牲;舍弃;献出` and was skipped, leaving only the “offer as a sacrifice” sense.
- **Root cause**: The old logic `if zh.startswith("See also"): continue` dropped the pointer together with the real meaning.
- **Fix**: Strip only the `See also:xxx;` pointer, then take the sense up to `；`.
- **Evidence**: `tests/test_inspect.py::test_parse_collins_see_also_keeps_real_meaning`.
- **Status**: Fixed.

## P04 · Supplement/main same-sentence check depended on accepted order
- **Symptom**: If a supplement appeared before its main card in `accepted.json`, the main example had not been recorded yet, so the same-sentence check was skipped.
- **Root cause**: The main example map was built while iterating and validating in one pass.
- **Fix**: Pre-scan accepted cards and build a `word → primary example_id` map before the build loop.
- **Evidence**: `src/anki_auto/cli.py::_build_cards()`; `tests/test_pipeline.py::test_supplement_cannot_reuse_primary_example`.
- **Status**: Fixed.

## P05 · Non-deterministic wordform matching for equal-length forms
- **Symptom**: `make_forms` returns a set; sorting only by descending length left equal-length forms in arbitrary order, so the same sentence could highlight different forms across runs.
- **Root cause**: Unordered set plus an incomplete sort key.
- **Fix**: Sort by `(-length, form)`, guaranteeing identical behavior across runs and machines.
- **Evidence**: `tests/test_wordforms.py::test_make_forms_is_lowercase_and_deterministic`; two builds produce the same sha256.
- **Status**: Fixed.

## P06 · Verify statistics disagreed with accepted cards
- **Symptom**: The first verify implementation passed an empty card list and only overrode the total, leaving per-type counts and the fallback list empty.
- **Root cause**: Report statistics depended on `cards`, but verify only read the txt file.
- **Fix**: Verify re-runs `_build_cards()` and uses real card objects for statistics; build errors are merged into validation errors.
- **Evidence**: `src/anki_auto/cli.py::cmd_verify()`.
- **Status**: Fixed.

## P07 · Three-column batches are easy to misread with historical indices
- **Symptom**: The 2026-11-28 batch is `#,单词,释义` (3 columns), while historical batches are usually 4/5/6 columns; reusing an old index would shift the fields.
- **Root cause**: The new batch format differs from historical batches.
- **Fix**: Header-driven location (word column 1, definition column 2), verified in practice; the 3-column case is covered by the inspect regression test.
- **Evidence**: The 3-column case in `tests/test_inspect.py`; `runs/2026-11-28/inspection_report.json`.
- **Status**: Mitigated.

## P08 · Restated English/translation in accepted disagreed with the candidate
- **Symptom**: A hand-written accepted card could contain duplicate text that did not match the candidate referenced by `example_id`.
- **Root cause**: The source of truth stored both restated text and a reference ID, creating drift risk.
- **Fix**: The builder always fetches English and translation from the candidate by `example_id`; if the accepted text disagrees, it warns and uses the candidate.
- **Evidence**: The `front_en_plain` / `translation` consistency warnings in `cli._build_cards()`.
- **Status**: Fixed.

## P09 · `needs_review` cards were not blocked
- **Symptom**: `metric` and `robust` were flagged `needs_review=true` but still produced cards.
- **Root cause**: P0 has no separate review-blocking stage; accepted itself is treated as human confirmation.
- **Fix**: Emit a build warning and list the cards under “low confidence / needs review”; the user decides whether to keep them.
- **Evidence**: `runs/2026-11-28/report.md`, item 4.
- **Status**: Open (user must confirm these two cards).

## P10 · Multiple words competing for the same example
- **Symptom**: Both `whereby` and `diffuse` matched the “diffuse halo effect” sentence.
- **Root cause**: One real-exam sentence contained multiple target words.
- **Fix**: Initially flagged with `shared_example` for manual allocation. P23 replaces the flag with automatic coverage-aware allocation; in the final 2026-11-28 accepted file both words used other examples, and the shared sentence was also blocked by `deed`'s cross-batch record.
- **Evidence**: `planner.build_candidates()`; `tests/test_coverage_allocation.py`.
- **Status**: Fixed (P23).

## P11 · Malformed source metadata
- **Symptom**: One candidate for `entail` had the source `2007 Text 1（英语一）足球运动员的出生月考研英语一、阅读`, mixing body text into the source field.
- **Root cause**: The `media_title` in the original Eudic corpus is malformed.
- **Fix**: The source is used only for priority and year; it never enters the card. Prefer candidates with clean sources (this batch chose 2007 考研英语一、阅读).
- **Evidence**: `entail` accepted uses `ex_0004`.
- **Status**: Mitigated.

## P12 · English personal/proper names not cleaned
- **Symptom**: The `robust` example contains `Justice Antonin Scalia,who` (missing space after the comma); `metric` contains an institution name.
- **Root cause**: The source text is like that, and rules forbid rewriting candidate English.
- **Fix**: Do not rewrite English; flag proper-noun sentences with `possible_proper_noun`; switch examples or set `needs_review` when necessary. `robust` entered review because it had only one candidate.
- **Evidence**: Flags in `candidates.json`; `needs_review` in `accepted.json`.
- **Status**: Open (`robust` needs human confirmation).

## P13 · Trailing spaces and ellipsis after truncation
- **Symptom**: Word-boundary truncation could leave a trailing space, producing `" …"` after appending the ellipsis.
- **Root cause**: Trailing whitespace was not cleaned after cutting.
- **Fix**: `truncate_en()` calls `rstrip()` before appending `…`.
- **Evidence**: `tests/test_examples.py::test_truncate_prefers_word_boundary`.
- **Status**: Fixed.

## P14 · Both `metric` candidates appear inside an institution name
- **Symptom**: `Institute for Health Metrics and Evaluation` — the form `metrics` is part of the institution name, not an ordinary use of “metric”.
- **Root cause**: The corpus lacks an ordinary-context example.
- **Fix**: Choose `ex_0004`, meaning “n. a metric, a measure”, with `confidence=medium` and `needs_review=true`; the user decides whether to swap the word or keep it.
- **Evidence**: `data/accepted/2026-11-28/accepted.json`; `data/deferred/deferred.json`.
- **Status**: Mitigated (deferred in both the manual baseline and the LLM run).

## P15 · `robust` has only one candidate, and it contains proper nouns
- **Symptom**: The only candidate is `Justice Antonin Scalia...robust defense...`.
- **Root cause**: The batch has little material for this word.
- **Fix**: Use that sentence with meaning “adj. strong, firm”, and set `needs_review=true`.
- **Evidence**: Same as above.
- **Status**: Mitigated (deferred in both runs; waiting for a clean example).

## P16 · Fallback and empty-translation formatting
- **Symptom**: With no example, the front is only the word; with an empty translation, the back could gain an extra `<br>`.
- **Root cause**: Historical scripts handled the branches incompletely.
- **Fix**: `build_fallback()` emits a fixed format; the validator rejects `<br>` on fallback cards and requires non-empty text after `<br>`.
- **Evidence**: `tests/test_pipeline.py::test_fallback_card`; `tests/test_validators.py::test_br_without_translation_fails`.
- **Status**: Fixed.

## P17 · Duplicate fronts within a batch
- **Symptom**: Different cards in one batch used the same front, including a main card and its supplement.
- **Root cause**: No batch-wide front-set validation.
- **Fix**: `validators.validate_text()` detects duplicate fronts and fails.
- **Evidence**: `tests/test_validators.py::test_duplicate_front_fails`.
- **Status**: Fixed.

## P18 · Missing single source only warns, does not block
- **Symptom**: A word missing Collins senses or a CET definition used to either break the flow or be skipped silently.
- **Root cause**: No unified missing-data policy.
- **Fix**: `eudic_parser.build_records()` records warnings and continues with the other source; words with no example become fallback cards and enter the checklist.
- **Evidence**: warnings in `runs/2026-11-28/inspection_report.json`.
- **Status**: Mitigated.

## P19 · Old-word new context only produces a reminder
- **Symptom**: An old word may have a worthwhile new sense, but automatic supplementation conflicts with Anki's “do not overwrite duplicate notes” setting and historical data.
- **Root cause**: Semantic judgment is high risk.
- **Fix**: `plan.json` only reminds (“N new-context candidates”); old words are skipped by default and supplemented only on explicit human request.
- **Evidence**: `planner.build_plan()`; `attribute` in the 2026-11-28 batch.
- **Status**: Mitigated (revisit in P3).

## P20 · Historical parsed-JSON compatibility layer not implemented
- **Symptom**: The five historical parsed JSON files use inconsistent fields (`collins` vs `senses`); P0 does not use them.
- **Root cause**: P0 parses raw CSV directly; historical JSON is only offline experiment material.
- **Fix**: Keep the original JSON unchanged; add a read-only adapter later for offline LLM experiments.
- **Evidence**: Asset inventory §4.
- **Status**: Open (D07).

## P21 · Excluded examples were silently dropped
- **Symptom**: `candidates.json` showed only the selected examples. The three good `metric` sentences and the best `robust` sentence disappeared with no record; only by running an ad-hoc script did we learn they were owned by merit, ambiguity, retention, and thrive.
- **Root cause**: The selection function filtered internally and returned only the selected list.
- **Fix**: `examples.collect_candidates()` returns `(selected, excluded)`. Every dropped example records a reason (`empty_english`, `skip_rule`, `not_usable_after_truncation`, `cross_batch_duplicate`, `over_limit`), and cross-batch duplicates record the owner word/batch/type. The batch report summarizes exclusions by reason and by word.
- **Evidence**: `tests/test_candidates_exclusions.py`; the `excluded` array in `runs/{batch}/candidates.json`; the “候选排除” section in `report.md`.
- **Status**: Fixed.

## P22 · No path back for words whose good examples were consumed
- **Symptom**: Once a word was removed because its clean examples were owned by earlier cards, there was no durable record and no retry in later batches.
- **Root cause**: No deferred-word queue; the decision existed only in conversation.
- **Fix**: Added `data/deferred/deferred.json` (tracked). `plan` marks deferred words that reappear as `deferred_revisits`; `build` resolves the entry when a primary/supplement card is accepted and appends deferred-origin cards after the current batch's normal cards; the report has a dedicated deferred section.
- **Evidence**: `tests/test_deferred.py`, `tests/test_build_deferred.py`; `metric` and `robust` seeded as open entries.
- **Status**: Fixed.

## P23 · Contested examples were effectively first-come by word order
- **Symptom**: When several words matched the same sentence, candidates were only flagged `shared_example`. A word with plenty of alternatives could keep a sentence that a word with almost no alternatives needed, because per-word limiting happened before global coverage was known.
- **Root cause**: No cross-word allocation phase; selection was independent per word.
- **Fix**: Two-phase candidate generation. Phase 1 collects every word's full passable pool. Phase 2 allocates shared examples greedily: the word with the fewest exclusive passable examples goes first; words with at least `limit` exclusive examples skip shared ones (`shared_not_needed`); losing words record `allocated_to_other_word` with the winner as owner. Selected fronts are unique within the batch.
- **Evidence**: `tests/test_coverage_allocation.py`; `planner.build_candidates()`.
- **Status**: Fixed.

## P24 · DeepSeek Flash spent the whole token budget on reasoning
- **Symptom**: The first `metric` draft returned HTTP 200 with empty `content` and `finish_reason="length"`; `reasoning_content` used all 1000 and then 2000 `max_tokens`. Raising only the prompt did not help until the decision rules became more decisive.
- **Root cause**: `deepseek-flash` is a reasoning model; `max_tokens` includes reasoning tokens. The original prompt invited long deliberation over an ambiguous word.
- **Fix**: Default `LLM_MAX_TOKENS=4000`; added a "判断纪律" section to prompt v1 (decide promptly, 40-character reason, all-proper-noun candidates go straight to `defer`); the client now raises a clear error when `finish_reason="length"` and content is empty.
- **Evidence**: `src/anki_auto/resources/prompts/card_decision_v1.md`; `config.py`; `llm_client.py`; the 25-word run completed with 0 failures and 28,816 total tokens.
- **Status**: Fixed. Update 2026-11-29: prompt v2 output exceeded 4000; the default is now 12000 and the client auto-escalates to 24000 (P43).

## P25 · The model created reverse supplements
- **Symptom**: For `disruptive`, the primary card tested the common sense “破坏性的” (`uncommon_sense=false`) but the model also created a supplement for the rarer “颠覆性的” sense, violating the current supplement direction.
- **Root cause**: The prompt stated the rule but validation did not enforce it.
- **Fix**: `validate_decision()` rejects `supplement.action` create/needs_review with an example when `primary.uncommon_sense=false`; `accept_drafts()` skips reverse supplements; invalid cached decisions are refetched instead of failing the word.
- **Evidence**: `tests/test_llm_decision.py::test_accept_skips_reverse_supplement`; the rerun of `disruptive` produced no supplement.
- **Status**: Fixed.

## P26 · Risky examples were not forced into review
- **Symptom**: `nasty` selected an example with an unmatched ASCII quote; `genius` selected an example with an empty translation. Both were auto-accepted without review.
- **Root cause**: No quote-balance quality flag; empty translation was not treated as a review risk; code trusted the model's `needs_review` flag.
- **Fix**: Added `possible_unbalanced_quote` to `quality_flags`; `RISK_FLAGS` now includes it and `empty_translation`; `accept_drafts()` forces `needs_review=true` and appends a code-review reason when a chosen example carries a risk flag.
- **Evidence**: `tests/test_examples.py::test_unbalanced_quote_quality_flag`, `tests/test_llm_decision.py::test_accept_forces_review_for_risky_example`; the final report lists `spell` primary/supplement and `genius` primary for review.
- **Status**: Fixed.

## P27 · Verify report hardcoded the manual model and prompt
- **Symptom**: The LLM verify report still showed `model=manual`, `prompt=p0_manual`, and no token usage.
- **Root cause**: `build_report()` hardcoded the trace fields, and verify did not read `drafts.json`.
- **Fix**: When accepted cards are LLM-origin, verify loads `drafts.json` and records the real model, prompt version, failures, and token usage; manual accepted files keep the manual trace.
- **Evidence**: `runs/2026-11-28/report_llm.md` shows `deepseek-flash`, `card_decision_v1`, and 28,816 tokens.
- **Status**: Fixed.

## P28 · The “manual” reference was actually Claude-authored
- **Symptom**: The 2026-11-28 baseline, the comparison table, and several docs called the reference “manual” or “human”. The 91.3% sense agreement was therefore described as LLM-vs-human, when it was actually DeepSeek-Flash vs Claude.
- **Root cause**: P0’s `author_accepted.py` was written by Claude and generated `accepted.json` with `model="manual"`; there were no provenance fields, so the label was never corrected.
- **Fix**: Reclassify the file as a **Claude reference** in the plan and decisions. Human labels now come only from explicit user review. A/B auto-accept and C/D/E/flagged review policy is recorded. `AcceptedCard` now carries `authored_by` / `reviewed_by` / `review_status`; the 2026-11-28 Claude reference is stored at `data/reference/2026-11-28/reference.json` (`authored_by="claude"`, `unreviewed`).
- **Evidence**: `runs/2026-11-28/author_accepted.py`; `data/reference/2026-11-28/reference.json`; `data/accepted/2026-11-28/accepted.json` (LLM 26, `authored_by="llm"`); report provenance section.
- **Status**: Fixed (provenance migrated); human-labeled reference set remains item 2.

## P29 · No single weekly entry and no automatic master update
- **Symptom**: Producing one batch required manually running `run` → `draft` → `accept` → `build` → `verify`, and `master.csv` was never updated automatically; the next batch would reprocess the same words.
- **Root cause**: The stages existed but were not orchestrated; the master only had a delta writer, not an idempotent batch merge.
- **Fix**: Added `anki-auto auto --cet ... --collins ...`. It snapshots inputs to `data/raw/{batch}/input/`, runs every stage, verifies the Anki txt, then merges the batch into the master idempotently with a backup. `runs/{batch}/run_summary.json` records the run. Partial LLM failures keep partial outputs and exit 2; 0-card batches are valid.
- **Evidence**: `tests/test_auto.py`; `cli.cmd_auto()`; `master.merge_delta()`.
- **Status**: Fixed.

## P30 · Empty batches failed validation
- **Symptom**: A batch with 0 cards (all words old or deferred) produced a header-only txt, but `verify` failed with “没有数据行”.
- **Root cause**: `validators.validate_text()` treated an empty data section as a hard error; the master merge also rewrote the file even for an empty delta.
- **Fix**: Added `allow_empty` to the validators; `verify` enables it when `accepted.cards` is empty. `merge_delta()` returns 0 without rewriting when the delta is empty, so rerunning an empty batch does not delete prior master rows.
- **Evidence**: `tests/test_auto.py::test_auto_zero_card_batch_is_valid`, `tests/test_auto.py::test_merge_delta_is_idempotent`.
- **Status**: Fixed.

## P31 · Existing batch inputs blocked the auto entry
- **Symptom**: Running `auto` on the existing 2026-11-28 batch failed with “含有额外的 CSV”, because the batch directory already held the two original Eudic exports and `auto` added standard-named copies next to them.
- **Root cause**: The input snapshot and the directory inspected by the parser were the same; the extra-file guard treated the original exports as foreign files.
- **Fix**: Snapshot to `data/raw/{batch}/input/` and run inspect only on that directory; the parent batch directory may keep the originals. Existing `accepted.json` is backed up to `runs/{batch}/accepted_before_auto_*.json` before being overwritten.
- **Evidence**: `tests/test_auto.py::test_auto_ignores_originals_and_backs_up_accepted`.
- **Status**: Fixed.

## P32 · Token usage was invisible when every word hit the cache
- **Symptom**: After a successful run, the window showed no meaningful token consumption. The 2026-11-28 rerun had 25 cached words and 0 fresh API tokens, but the GUI only read the fresh total, so the user saw 0 with no explanation.
- **Root cause**: `drafts.usage` aggregated only fresh API calls; cached responses' original usage was discarded. `run_summary.json` and the GUI did not distinguish fresh from cached tokens.
- **Fix**: Added `DraftsFile.cached_usage`; `run_summary.json` now records `cached_tokens`, `api_calls`, and `cache_hits`; the GUI shows a dedicated token line separating fresh API tokens from cached tokens; the LLM report shows both. A fully cached run now reads “本次 API tokens 0；缓存命中 25，缓存对应 tokens 67,979（历史生成成本）”.
- **Evidence**: 2026-11-28 rerun: 25/25 cached, 0 fresh tokens, 67,979 cached tokens (sum of the cache entries' original usage); `tests/test_auto.py` checks the new summary fields.
- **Status**: Fixed.

## P33 · Master and canonical accepted disagreed on 2026-11-28
- **Symptom**: After the GUI run merged 26 LLM records into the master, the canonical `accepted.json` and delivery txt had been restored to the 27-card Claude reference. The next build/dedupe would use LLM meanings while the fact source said reference.
- **Root cause**: The master merge and the canonical accepted were changed in separate steps, with no provenance field to make the author/status explicit.
- **Fix**: Aligned the canonical accepted and delivery txt to the LLM 26-card version (matching the master); stored the 27-card Claude reference at `data/reference/2026-11-28/reference.json`; added provenance fields and a report section. Verify now uses `authored_by` to attach LLM traces.
- **Evidence**: master 761 records with 26 for the batch; canonical accepted 26 LLM cards (`auto-accepted`); reference 27 Claude cards (`unreviewed`); report “来源与复核”.
- **Status**: Fixed.

## P34 · A correct sense was paired with an unclear example (`implicit`)
- **Symptom**: The Claude reference for `implicit` used “Implicit within Tylor's definition is the concept that…”, a fronted/inverted and abstract sentence. The sense “内含的” is correct, but the example is hard to parse; the LLM chose the clearer “implicit gender bias” sentence.
- **Root cause**: The prompt asked for a sentence that supports the sense but did not explicitly require example clarity/teaching value, so a syntactically marked but technically correct sentence could win.
- **Fix**: Planned P1c (after P1b): per-candidate `sense_fit` / `clarity` / `issues`, choose the clearest same-sense example, and use a sense-only fallback when every example is poor. The reference set is not modified automatically; `implicit` stays at `ex_0003` as the human-decision trace, and the LLM's `ex_0006` is evidence for review.
- **Evidence**: `runs/2026-11-28/form_analysis.md`; 11.28 comparison (`implicit` ex_0003 vs ex_0006); plan P1c.
- **Status**: Mitigated; P1c-1 prompt v2 marks ex_0003 poor and selected ex_0006 in live validation (2026-11-29). Human review still decides.

## P35 · Dictionary-coverage gap did not trigger a supplement (`compact`)
- **Symptom**: `compact` in the 2026-11-09 exam sentence means `n. 契约，协定`, but Collins lists only adjective/verb/“化妆粉盒” senses and no “契约”. The LLM returned the correct exam sense, but there was no rule to supplement a distinct Collins sense; the current code would also reject a supplement when `primary.uncommon_sense=false`.
- **Root cause**: The supplement policy only distinguished “primary uncommon → common supplement”; it had no dictionary-coverage field or `dictionary_gap` trigger. The validation guard rejected reverse supplements.
- **Fix**: Planned P1c: add `primary.dictionary_coverage` and `supplement.trigger`, allow `trigger=dictionary_gap` supplements when the primary sense is missing/partial in Collins and one distinct Collins sense has an independent example; mark `needs_review=true`. `compact` example: primary `n. 契约，协定` + supplement `v. 把…压实` from the 2018 CET-4 sentence. The 81-word set is unchanged.
- **Evidence**: `runs/2026-11-28/compact_analysis.md`; parsed JSON (11-09); plan P1c.
- **Status**: Open (P1c planned after P1b).

## P36 · Legacy multi-sense label forced a rare idiom (`drift`)
- **Symptom**: The 81-word reference for `drift` carries `v. 漂移，逐渐移动；（关系）疏远` and the legacy example “people drift apart” / “人是会渐行渐远的”. The relationship sense is rare and not in Collins; the old script chose an example for it. A production-constrained LLM probe instead chose the common `v. 不知不觉进入（某种状态）` with “drifted into a dream-like state” (`ex_0003`).
- **Root cause**: Legacy master meanings are multi-sense strings (`BACK`), and the reference inherited them without normalizing to one contextual sense. The old script also selected the rare-idiom example.
- **Fix**: The LLM must resolve one contextual sense and prefer a common/transferable Collins sense with a clear example when available; do not force a rare idiom. Human review corrects the reference; the 81-word set is not modified automatically. Add `drift` as a P1c evaluation case.
- **Evidence**: `runs/2026-11-28/drift_probe.md`; reference entry; parsed_v6 examples.
- **Status**: Mitigated (human review corrected the reference to `v. 漂移，逐渐移动`); P1c evaluation pending.

## P37 · Trailing number left in the English front (`residence`)
- **Symptom**: The first-batch `residence` card/master row front ends with `...after ten years of residence." 1990`, while the translation is empty. The trailing year should be the start of the Chinese translation.
- **Root cause**: The 2026-10-18 first batch predates the number-migration rule; the historical master/card retained the bad split. The existing unit list was also narrow (`世纪/年代/年/月/日/岁/%/倍`).
- **Fix**: The current parser already moves `1990` to `1990年...` for this sentence. Expanded the number-unit list to common measure words/units and decimal/thousands handling; added regression coverage. Historical master/cards are not modified.
- **Evidence**: `runs/2026-11-28/residence_parsed.json`; `tests/test_examples.py::test_number_migration_with_measure_words`; handbook §4.4.
- **Status**: Fixed for current parsing; historical `residence` card untouched by decision.

## P38 · P1b review design required direct CSV editing
- **Symptom**: The first P1b design handed the reviewer a CSV/queue file to edit. CSV rows are wide, example IDs are easy to mistype, and there is no validation, progress, or safe resume.
- **Root cause**: The review artifact and the review interface were conflated. A machine-readable queue is necessary, but a spreadsheet is a poor interactive editor for semantic decisions.
- **Fix**: `review.json` is now the machine contract only. The human uses `anki-auto review --batch ...`, an interactive terminal queue that shows the draft, Collins/historical senses, and numbered candidates; approve/change/defer/skip/fallback decisions are validated and saved after every word. The service layer (`review.py`) is UI-agnostic, so a future GUI/web page can reuse it. `accepted.json` remains the source of truth; `auto` exits 3 while review is pending and `auto --resume` continues after it.
- **Evidence**: `src/anki_auto/review.py`, `src/anki_auto/review_cli.py`, `tests/test_review.py`, `tests/test_auto.py::test_auto_pauses_for_review_and_resume_completes`; a read-only dry-run on the real 2026-11-28 drafts splits 19 auto-accepted words and 6 review items (`metric`, `herd`, `spell`, `diffuse`, `robust`, `genius`).
- **Status**: Implemented; P1b mechanics were validated in a temporary copy on 2026-11-28 (19 auto / 6 review, all five actions, resume and merge). Real human review of a production batch is still pending.

## P39 · `build` exited 1 instead of 3 while review was pending
- **Symptom**: Running `anki-auto build --batch ...` with pending review printed the correct refusal message but exited `1`. The documented stable contract is `3` for review pending.
- **Root cause**: `cmd_build` caught `ReviewPendingError` in the generic failure branch and returned `1`.
- **Fix**: Return `3` for `ReviewPendingError`; keep `1` for real build failures. Regression test updated to assert `3`.
- **Evidence**: `src/anki_auto/cli/commands/build.py`; `tests/test_review.py::test_build_refuses_pending_review`.
- **Status**: Fixed.

## P40 · A completed `weekly --resume` could not be run again
- **Symptom**: After a successful resume merged the batch, running `weekly --resume` again failed verify with “跨批重复正面 22 条”. The master was unchanged, so merge was idempotent but the rerun was blocked.
- **Root cause**: `run_verify` compared the new output against every master front, including rows from the current batch. The first verify runs before merge, so it did not see them; a rerun, a retry after a merge failure, or a standalone verify after merge did.
- **Fix**: Exclude `record.batch == batch` from the master front keys used by the cross-batch check. Within-batch collisions remain covered by `find_duplicate_fronts`. Regression test runs the completed resume a second time and checks the batch rows are unchanged.
- **Evidence**: `src/anki_auto/services/stages.py`; `tests/test_auto.py::test_auto_pauses_for_review_and_resume_completes`; the temporary 2026-11-28 validation now completes two consecutive resumes with an unchanged master hash.
- **Status**: Fixed.

## P41 · Installed builds silently lost the public skip rules
- **Symptom**: In a clean-venv wheel install, `config --json` showed `project_root` inside `site-packages`. `run_candidates` looked for `<project_root>/data/quality/skip_examples.json`, but the wheel contained no quality rules, and `load_skip_rules` returned an empty list. Installed users would silently lose the historical skip rules.
- **Root cause**: The quality rules lived only in the repository's `data/quality/` directory. They were not package data, and the loader relied on the source-checkout `project_root`.
- **Fix**: Ship `skip_examples.json` under `src/anki_auto/resources/quality/` and declare it in package-data. `quality_rule_source()` now prefers `{home}/data/quality/skip_examples.json` and falls back to the packaged resource; `load_skip_rules()` accepts a `Path` or a `Traversable`. The public `data/quality/` copy is retained and a test enforces equality with the packaged copy.
- **Evidence**: `src/anki_auto/config.py`, `src/anki_auto/planner.py`, `src/anki_auto/services/stages.py`, `tests/test_quality_rules.py`; the rebuilt wheel contains `anki_auto/resources/quality/skip_examples.json`.
- **Status**: Fixed.

## P42 · The release publish job could not infer the repository
- **Symptom**: The first `v0.1.0` tag run (46238915316) built both distributions successfully but failed in the `publish` job at “Create GitHub Release”; no GitHub Release was created.
- **Root cause**: The `publish` job only downloaded the build artifact and never checked out the repository. `gh release create` therefore had no git remote from which to infer the owner/repository.
- **Fix**: Pass `--repo "$GITHUB_REPOSITORY"` to `gh release create` (commit `460b483`). The tag was moved from `3afc376` to `460b483` because no release existed yet, and the rerun created the release with both assets.
- **Evidence**: `.github/workflows/release.yml`; run 46239205143 (`build` and `publish` both success); release `v0.1.0` with `anki_auto-0.1.0-py3-none-any.whl` and `anki_auto-0.1.0.tar.gz`.
- **Status**: Fixed.

## P43 · Prompt v2 output exceeded the 4000-token cap
- **Symptom**: The first full 2026-11-28 v2 run failed 7 of 25 words with empty `content` and `finish_reason="length"` (`communal`, `wit`, `herd`, `spell`, `diffuse`, `shallow`, `genius`); the second run still failed 5.
- **Root cause**: v2 adds per-candidate assessments and clarity fields; DeepSeek reasoning plus the larger JSON exceeded the 4000-token cap. A live `herd` retry with 12000 completed normally at 4,468 completion tokens.
- **Fix**: Raise the default to 12000; when content is empty/partial and `finish_reason="length"`, the client doubles `max_tokens` (from 4000 it reaches 16000 with two retries; the default 12000 reaches 24000) before failing. Regression tests cover both empty and partial JSON.
- **Evidence**: `src/anki_auto/llm_client.py`, `src/anki_auto/config.py`, `tests/test_llm_client.py`; the 12000-token `herd` retry succeeded.
- **Status**: Fixed; the rerun eliminated max_tokens truncation. Only network failures remained, and `spell` was retried separately.

## P44 · Windows rejected the direct corpus database replacement
- **Symptom**: The second real `corpus build` completed the 382 MB temporary database but failed at `os.replace` with `WinError 5` (“拒绝访问”) when replacing the existing `corpus.sqlite`; the temporary database was left behind.
- **Root cause**: On Windows, the existing large database could not be replaced directly while a file handle/delete-sharing constraint was present. Moving the old file aside and then moving the new file in succeeded.
- **Fix**: `_replace_corpus()` first tries the atomic `os.replace`; on failure it moves the old corpus to `.old`, moves the new corpus in, and deletes the backup. If both attempts fail it keeps the complete temporary database and raises a clear error. A regression test simulates the first replace failure.
- **Evidence**: `src/anki_auto/corpus/store.py`; `tests/test_corpus.py::test_corpus_replace_falls_back_when_direct_replace_fails`; the real rebuild produced a 364.7 MiB corpus with `integrity_check=ok`.
- **Status**: Fixed.

## P45 · `mdict-utils` had conflicting MIT/GPL licensing
- **Symptom**: `mdict-utils` metadata and PyPI declared MIT, but the bundled `readmdict.py` header explicitly declared GPLv3; the package also shipped an Anti-996 license. The MIT declaration cannot relicense the GPL source file. The `readmdict` PyPI package had the same conflict; `mdict` and `pymdict` were unrelated.
- **Root cause**: The package reused the GPLv3 `readmdict.py` from `mdict-analysis` under an overall MIT metadata declaration, without an explicit dual-license grant.
- **Fix**: Implemented an independent MDX 2.x reader (`mdx_reader.py`) and removed the `mdict-utils` import/dependency. The only third-party code is the MIT-licensed RIPEMD-128 helper from `zhansliu/writemdict`, attributed in `_ripemd128.py` and `THIRD_PARTY_NOTICES.md`.
- **Evidence**: `src/anki_auto/corpus/adapters/mdx_reader.py`, `_ripemd128.py`, `tests/test_mdx_reader.py`; the independent reader produced all 34,414 keys/entries byte-for-byte identical to `mdict-utils`, and `corpus inspect/build` pass after uninstalling it.
- **Status**: Fixed.

## P46 · `trial` needed two common senses, but the supplement rule blocked it
- **Symptom**: The historical `trial` card had meaning `n. 试验，测试` but its example was the legal “审判” sentence. Re-running with prompt v2 made the LLM choose only the legal sense (`n. 审判，审讯`) because the history already contained the experiment sense. Both senses are high-frequency and semantically far apart; one card should not carry both, but the old prompt and validator only allowed a supplement when the primary was an uncommon sense.
- **Root cause**: The supplement guard treated every `primary.uncommon_sense=false` supplement as a reverse supplement, so it could not model two common polysemous senses. Prompt v2 also only described “common + uncommon” splitting.
- **Fix**: Prompt v3 adds explicit common-polysemy splitting with `supplement.trigger="common_polysemy"`; `LLMSupplement` has an explicit `trigger` field. Code still rejects reverse supplements unless the trigger is `common_polysemy`, and supplement cards still enter review. The `2026-12-16-trial` batch now holds the legal primary card; the experiment-supplement card is stored in `data/holding/held_cards.json` until the weekend conversion, outside master/Anki.
- **Evidence**: `src/anki_auto/resources/prompts/card_decision_v3.md`; `src/anki_auto/llm_decision.py`; `tests/test_llm_decision.py::test_accept_allows_common_polysemy_supplement`; `runs/2026-12-16-trial/candidates.json`.
- **Status**: Prompt/code fixed; held card pending weekend conversion.

## P47 · Same-word replacement blocked by cross-batch duplicate verification (`engagement`)
- **Symptom**: Re-running the old word `engagement` produced a card whose front exactly matched the old `2026-10-18` master row (which had an empty meaning). Build/verify stopped with `跨批重复正面 1 条` and the batch could not be resumed until the old master row was removed. Because master merge is supposed to happen after Anki import, this created a circular dependency: verify failed, but the old row could not be removed/merged before import.
- **Root cause**: The cross-batch duplicate check treats every master row with the same front as a duplicate, including an old row of the **same word** that is being deliberately replaced. The replacement workflow had no explicit representation. Deleting the old row was the only workaround; auto mode correctly blocked that destructive pre-import edit until the user explicitly authorized it.
- **Workaround applied**: Backed up `data/master/master.csv` to `runs/2026-12-26-engagement/master_before_replace_20261226_105437.csv`, removed only the `engagement` `2026-10-18` empty row, then `notebook process --resume --batch 2026-12-26-engagement` passed verify.
- **Fix (implemented 2026-12-26)**: `Plan.replacements` records old rows for forced words; verify classifies same-word/same-front replacement as a warning with the old owner while different-word duplicates remain hard errors; `merge` atomically removes the recorded old rows and writes `replacement_rows_removed` into the manifest. Tests cover same-word same-front replacement and idempotent merge.
- **Evidence**: `out/2026-12-26-engagement/Anki真题词汇卡_2026-12-26-engagement_例句版.txt`, `runs/2026-12-26-engagement/report.json`, backup path above.
- **Status**: Fixed (2026-12-26): `Plan.replacements` records old rows for forced words; verify classifies same-word/same-front replacements as warnings while keeping cross-word duplicates as errors; `merge` atomically removes matched old rows. Regression: `tests/test_notebook_process.py::test_force_same_front_records_replacement_and_merges`.

## P48 · Deferred `ballot` / `manifest` needed supplement examples
- **Symptom**: After the 2026-12-26 batch, `ballot` and `manifest` were deferred during review. `manifest` had a primary CET sentence but the LLM returned `supplement_no_suitable_example`; Longman had `the ship's cargo manifest` (`longman:ex_0007`) for the missing noun sense. `ballot` had already received Longman candidates because its primary CET example was owned by `plough`.
- **Root cause**: Longman evidence was only injected when the primary CET candidate pool was empty. There was no second pass to supply Longman evidence specifically for a missing supplement, so existing deferred words could not use the evidence.
- **Fix**: Implemented Supplement Repair Pass (`supplement_repair_v1.md`) using up to 8 Longman bilingual examples, only when primary is usable and supplement lacks an example. Primary is unchanged; repaired supplements enter review.
- **Evidence**: `src/anki_auto/resources/prompts/supplement_repair_v1.md`; `src/anki_auto/llm_decision.py`; `tests/test_llm_decision.py::test_supplement_repair_uses_longman_evidence`.
- **Status**: Implemented; `ballot`/`manifest` reset to pending and being rerun in `2026-12-26-supplement-repair`.

---

# 4. Engineering environment and tooling issues

## E01 · `pip install -e ".[dev]"` reported a hash mismatch
- **Symptom**: The first dependency install failed with `THESE PACKAGES DO NOT MATCH THE HASHES`, reporting `unknown package`.
- **Root cause**: The local pip/network mirror returned content inconsistent with an expected hash for a build dependency; the package name was not exposed.
- **Fix**: Install step by step with `--no-cache-dir`; stop using a one-shot `-e ".[dev]"`.
- **Status**: Mitigated (environment issue; project dependencies unchanged).

## E02 · Missing `bdist_wheel` broke the editable install
- **Symptom**: `pip install -e . --no-build-isolation` failed with `invalid command 'bdist_wheel'`.
- **Root cause**: The venv had setuptools 65.5.0 and no wheel package.
- **Fix**: Install `wheel` first, then rerun the editable install with `--no-build-isolation`.
- **Status**: Resolved.

## E03 · Intermittent proxy disconnects
- **Symptom**: Installing `packaging` metadata raised `ProxyError: Cannot connect to proxy`, then recovered on retry.
- **Root cause**: The local proxy is unstable.
- **Fix**: Retry; dependencies eventually installed successfully.
- **Status**: Mitigated.

## E04 · Chinese text rendered as mojibake in the Windows console
- **Symptom**: Python output showed `����` in Git Bash, although the files themselves were valid UTF-8.
- **Root cause**: The terminal code page does not match UTF-8; the data is fine.
- **Fix**: Verify file encoding by reading with `utf-8-sig` and viewing through the `Read` tool; do not mistake console mojibake for data corruption.
- **Status**: Mitigated (display-only).

## E05 · `\uXXXX` escapes were altered when editing files
- **Symptom**: While editing the CJK regex, the file briefly contained double-backslash `\\u4e00`, which broke the character class.
- **Root cause**: The edit transport handled backslashes/Unicode escapes differently than expected.
- **Fix**: Rewrite the line with a script that builds a single backslash via `chr(92)`; verify with `grep -n ... | cat -A`. The final pattern is `r"[一-鿿　-〿＀-￯]"`.
- **Status**: Resolved.

## E06 · No uv and no preinstalled pydantic
- **Symptom**: Python 3.11.9 and pip 24.0 are available, but uv is absent and pydantic is not installed globally.
- **Root cause**: New machine environment.
- **Fix**: Create a project-local `.venv` and install pydantic / httpx / python-dotenv / pytest / ruff from `pyproject.toml`.
- **Status**: Resolved.

---

# 5. Open decisions

| ID | Item | Current default | Owner |
|---|---|---|---|
| D01 | Whether to relax the example length limit | 240 characters, configurable | User |
| D02 | LLM provider and model | Undecided; integrate in P1 | User |
| D03 | Supplement trains the common meaning (opposite of old cards training the uncommon sense) | Follow the rule handbook: supplement the common meaning | User final confirmation |
| D04 | Back up the first 349-word card txt | Missing; does not block | User |
| D05 | Whether old-word new context gets automatic targeted supplements | Reminder only; no automatic card | User (P3) |
| D06 | Data source for the “missing supplement” list | Empty in P0 (manual judgment) | LLM drafts in P1 |
| D07 | Historical parsed-JSON compatibility adapter | Not implemented; original files preserved | Later offline experiments |
| D08 | Role of `rebuild_master.py` as a disaster-recovery tool | Reference only; not the source of truth | User / later |
| D09 | Timing of master accept | Merge delta manually after Anki import is confirmed | User |
| D10 | Whether to review `attribute` for a new context | Skipped by default | User |

---

# 6. Lessons learned

1. **Formatting errors are the most dangerous**: quotes, tabs, cut tags, and the truncation order can make an entire batch unusable. All of them are now covered by code validation.
2. **Semantic errors are the most subtle**: sense mismatch, proper-noun sentences, fragments, and forced supplements. Code only flags them; the LLM and a human decide, and `needs_review` must be preserved.
3. **Cross-batch consistency matters more than single-batch correctness**: duplicate fronts, old-word reprocessing, and master drift can only be solved by “compare first, process second”. P0 compares against the master before generating candidates.
4. **The source of truth must be structured**: `accepted.json` replaces reverse-engineering from txt and is the common basis for traceability, reports, and master deltas.
5. **Every incident must leave a defense**: a code rule, a test, a validation, or a checklist — at least one. Otherwise the next person will hit the same pit.
