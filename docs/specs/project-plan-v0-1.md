# Project Plan v0.1

> Status: draft
> Owner: project owner
> Last reviewed: 2026-11-28
> Supersedes: none
> Related: `docs/specs/workflow-llm-handbook-v0-1.md`, `docs/key/001-issues-and-fixes.md`, `docs/decisions.md`

## 1. Purpose

This document defines the project roadmap and, in particular, the division of labor for LLM-assisted semantic judgment in P1. It does not replace the rule handbook; business rules remain authoritative there.

## 2. Current state (P0 complete; P1a/P1b implemented)

- Deterministic core: CSV inspection, dual-source merge, example parsing, word forms, truncation/highlighting, card building, validation, master delta, reports.
- Batch planning and deduplication against the master table.
- Candidate quality flags and explicit exclusion reasons.
- Coverage-aware allocation of examples shared by several words.
- Deferred queue for words whose clean examples are owned by earlier cards.
- P1a: DeepSeek Flash drafts, schema validation, cache, provenance, auto-accept.
- P1b: conservative auto-accept gate, `review.json` queue, interactive `review` CLI, `auto` pause/resume, build gate.
- 199 regression tests; deterministic builds; 2026-11-28 batch verified with 27 cards (P1a baseline).
- P1c-1 (clarity, fallback, schema 2) is implemented; P1c-2 and the A/B-vs-C/D semantic judge remain future work.

## 3. Division of labor

### 3.1 Code (deterministic)

- Parse and normalize inputs; locate columns by header.
- Generate candidate examples and sort by source priority/year.
- Enforce hard filters: non-empty English, word present after truncation, no cross-batch duplicate front.
- Allocate examples shared by multiple words.
- Build cards: truncate first, then highlight; formatting, quoting, tabs, fallback.
- Validate output and produce reports.
- Maintain the deferred queue and master delta.

### 3.2 LLM (semantic judgment only)

The LLM answers “which meaning(s) should the learner memorize for this word?” from the dictionary material and candidate examples, then assigns examples to those meanings. It never touches the final card format.

### 3.3 Human

- Confirm low-confidence decisions, supplements, deferrals, and any conflict between dictionary and context.
- Decide when to accept the master delta after importing cards into Anki.
- Change project rules and policies.

**Input workflow note**: the Eudic export is already a vocabulary book, so there is no default "delete words I already know" step. Optional manual removal of erroneous entries remains allowed.

## 4. LLM work definition: meaning first, example second

The LLM's core question is: **which meaning(s) should the learner memorize for this word?** It answers from the Collins senses, candidate examples, and translations. It does not start by choosing a sentence.

### 4.1 Decision order

1. **Determine the learning target(s)**: decide the sense(s) worth training in the exam context. Usually one; when the word has a common/rare split (熟词生义), decide whether a second card is needed. At most two targets: one primary, one supplement.
2. **Fix each target's sense**: part of speech, one Chinese sense (optional collocation or scope), and whether it is uncommon (`uncommon_sense`). Do not stack dictionary senses.
3. **Assign examples**: for each target, choose a different candidate `example_id` that independently supports it. Prefer complete, self-contained, high-learning-value sentences; source priority and year only break ties.
4. **Decide the output**: if the primary target has a clean example, produce it. If not, recommend `defer` and enqueue the word. Do not switch to another sense merely because it has an example, and do not use a poor example. If only the supplement target lacks an example, return `no_suitable_example` and still produce the primary.
5. **Flag confidence**: set `needs_review` when the sense, the example, or the dictionary/context relation is uncertain.
6. **Explain briefly**: why these targets, why these examples, why defer or supplement.

## 5. What the LLM must not do

- Invent or rewrite English examples, translations, sources, years, or `example_id`s.
- Output HTML, tabs, or a complete Anki file.
- Override master deduplication, coverage allocation, or the deferred queue.
- Force a supplement when no suitable example exists.
- Present a low-confidence guess as high confidence.
- Process already-handled words without an explicit human request.
- Change an already-fixed learning target merely because another sense has an example.
- Use a poor example or a different sense to avoid `defer` when the primary target has no clean example.

## 6. Input/output contract

### 6.1 Input per word

- `word`
- Collins parsed senses: `num`, `pos`, `zh`
- Eudic pure-sense text only when Collins senses are missing or the raw definition has no `media_title` block; trimmed to a reasonable length
- Candidates: `example_id`, source, year, **full English**, Chinese translation, quality flags
- Previous senses: only `batch`, `type`, `meaning`, and only for old words; never previous `front_en`
- Policy: selection preference, no-fabrication rules, defer allowed, supplement rules

Candidates are already post-dedupe: exact duplicates, cross-batch duplicate fronts, shared-example losers, skip-rule matches, and unusable examples have been removed before sending.

Not sent: exam tags (for now), excluded-example details, raw CET/Collins definitions, CSV/master rows, file paths, notes, phonetics, or star ratings.

P1 sends the full English and lets the model judge the complete sentence. Truncation-aware selection is a later optimization (see §13).

### 6.2 Output per word

```json
{
  "word": "marshal",
  "recommendation": "create | defer | needs_review",
  "primary": {
    "example_id": "ex_0003",
    "meaning": "n. 消防队长；（警察）局长",
    "uncommon_sense": true,
    "confidence": "high",
    "needs_review": false,
    "reason": "The chosen sentence tests the fire-chief sense."
  },
  "supplement": {
    "action": "none | create | no_suitable_example | needs_review",
    "example_id": null,
    "meaning": null,
    "reason": "No remaining example independently supports the common sense."
  }
}
```

`meaning` is decided before `example_id`. On `defer`, `primary.example_id` is null and no card is produced. `supplement` is evaluated only after the primary target is fixed.

Code validates the schema, checks that IDs exist, rebuilds English/translation from candidates, and rejects fabricated or malformed decisions.

## 7. Pipeline changes for P1

```text
candidates.json
  ↓ draft (LLM per word)
drafts.json + llm_raw/
  ↓ accept / review gate (safe cards auto-accept; others -> review.json)
  ↓ review (interactive CLI, human decisions)
accepted.json
  ↓ build / verify (unchanged)
```

- Model: DeepSeek Flash (`deepseek-flash`) at `https://api.deepseek.com`, cloud-only for P1.
- Local Ollama is a later option for selected simple tasks, not a full local mode.
- Each word is one API call; `temperature=0` or near zero; timeout 30 seconds; 2 retries.
- `max_tokens` defaults to 12000 because `deepseek-flash` spends tokens on reasoning; on empty/partial content with `finish_reason="length"` the client doubles it (12000→24000; 4000→8000→16000 with two retries) before failing.
- Strict JSON output, Pydantic validation, limited retries.
- Cache key: word + candidate hash + prompt version + model.
- Save raw responses for audit; never log secrets.
- `MockLLMClient` keeps tests offline.
- Token usage is recorded per call and aggregated in the batch report. No dollar cap yet.
- P1a (historical): `draft` writes `drafts.json`, then automatically writes `accepted.json`.
  - `recommendation=defer` is enqueued in `data/deferred/deferred.json` automatically.
  - `needs_review=true` cards are still accepted but keep the flag and are listed in the report.
- P1b (active): `draft`/`accept` writes `accepted.json` plus `runs/{batch}/review.json`. Safe decisions auto-accept; pending items block `build`. `review` applies human decisions; `auto` exits 3 while pending and `auto --resume` completes the batch. `--no-review` restores P1a behavior.
- Evaluation runs may pass `--accepted-out runs/{batch}/accepted_llm.json` to compare against the manual baseline without overwriting `data/accepted/{batch}/accepted.json`; use `--no-review` when the comparison must not create a review queue.
- Multi-word calls are a later optimization; P1 uses one call per word.

## 8. Evaluation plan

### 8.1 Reference set

- The 2026-11-28 accepted file (25 new words: 23 cards + 2 deferrals) as a **Claude reference**.
  - **Provenance**: authored by Claude during P0 (`author_accepted.py`), not by the user. Comparisons against it are model-vs-model, not human-validated.
- The 81-word reference set at `data/reference/reference-set-v1/` is the **human-reviewed** reference for evaluation and calibration: 65 approved, 15 overridden, 1 skipped; 81 entries retained; `reviewed_by=user`; `proposed_by` unchanged (25 claude, 56 legacy); audit in `review_applied.json`.
- Historical hard cases from parsed JSON: stall, marshal, heritage, trait, deform, hover, novel, contest, spice, absorb, conceal/lip, consensus/legislation, commit/curriculum.
- The deferred words metric and robust must be recommended for deferral or marked `needs_review`.

### 8.2 Metrics

- Schema validity: 100% after retries.
- Example ID validity: 100%; zero fabricated examples.
- Sense–example consistency: human rating, target ≥ 90% acceptable.
- Primary example quality: target ≥ 90% acceptable.
- Uncommon-sense flag agreement: measured against manual review; disagreements adjudicated.
- Supplement decisions: no forced supplements; missing supplements correctly reported.
- Deferral accuracy: metric/robust and similar cases should defer or review.
- Review honesty: low-confidence cases must be flagged.

Do not require exact string match with the reference cards; judge quality, not identity.

### 8.3 Semantic comparison and review policy

Compare primary senses, not just example IDs:

| Category | Meaning | Review |
|---|---|---|
| A | Same example + same/near sense | Auto-accept |
| B | Different example + same/near sense | Auto-accept |
| C | Different sense, both defensible | Human review |
| D | Different sense, likely wrong or misdirected | Human review |
| E | Both defer | Human review of the deferral |

Metrics:

- **Sense agreement** = (A + B) / carded words.
- **Example agreement** = A / carded words.
- **Supplement agreement**: same, missing, different.
- **Deferral agreement**.
- **Example clarity**: clear/acceptable rate, whether a clearer same-sense candidate was chosen, and correct fallback/defer.
- **Decoupled examples**: high target-word clarity even when sentence complexity is high (e.g., `compact`); poor when word role is entangled with the structure (e.g., `implicit` ex_0003).
- **Dictionary-gap supplements**: correct `dictionary_coverage` / `trigger=dictionary_gap`, a distinct Collins sense with an independent example, and no forced supplements.
- **Review coverage**: how many C/D/flagged cases were actually flagged.

2026-11-28 Claude-reference result: sense agreement 21/23 (91.3%), same example 12/23 (52.2%), deferral agreement 2/2, supplements 2 same / 1 missing / 1 different. This is DeepSeek-Flash vs Claude, not human ground truth.

Review policy (**P1b is active; `--no-review` is the explicit P1a-compatible bypass**):

- A/B are high-confidence same-sense outcomes and are auto-accepted without human review.
- C/D/E, `needs_review`, risk-flagged examples, supplements, and deferrals go to human review.
- A/B classification must be independent enough to trust. Use a local small model or embedding-based judge to classify same/different sense; only high-confidence “same” counts as A/B. Calibrate it against a small human-labeled reference set and audit a sample of auto-accepted cards.
- Human labels come only from the user's review. The system must never label AI-authored data as human.
- Provenance is stored on accepted/reference records: `authored_by` (`human` / `claude` / `llm`), `reviewed_by`, `review_status`. The 2026-11-28 canonical is the LLM 26-card result (`auto-accepted`); the 27-card Claude reference is in `data/reference/2026-11-28/reference.json` (`unreviewed`).
- **The reference set is immutable to model output.** Never overwrite a reference label because the LLM chose a different example. For `implicit`, keep the reference `ex_0003` as the human-decision trace; the LLM's clearer `ex_0006` is evidence for the human to mark `change`. Only the user's review changes reference labels.
- **Reference examples are labels, not production cards.** A reference example may already be owned by another word in the master or another batch; that does not invalidate it. Cross-batch dedupe and coverage allocation constrain card generation, not the reference label. Evaluation must separate **sense-level correctness** from **card-level availability**: if the reference example is unavailable to the target word, an exact example mismatch is not a semantic error. Prefer the clearest example; record ownership or acceptable alternatives when known.

## 9. Milestones

### P1a — Draft and auto-accept

- Implement `llm_client.py`, `llm_decision.py`, prompt v1, draft stage, raw response storage, Mock client.
- `draft` writes `drafts.json`, then automatically writes `accepted.json`.
- **No human review gate in P1a**: every model decision is accepted; `needs_review=true` is recorded but does not block acceptance or building.
- `recommendation=defer` is enqueued automatically.
- Run offline on the reference set.
- Exit criteria: schema validity, zero fabrication, acceptable sense/example quality, review list produced.

**P1a result (2026-11-28)**: 25 words, 0 failures, 26 cards (23 primary + 3 supplement), 2 deferrals (`metric`, `robust`), 28,816 total tokens. Primary examples matched the manual baseline for 12 of 23 carded words. Review flags: `spell` primary/supplement and `genius` primary. The LLM version was written to `runs/2026-11-28/accepted_llm.json`; the manual `accepted.json` was not overwritten.

### P1b — Human review interruption (implemented 2026-11-29)

- Insert a review step between draft and accept.
- Auto-accept only A/B outcomes: high-confidence same-sense, no risk flags, no supplement, no deferral.
- C/D/E, risk-flagged, supplement, and low-confidence cards stay in the review queue.
- The local semantic judge proposes A/B vs C/D but is calibrated against human labels; low confidence becomes C/review.
- Human decisions are stored with `reviewed_by` and `review_status`; A/B remains model-approved, not human-approved.
- Exit criteria: one real weekly batch completes with a review queue; no formatting or deduplication regressions.

**Implementation (2026-11-29)**:

- Review is an interactive terminal command: `anki-auto review --batch <batch>`; it is not a CSV-editing step. The service layer is `src/anki_auto/review.py`, and `review_cli.py` is presentation only.
- `runs/{batch}/review.json` is the queue; `accepted.json` remains the source of truth. Review actions are approve, change, defer, skip, and fallback; every decision is saved immediately.
- Because the local semantic judge is not implemented yet, the interim auto-accept gate is stricter than A/B: only high-confidence, risk-free, single-card creates auto-accept. All deferrals, supplements, `needs_review`, low-confidence, and risk-flagged examples enter review.
- `auto` pauses with exit 3 and does not build or merge while review is pending. `auto --resume --batch <batch>` continues after review; `auto --no-review` preserves P1a behavior. `build` also refuses while pending items exist.
- The local A/B-vs-C/D judge remains open; it will refine the queue, not replace the human gate.
- Dry-run on the real 2026-11-28 `drafts.json`/`candidates.json` in a temporary copy splits 19 auto-accepted words and 6 review items (`metric`, `herd`, `spell`, `diffuse`, `robust`, `genius`); no project data was modified.
- Real weekly-batch exit validation is still pending; the mechanism and tests are in place (199 tests).

### P1c — Example clarity and fallback (P1c-1 implemented 2026-11-29; P1c-2 pending)

**Problem**: a correct sense can be paired with an example that does not clearly demonstrate it. Example: `implicit` in “Implicit within Tylor's definition is the concept that…” is fronted/inverted and abstract; the sense “内含的” is right, but the sentence is poor for learning. A clearer candidate is “implicit gender bias”.

- Prompt v2: for each candidate, assess `sense_fit`, `clarity`, and `issues` (fronted structure, abstract definition, proper-noun dependence, fragment, context dependency). Choose the clearest candidate that supports the chosen sense, not merely the first/highest-priority one.
- **Good-example criterion — decoupling**: a sentence may be syntactically complex and still be high quality if the **target word's own use is simple and immediately extractable**. Word learning and sentence analysis must be decoupled; the learner should not need to deconstruct a complex sentence to discover what the target word means.
  - High quality: `compact` in “The basic compact underlying representative government…” — `compact` is a simple noun (契约), while the sentence has a complex quote/embedding structure. The word meaning is extractable; the sentence complexity is a bonus for sentence analysis.
  - Poor: `implicit` in “Implicit within Tylor's definition is the concept that…” — the word's role is entangled with a fronted/inverted structure; the learner must parse the sentence to identify what `implicit` modifies.
- **Simple inflections are not defects**: `-s` / `-es` / `-ed` / `-d` / `-ing` and irregular forms are valid candidates and must not be excluded or penalized. Learners are expected to recognize them. P1c judges example clarity and sense fit, not whether the surface form is inflected.
- Output: `primary.example_quality` (`clear` / `acceptable` / `poor`), `primary.example_issues`, `primary.target_usage_clarity`, `primary.sentence_complexity`, `primary.decoupled`, and `recommendation="fallback"`.
- **Current policy: fallback.** If the sense is established but every usable example is poor, produce a sense-only fallback card. Do not pair a correct sense with a poor example. `defer` remains for cases where examples are absent or already owned.
- Validation: `example_quality=poor` with `recommendation=create` is rejected or forced to review/fallback; `recommendation=fallback` requires a meaning and no `example_id`.
- Evaluation: add clarity labels to the reference set; specifically `implicit` ex_0003 (poor, coupled) vs ex_0006 (clear), and `compact` (complex sentence, decoupled word use — high quality). Metrics: clear-example rate, decoupled-example rate, whether the model picks a clearer same-sense candidate, and correct fallback/defer.
- **Legacy multi-sense labels**: historical master meanings may contain several senses and a rare idiom. `drift` is the example: the legacy reference has `v. 漂移，逐渐移动；（关系）疏远` with the “drift apart” sentence, but the production-constrained LLM chose the common `v. 不知不觉进入（某种状态）` with `drifted into a dream-like state`. The reference must be resolved to one contextual sense by human review; do not force the rare relationship idiom.

**P1c-1 implementation (2026-11-29)**:

- Prompt `card_decision_v3` asks for per-candidate `sense_fit` / `clarity` / `issues`, primary clarity fields, and explicit splitting of two common, high-frequency, semantically distant senses (`supplement.trigger=common_polysemy`).
- `accepted.json` / `review.json` use `schema_version=2`; new fields are optional so older files remain readable.
- `recommendation=fallback` creates a sense-only card. `create` with `example_quality=poor` is rejected; fallback requires a meaning, no example, and no supplement.
- The review queue routes fallback and coupled (`decoupled=false`) examples to human review; the review CLI shows quality/assessment details; reports include clarity counts.
- Live validation on `implicit`: the model selected `ex_0006` (“implicit gender bias”) and marked `ex_0003` as poor with `fronted_structure` / `proper_noun_dependence` / `abstract_definition`; `metric` still deferred because both candidates depend on institution names.
- P1c-2 remains: `dictionary_coverage` / `supplement.trigger=dictionary_gap`, `compact`, and `drift` multi-sense handling.

**Dictionary-coverage supplement (P1c sub-item)**

- Add `primary.dictionary_coverage` (`covered` / `partial` / `missing`) and `supplement.trigger` (`none` / `uncommon_primary` / `dictionary_gap`).
- If the primary sense is missing or partial in Collins and one distinct, common/transferable Collins sense has an independent example, create a supplement with `trigger=dictionary_gap` and `needs_review=true`.
- Do not supplement a rare or low-value Collins sense; do not stack multiple senses. If no independent example exists, return `no_suitable_example`.
- Validation: allow a supplement when `primary.uncommon_sense=true` **or** (`primary.dictionary_coverage=missing` and `supplement.trigger=dictionary_gap`).
- Example: `compact` primary `n. 契约，协定` (missing from Collins); supplement `v. 把…压实` using the 2018 CET-4 sentence “the vacant space left is compacted by the weight of the earth above”. The supplement is flagged for human review.
- Reference-set note: the 81-word set is not modified automatically. `compact` keeps its current primary-only entry; the human can record the supplement during review.

- **Future extension, not part of P1c now**: when the model returns `fallback` or `defer`, search a configured alternative corpus for examples and send the new candidates back to the LLM. See §13.

### P2 — Weekly one-command flow (implemented 2026-11-28)

- `anki-auto auto --cet <path> --collins <path> [--batch YYYY-MM-DD]`: snapshot inputs, run every stage, generate the Anki txt, and verify it. It does not update the master by default; after importing into Anki, run `anki-auto merge --batch <batch>`. `--merge` opts into the old automatic post-verify merge.
- `anki-auto gui` (or `anki-auto-gui`): a local tkinter window that selects the two CSVs and runs `auto`; it is a thin wrapper with no business logic. Automatic merge is an opt-in checkbox, off by default.
- Master merge is idempotent by batch, backs up the old master, writes an export manifest, and is skipped on verify failure; an empty delta is a no-op.
- Per-word LLM calls support `--concurrency N` (`1..20`, default `10`); output order remains deterministic.
- `words --csv` accepts a pure-word CSV, snapshots it, adds the words to the notebook, and runs the corpus-backed per-word pipeline without CET/Collins CSVs.
- `review --gui` is a local tkinter review window; it reuses the review service and does not contain business rules.
- Longman 6th is an explicit fallback dictionary: only bilingual examples are used, only when CET has no selected candidate after dedup/quality filtering; fallback cards always require review.
- 0-card batches are valid successes; partial LLM failures keep successful outputs and exit 2.
- Anki import remains manual.
- The review queue is implemented in P1b; cost tracking remains partial (token accounting only).

### P3 — Optional

- Old-word new-sense reminders.
- Cloze cards.
- Reverse cards, confusable-word cards.
- Weekly asset backup.
- **Corpus compression (deferred)**: per-entry zlib compression of `entry_html` could reduce the ~1.0 GiB HTML payload to ~300 MiB (full DB roughly 1.1 GiB → 400–450 MiB). This is a storage-format optimization, not part of the home migration; it requires a schema change, rebuild, and compatibility tests. Keep the current uncompressed corpus until then.

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| LLM fabricates examples or senses | IDs only; code rebuilds text from candidates; schema validation |
| Dictionary lacks the contextual sense (e.g. metric) | Allow grounded contextual sense with `needs_review` |
| Proper-noun sentences look attractive | Quality flags in prompt; defer/review allowed |
| Over-supplementing | Require a different example; `no_suitable_example` |
| Low-confidence guesses presented as certain | Confidence + review mandatory; human gate |
| Cost or latency spikes | One call per word; cache; budget; retries |
| Prompt drift | Prompt version in cache key and reports; raw responses kept |

## 11. Decisions and open items

### Resolved

1. **Provider/model**: DeepSeek Flash (`deepseek-flash`) at `https://api.deepseek.com`; cloud-only for P1.
2. **Local model scope**: later, only for selected simple tasks; not a full local mode.
3. **`defer` recommendation**: allowed.
4. **Grounded sense synthesis**: allowed when dictionaries do not cover the context, with `needs_review=true`.
5. **P1a scope**: draft and auto-accept; human review is inserted in P1b.
6. **Supplement in P1a**: produced and accepted, with the flag retained for later review.
7. **Timeout/retries/budget**: 30 seconds, 2 retries, `max_tokens=12000` (doubles on empty/partial length truncation; 4000 reaches 16000 with two retries), one call per word; token usage recorded; no dollar cap yet.
8. **Supplement direction**: common-meaning supplement when the primary tests an uncommon sense; the reverse is not enabled.
9. **Payload**: full English, Chinese translation, Collins parsed senses, Eudic pure-sense text only when needed, source/year, flags, and previous senses (batch/type/meaning) for old words only. No exam tags, no exclusion details.
10. **Review policy**: A/B same-sense outcomes auto-accept; C/D/E, risk flags, supplements, and deferrals go to human review.
11. **Provenance**: the 2026-11-28 “manual” baseline is Claude-authored, not human. Human labels come only from the user's review; AI-authored data is never labeled human.
12. **Provenance migration**: implemented. `AcceptedCard` carries `authored_by` / `reviewed_by` / `review_status`; the canonical 2026-11-28 accepted is the LLM 26-card result, and the 27-card Claude reference is preserved under `data/reference/2026-11-28/reference.json`.
13. **Example clarity, fallback, and dictionary-gap supplement**: P1c, after P1b. Per-candidate clarity assessment is retained; good examples are judged by target-word clarity and decoupling from sentence complexity; if the sense is correct but every usable example is poor, produce a sense-only fallback card for now. When the primary sense is missing/partial in Collins and a distinct Collins sense has an independent example, supplement it with `trigger=dictionary_gap` and `needs_review=true`. The reference set is immutable to model output; only human review changes labels.
14. **Human reference set v1 reviewed**: 65 approved, 15 overridden, 1 skipped; all 81 entries retained; `reviewed_by=user`; authors unchanged (25 claude, 56 legacy); audit in `review_applied.json`.

### Open

1. **Local semantic judge**: confidence threshold for A/B, model choice, and audit rate.
2. **Reference set expansion (optional)**: add new representative samples periodically; not blocking.
3. **Alternative corpus retrieval**: when the model returns `fallback` or `defer`, search a configured additional corpus and send the new candidates back to the LLM. Not implemented; future extension.
4. **Local small-model tasks**: smarter truncation/card-front selection, exam-tag parsing, and other repetitive normalization.
5. **Multi-word calls**: later optimization.
6. **Exam tag parsing**: improve reliability first; not sent in P1.
7. **Dollar budget**: add after model pricing is settled.

## 12. P1 acceptance criteria

- Prompt v1 and output schema frozen and versioned.
- `MockLLMClient` tests pass; no network in CI.
- Offline run on the reference set produces drafts for every word.
- Zero fabricated examples or IDs; all output passes Pydantic validation.
- Low-confidence, supplement, and deferral cases are listed for human review.
- Safe drafts are auto-written to `accepted.json`; other cases go to `review.json`. Deferrals are enqueued when approved (or in `--no-review` mode).
- Token usage per call is recorded and aggregated in the batch report.
- A human can review auto-accepted cards from the draft/report without re-reading the raw CSV.

## 13. Future optimizations

These are explicitly out of P1a but should shape the interfaces.

1. **Smarter truncation / card-front selection**: P1 sends the full English and the card still truncates at 240 characters. Later, a local small model can choose the best 240-character window or flag sentences whose key context would be lost.
2. **Exam tag parsing**: reliably extract 四级 / 六级 / 考研 tags and send them as a hint. Not sent in P1.
3. **Multi-word calls**: batch several words per request to reduce overhead. P1 stays one call per word.
4. **Local small-model tasks**: Ollama handles selected simple, low-risk work only (for example truncation windows, tag normalization, repetitive cleanup). The cloud model remains responsible for semantic judgment.
5. **Local semantic-equivalence judge**: classify A/B (same or near sense) vs C/D (different sense) with a confidence score. It only triages; it never defines the training sense. Calibrate it against a small human-labeled reference set and audit a sample of auto-accepted cards.
6. **Human reference set**: the 81-word set at `data/reference/reference-set-v1/` is **human-reviewed** (65 approved, 15 overridden, 1 skipped; 81 retained). `reviewed_by=user`; `proposed_by` remains 25 `claude` + 56 `legacy`; skipped entries stay with `review_status=skipped`. `review_applied.json` is the audit. Use it to calibrate the local judge and evaluate the cloud model.
7. **Historical parsed-JSON adapter**: read the five legacy JSON files for offline experiments.
8. **Optional card types**: cloze, reverse cards, confusable-word cards (P3).
9. **UI rework**: the tkinter window is a demo. A future UI should consume `run_summary.json` and the shared `inputs.py` / `run_view.py` helpers; all rules, orchestration, and validation stay in the CLI/service modules. Do not duplicate business logic in the new UI.
10. **Alternative corpus retrieval for fallback/defer**: when the model returns `fallback` (sense is good but examples are poor) or `defer` (no/consumed examples), search a configured additional corpus for candidate sentences and send them back to the LLM for another decision. This is a future extension, not part of P1c.

## 14. Distribution and GUI roadmap (long-term)

This is a direction record, not the current implementation milestone. The immediate work is the CLI/service foundation; React/Tauri is not started yet.

### 14.1 Target

- Publish the tool on GitHub as an installable, distributable package.
- Keep the Python core extensible; future interfaces must reuse it rather than duplicate rules.
- Long-term GUI: React + Tauri, with Python as a sidecar backend.

### 14.2 Interface architecture

```text
core (rules/models)
  ↓
services (weekly/review/draft/build/verify orchestration)
  ↓
api (versioned request/result/progress models)
  ↓
interfaces
  ├─ CLI (argparse, thin; --json / --jsonl)
  └─ Tauri sidecar (JSONL over stdio; React via Rust)
```

- The CLI remains first-class: headless mode, sidecar fallback, and scripting interface. It does not disappear when the GUI arrives.
- Tauri Rust owns the window, file dialogs, process lifecycle, and event forwarding. React owns presentation. Business rules stay in Python.
- Prefer JSON/JSONL over stdio for the sidecar. A local HTTP API is a later option if streaming/cancellation needs justify it.
- `accepted.json` and `review.json` remain the machine contracts. `schema_version = 1` shipped in `v0.1.0`; P1c raises it to `2` with additive clarity/fallback fields.

### 14.3 Command and entrypoint target

```text
anki-auto weekly        # user-facing; auto remains an alias
anki-auto review
anki-auto draft / accept / build / verify
anki-auto inspect / plan / candidates
anki-auto init / doctor / config
anki-auto gui
```

- Distribution entry: the `anki-auto` console script; `python -m anki_auto` fallback.
- Development entry: `python -m anki_auto` or an activated venv; repository-root launchers are convenience only.
- Stable exit codes: `0` success, `1` hard failure, `2` partial LLM failure, `3` review pending.
- Machine-readable output: `--json` for final results and `--jsonl` for progress/log events; logs go to stderr.

### 14.4 Paths and resources

- Package resources: prompts and quality rules inside the wheel, read with `importlib.resources`; user overrides in the data home take precedence.
- User data home: master, accepted, deferred, runs, out, and config; selected by `ANKI_AUTO_HOME` or `--home`.
- During development the repository root remains the default home, so existing data does not move implicitly. Installed builds use a platform user-data directory.
- Add `init`, `doctor`, and `config` before public release.
- Remove the `PROJECT_ROOT = parents[2]` assumption from installed-runtime code.

### 14.5 Packaging and public repository

- Build wheel/sdist; test in a clean environment; provide `pipx`/`uv tool` install instructions and GitHub Release artifacts.
- Wheel contains code and package resources only; personal `data/`, `matieral/`, `runs/`, `out/`, and `.env` stay private.
- Add license, English README, CI matrix (Windows/Linux/macOS, Python 3.11–3.13), and release smoke tests.
- Optional later: PyPI trusted publishing, standalone binary/sidecar build for Tauri.

### 14.6 Sequence

1. CLI entrypoint and paths/home.
2. Extract services from `cli.py`; add the versioned API/event models.
3. Thin CLI with `--json`/`--jsonl`; split command modules.
4. Packaging, CI, release.
5. Tauri GUI on top of the same services/protocol.

**Current progress (2026-11-29)**: steps 1–4 are implemented and `v0.1.0` is published on GitHub — CLI/home foundation, services, API models, thin `cli/` package, package metadata, MIT license, CI matrix, and the GitHub Release workflow. Step 5 (Tauri GUI) remains future work.

P1c-2 and the A/B semantic judge remain feature work; they do not block this architecture phase.
