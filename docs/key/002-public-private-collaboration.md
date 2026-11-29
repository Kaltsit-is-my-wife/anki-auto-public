# 002 · Public Repository and Private Data Home Collaboration

> Document ID: 002
> Document type: Key document (numbered document)
> Started: 2026-11-29
> Status: active
> Owner: project owner
> Last reviewed: 2026-11-29
> Supersedes: `AGENTS.md` (root repository handoff note; removed 2026-11-29)
> Scope: Roles of the public code repository, the private data home, and the legacy repository; runtime path resolution; data, secret, and Git boundaries.
> Reading note: Read this before running a real batch, changing path resolution, packaging, or publishing.

## 1. Purpose

This document is the authoritative record of how public code and private data
are kept apart and how they cooperate at runtime. It replaces the
repository-roles section of the former root `AGENTS.md`.

It does not redefine business rules. Business rules remain in
`docs/specs/workflow-llm-handbook-v0-1.md`; the reasons behind the separation
remain in `docs/decisions.md`.

## 2. Three locations, two Git repositories

Project shorthand often says "two repositories". Precisely:

- Only `anki-auto-public` and the legacy `anki-auto` are Git repositories.
- `anki-auto-private` is a plain data home. It has no `.git` directory and must
  not be initialized or pushed as a public repository.

| Location | Role | Git repository? | Public? | Contents |
|---|---|---|---|---|
| `anki-auto-public` (this repository) | The only code repository | Yes | Yes | `src/`, `tests/`, `docs/`, packaging metadata, CI/release workflows, `data/quality/`, `data/README.md` |
| `anki-auto-private` | Personal data home | No | No | `data/master/`, `data/accepted/`, `data/deferred/`, `data/reference/`, `data/raw/`, `matieral/`, `runs/`, `out/`, `notebook/`, `.env` |
| `anki-auto` (legacy) | Old repository with historical data | Yes | No | Old history containing personal data; never push to a public remote |

## 3. What lives where

| Artifact | Location | Tracked by Git? |
|---|---|---|
| Source code, tests, documentation, prompts | `anki-auto-public` | Yes |
| Public quality rules (`skip_examples.json`) | `src/anki_auto/resources/quality/` (packaged) and `data/quality/` (public copy) | Yes |
| Master table | `anki-auto-private/data/master/master.csv` | No |
| Accepted cards (`accepted.json`, source of truth) | `anki-auto-private/data/accepted/{batch}/` | No |
| Deferred queue | `anki-auto-private/data/deferred/deferred.json` | No |
| Reference sets and review artifacts | `anki-auto-private/data/reference/` | No |
| Raw CSV exports and input snapshots | `anki-auto-private/data/raw/` | No |
| Drafts, `review.json`, reports, LLM cache | `anki-auto-private/runs/{batch}/` | No |
| Anki txt output | `anki-auto-private/out/{batch}/` | No |
| Deferred word notebook | `anki-auto-private/notebook/notebook.json` | No |
| Secrets and per-home configuration | `anki-auto-private/.env` | No |

The public `data/` directory contains only `README.md` and `quality/`. It must
never contain master, accepted, reference, raw, run, or output artifacts.

## 4. Runtime collaboration

There is one code base and one data home per run. The code is loaded from the
public repository; every personal path is rebased onto the selected home.

```text
public repository (code)                 private home (data)
├─ src/anki_auto/          ──runs──▶     ├─ data/master/master.csv
├─ data/quality/           (read-only)   ├─ data/accepted/{batch}/
├─ tests/                                ├─ data/deferred/deferred.json
└─ .venv/                                ├─ data/raw/{batch}/input/
                                         ├─ data/reference/
                                         ├─ runs/{batch}/
                                         ├─ out/{batch}/
                                         ├─ notebook/notebook.json
                                         └─ .env
```

### 4.1 Home resolution order

`resolve_home()` in `src/anki_auto/config.py` selects the home in this order:

1. explicit `--home DIR`;
2. the `ANKI_AUTO_HOME` environment variable;
3. the repository root, but only when running from a source checkout;
4. the platform user-data directory for an installed build.

`--home` applies to one command. `ANKI_AUTO_HOME` applies to the current shell or
process environment. Every command in a batch must use the same home; a command
that omits it falls back to the source-checkout root or the installed user-data
directory and will not see the private master/accepted files.

### 4.2 What the home controls

`Settings.for_home()` in `src/anki_auto/config.py` rebases these paths onto the
home:

- `master_path`
- `accepted_root`
- `deferred_path`
- `raw_root`
- `runs_root`
- `out_root`

These remain tied to the public repository or package:

- `project_root`: used for the Git commit recorded in reports. Public quality
  rules are read from the packaged resource, with an optional
  `{home}/data/quality/` override;
- `prompts_root`: packaged prompt resources under
  `src/anki_auto/resources/prompts/`.

### 4.3 Secret loading

In a source checkout, `config.py` loads `PROJECT_ROOT/.env` at import time.
`Settings.for_home()` then loads `{home}/.env` with `override=False`.

Recommended setup:

- keep the API key only in `anki-auto-private/.env`;
- do not keep a second `.env` in the public repository root, because values
  loaded earlier are not overwritten;
- `.env.example` in the public repository contains placeholders only.

### 4.4 A weekly run

```bash
cd "D:/01_Projects/me/anki-auto-public"

.venv/Scripts/python.exe -m anki_auto \
  --home "D:/01_Projects/me/anki-auto-private" \
  weekly --cet "四六级.csv" --collins "科林斯.csv"
```

The run:

1. loads code from the public repository;
2. copies the two CSVs into `private/data/raw/{batch}/input/`;
3. writes intermediate artifacts to `private/runs/{batch}/`;
4. writes `accepted.json` to `private/data/accepted/{batch}/`;
5. writes the Anki txt to `private/out/{batch}/`;
6. merges the batch into `private/data/master/master.csv`;
7. leaves the public repository unchanged except for explicit code changes.

Review uses the same home:

```bash
.venv/Scripts/python.exe -m anki_auto \
  --home "D:/01_Projects/me/anki-auto-private" \
  review --batch 2026-11-28
```

## 5. Hard rules

1. **Code changes belong only in the public repository.** Do not develop code in
   the private home or the legacy repository.
2. **Personal data belongs only in the private home.** Never copy
   `data/master`, `data/accepted`, `data/deferred`, `data/reference`, `data/raw`,
   `matieral`, `runs`, `out`, or `.env` into the public repository.
3. **Real batches always use a home.** Pass `--home` or set `ANKI_AUTO_HOME`;
   never run a real batch against the public repository root by accident.
4. **Secrets stay in `.env`.** Never commit secrets. `.env.example` contains
   placeholders only. The recommended location is
   `anki-auto-private/.env`.
5. **Never push the legacy repository.** Its history contains personal data. A
   public release must use a fresh repository or a rewritten history; that
   operation belongs to the project owner.
6. **Never publish from the private home.** Build and publish only from the
   public repository. Wheels and sdists contain code and package resources only.
7. **Treat private historical assets as read-only.** Do not edit
   `anki-auto-private/matieral/` or `anki-auto-private/data/raw/` in place.
8. **Keep public data minimal.** Only `data/quality/` is public data.
9. **`accepted.json` remains the source of truth.** The Anki txt and master delta
   are derived artifacts. Do not reverse-engineer decisions from the txt.
10. **Preserve the review gate and provenance.** Pending review blocks `build`.
    Never label AI-authored data as `human` or `manual`.
11. **Keep the ignore rules effective.** `.gitignore` must exclude personal data,
    `runs/`, `out/`, `matieral/`, and `.env`.

## 6. Git collaboration

- **Public repository:** code, tests, and documentation are committed here. The
  project owner performs commits and pushes; agents do not run `git commit` or
  `git push` unless explicitly asked.
- **Private home:** it is not a Git repository. Back it up separately; per-batch
  and weekly asset backup is a planned P3 item.
- **Legacy repository:** keep it local. Do not add a public remote. Do not copy
  its history into the public repository.
- If the private home is ever made a Git repository for backup, it must never
  gain a public remote, and its history must never be merged into the public
  repository.

## 7. Operating rules for agents and contributors

- Reply to the project owner in Chinese; keep new repository documentation and
  code identifiers in English.
- Do not create numbered key documents unless the owner explicitly requests one.
- Do not change business rules under `docs/` without confirmation; record the
  decision in `docs/decisions.md`.
- Run `pytest` and `ruff check src tests` after code changes.
- Preserve the review gate and the `accepted.json` source-of-truth boundary.
- Use `anki-auto`, `anki_auto`, and **AA**; do not reintroduce `vocab-cards` or
  `vocab_cards`.
- Confirm before deleting or overwriting assets, especially private historical
  material.

## 8. Verification checklist

Before running a real batch or publishing:

1. `anki-auto --home <private-home> doctor` reports the expected home, master,
   and prompts.
2. `git status` in the public repository shows no personal data.
3. `git check-ignore` confirms that personal data paths and `.env` are ignored.
4. The wheel/sdist contains only code and package resources.
5. CI passes on the public repository.
6. The private home is backed up separately.

## 9. Related documents

- `docs/key/001-issues-and-fixes.md` — historical issues and fixed defenses.
- `docs/specs/workflow-llm-handbook-v0-1.md` — authoritative business rules.
- `docs/specs/project-plan-v0-1.md` — roadmap, packaging, and GUI direction.
- `docs/decisions.md` — why the separation exists and what was moved.
- `CLAUDE.md` — project navigation and engineering conventions.
- `data/README.md` — public data policy.
