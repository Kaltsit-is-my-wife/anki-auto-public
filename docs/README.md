# Documentation Index

This is the single entry point for project documentation. Every document under `docs/` must be listed here, and every new document must be registered here before it is considered complete.

## Reading order

1. `key/001-issues-and-fixes.md` — every issue, root cause, fix, and evidence. Read before any card-production task.
2. `key/002-public-private-collaboration.md` — public repository, private data home, and legacy repository boundaries; runtime `--home` resolution; data, secret, and Git rules.
3. `key/003-skill-installation-and-management.md` — when to find/install a skill, how to audit it, global vs project installation, and local skill hygiene.
4. `specs/workflow-llm-handbook-v0-1.md` — engineering rules: pipeline, data contracts, LLM boundaries, prompts, validation, architecture, milestones.
5. `specs/project-plan-v0-1.md` — project roadmap and the LLM division of labor for P1.
6. `specs/asset-inventory-2026-11-28.md` — historical asset inventory, migration order, historical defects.
7. `specs/local-dictionary-corpus-integration-v0-1.md` — local dictionary corpus plan (Collins/Longman MDX + Eudic `.eudic`); M0–M4 complete (corpus, lookup, notebook, export/merge).
8. `decisions.md` — design decisions not covered by the specs.

## Index

| Path | Type | Status | Purpose |
|---|---|---|---|
| `key/001-issues-and-fixes.md` | Key document (001) | Living | All known issues and their fixes, before and after repository creation |
| `key/002-public-private-collaboration.md` | Key document (002) | Active | Public repository, private data home, and legacy repository boundaries, runtime path resolution, and data/secret/Git rules |
| `key/003-skill-installation-and-management.md` | Key document (003) | Active | Skill discovery, evaluation, installation, audit gates, global vs project scope, and cleanup |
| `specs/workflow-llm-handbook-v0-1.md` | Specification | Active | Engineering implementation rules for the LLM-assisted pipeline |
| `specs/project-plan-v0-1.md` | Specification (plan) | Draft | Roadmap, LLM responsibilities, P1 evaluation and acceptance |
| `specs/asset-inventory-2026-11-28.md` | Specification (snapshot) | Active | Asset inventory and migration checklist as of 2026-11-28 |
| `specs/local-dictionary-corpus-integration-v0-1.md` | Specification (plan) | Draft | Local dictionary corpus, lookup, notebook, and export/merge management (Collins/Longman MDX + Eudic `.eudic`); M0–M4 complete |
| `decisions.md` | Decision log | Living | Decisions, rationale, and status; append-only |
| `archive/README.md` | Archive notice | Active | Policy for superseded documents |

## Documentation management rules

1. **Documents only.** `docs/` contains documentation only. Never put `runs/`, `out/` artifacts, temporary notes, personal CSVs, images, or attachments here.
2. **Four categories.** Every document belongs to exactly one of: `key/` (numbered key documents), `specs/` (business specifications), `decisions.md` (decision log), or `archive/` (superseded documents). The `docs/` root contains only `README.md`, `decisions.md`, and these three directories.
3. **Key documents.** Names follow `NNN-title.md` and live in `key/`. Numbers are sequential and never reused or skipped. Key documents are read and referenced first. **Create a numbered document only when the project owner explicitly requests it**; otherwise suggest one and wait for approval.
4. **Specifications.** One domain per document. The filename carries the version. When a new version takes effect, the old version moves to `archive/`; two documents must never both claim to be the current version.
5. **Decision log.** `decisions.md` is append-only. Each entry records the date, decision, rationale, and status. It records *why*, not a copy of the specification text.
6. **Single index.** This README is the only index. A document that is not listed here is treated as not existing.
7. **Naming.** File names and directory names must be English and hyphen-separated (kebab-case): lowercase ASCII letters, digits, and `-` only. Do not use underscores, spaces, or Chinese characters in names. Content language is unrestricted.
8. **Document header.** Every document states `Status` (`active`, `draft`, or `superseded`), `Owner`, `Last reviewed`, and `Supersedes` when applicable.
9. **No duplicated content.** Link to the source document instead of copying it. A rule must have exactly one authoritative home.
10. **Archive, do not delete.** Superseded documents move to `archive/` with a top banner (`Status: superseded`, `Superseded by: <path>`). Git history is the final record; do not keep duplicate copies in `docs/`.
11. **Milestone review.** At every milestone (P0, P1, P2, ...), verify the index, archive stale documents, and check that numbering is continuous.
12. **Rule changes.** To change a business rule: record the decision in `decisions.md`, update the specification, then change the code. Do not reverse this order.
13. **Batch artifacts stay out.** Per-batch outputs belong in `runs/` and `out/`. Only durable knowledge goes into `docs/`.
