"""批次计划与候选生成（规则手册 §5、§6）。"""

from __future__ import annotations

import json
from importlib.resources.abc import Traversable
from pathlib import Path

from .dedup import grouped_by_word, master_front_owners
from .examples import collect_candidates, front_key
from .models import (
    CandidateExample,
    CandidatesFile,
    DeferredQueue,
    ExcludedExample,
    MasterRecord,
    Plan,
    WordCandidates,
    WordPlan,
    WordRecord,
)


def load_skip_rules(source: Path | Traversable) -> list[dict[str, str]]:
    if not source.is_file():
        return []
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise TypeError(f"跳过规则应为列表：{source}")
    return data


def build_plan(
    records: list[WordRecord],
    master_records: list[MasterRecord],
    batch: str,
    *,
    limit: int = 240,
    deferred_queue: DeferredQueue | None = None,
) -> Plan:
    processed = grouped_by_word(master_records)
    new_words: list[str] = []
    processed_words: list[str] = []
    word_plans: list[WordPlan] = []
    deferred_revisits: list[str] = []

    open_deferred = {
        entry.word.strip().lower(): entry
        for entry in (deferred_queue.words if deferred_queue else [])
        if entry.status == "open"
    }

    for record in records:
        key = record.word.strip().lower()
        previous = processed.get(key)
        if previous:
            processed_words.append(record.word)
            previous_batches = ", ".join(dict.fromkeys(item.batch for item in previous))
            previous_fronts = {
                front_key(item.front_en, limit) for item in previous if item.front_en.strip()
            }
            fresh = [
                example
                for example in record.examples
                if example.en.strip() and front_key(example.en, limit) not in previous_fronts
            ]
            note = f"已处理于：{previous_batches or '未知批次'}"
            if fresh:
                note += f"；存在 {len(fresh)} 条新语境候选，默认跳过，如需补卡请人工指定"
            word_plans.append(
                WordPlan(
                    word=record.word,
                    status="processed",
                    recommendation="skip",
                    previous=previous,
                    note=note,
                )
            )
        else:
            new_words.append(record.word)
            entry = open_deferred.get(key)
            note = ""
            if entry is not None:
                note = f"延迟队列中（自 {entry.deferred_from}），本批重试"
                deferred_revisits.append(record.word)
            word_plans.append(
                WordPlan(
                    word=record.word,
                    status="new",
                    recommendation="process",
                    note=note,
                )
            )

    current_keys = {record.word.strip().lower() for record in records}
    deferred_waiting = [
        entry.word for key, entry in open_deferred.items() if key not in current_keys
    ]

    warnings: list[str] = []
    if not new_words:
        warnings.append("本批次没有新词，全部命中总表")
    if deferred_revisits:
        warnings.append(f"本批重试延迟词：{', '.join(deferred_revisits)}")
    if deferred_waiting:
        warnings.append(
            f"延迟队列中还有 {len(deferred_waiting)} 个词未出现在本批次："
            f"{', '.join(deferred_waiting)}"
        )

    return Plan(
        batch=batch,
        input_words=len(records),
        new_words=new_words,
        processed_words=processed_words,
        words=word_plans,
        deferred_revisits=deferred_revisits,
        deferred_waiting=deferred_waiting,
        warnings=warnings,
    )


def _excluded_from_candidate(
    example: CandidateExample,
    reason: str,
    *,
    owner_word: str | None = None,
    owner_batch: str | None = None,
) -> ExcludedExample:
    return ExcludedExample(
        example_id=example.example_id,
        source=example.source,
        en=example.en,
        zh=example.zh,
        reason=reason,
        owner_word=owner_word,
        owner_batch=owner_batch,
    )


def build_candidates(
    records: list[WordRecord],
    plan: Plan,
    master_records: list[MasterRecord],
    skip_rules: list[dict[str, str]],
    *,
    limit: int | None = 5,
    max_chars: int = 240,
) -> CandidatesFile:
    new_word_keys = {word.strip().lower() for word in plan.new_words}
    used_front_owners = master_front_owners(master_records, max_chars)
    rules_by_word: dict[str, list[tuple[str, str]]] = {}
    for rule in skip_rules:
        word = (rule.get("word") or "").strip().lower()
        contains = (rule.get("contains") or "").strip()
        reason = (rule.get("reason") or "").strip()
        if word and contains:
            rules_by_word.setdefault(word, []).append((contains, reason))

    selected_records = [
        record for record in records if record.word.strip().lower() in new_word_keys
    ]

    # Phase 1: collect the full passable pool per word (no limit yet).
    pools: list[list[CandidateExample]] = []
    hard_excluded: list[list[ExcludedExample]] = []
    for record in selected_records:
        pool, dropped = collect_candidates(
            record.word,
            record.examples,
            limit=None,
            max_chars=max_chars,
            skip_rules=rules_by_word.get(record.word.strip().lower(), []),
            used_front_owners=used_front_owners,
        )
        pools.append(pool)
        hard_excluded.append(dropped)

    # Phase 2: allocate examples shared by multiple words.
    # The word with the fewest exclusive examples goes first; non-needy words
    # (enough exclusive examples) never claim shared examples.
    fronts = [[front_key(candidate.en, max_chars) for candidate in pool] for pool in pools]
    users: dict[str, list[int]] = {}
    for index, keys in enumerate(fronts):
        for key in set(keys):
            users.setdefault(key, []).append(index)

    exclusive_counts = [
        sum(1 for key in keys if len(users[key]) == 1) for keys in fronts
    ]
    order = sorted(
        range(len(pools)),
        key=lambda index: (exclusive_counts[index], len(pools[index]), index),
    )

    assigned: dict[str, int] = {}
    selected_lists: list[list[CandidateExample]] = [[] for _ in pools]
    extra_excluded: list[list[ExcludedExample]] = [[] for _ in pools]

    for index in order:
        for example, key in zip(pools[index], fronts[index]):
            shared = len(users[key]) > 1
            if (
                shared
                and limit is not None
                and exclusive_counts[index] >= limit
            ):
                extra_excluded[index].append(
                    _excluded_from_candidate(example, "shared_not_needed")
                )
                continue

            if limit is not None and len(selected_lists[index]) >= limit:
                extra_excluded[index].append(
                    _excluded_from_candidate(example, "over_limit")
                )
                continue

            if not shared:
                selected_lists[index].append(example)
                continue

            owner = assigned.get(key)
            if owner is None:
                assigned[key] = index
                selected_lists[index].append(example)
            else:
                extra_excluded[index].append(
                    _excluded_from_candidate(
                        example,
                        "allocated_to_other_word",
                        owner_word=selected_records[owner].word,
                        owner_batch=plan.batch,
                    )
                )

    # Phase 3: only words left without a usable CET example may use the
    # fallback dictionary. Longman examples never override primary material.
    fallback_indices = [
        index
        for index, record in enumerate(selected_records)
        if not selected_lists[index] and record.fallback_examples
    ]
    fallback_added: set[int] = set()
    fallback_sources: dict[int, str] = {}
    if fallback_indices:
        fallback_owners = dict(used_front_owners)
        for index, record in enumerate(selected_records):
            for candidate in selected_lists[index]:
                fallback_owners.setdefault(
                    front_key(candidate.en, max_chars),
                    MasterRecord(
                        word=record.word,
                        batch=plan.batch,
                        type="primary",
                    ),
                )

        fallback_pools: dict[int, list[CandidateExample]] = {}
        for index in fallback_indices:
            record = selected_records[index]
            pool, dropped = collect_candidates(
                record.word,
                record.fallback_examples,
                limit=None,
                max_chars=max_chars,
                skip_rules=rules_by_word.get(record.word.strip().lower(), []),
                used_front_owners=fallback_owners,
            )
            fallback_pools[index] = pool
            hard_excluded[index].extend(dropped)

        fallback_fronts = {
            index: [front_key(candidate.en, max_chars) for candidate in pool]
            for index, pool in fallback_pools.items()
        }
        fallback_users: dict[str, list[int]] = {}
        for index, keys in fallback_fronts.items():
            for key in set(keys):
                fallback_users.setdefault(key, []).append(index)
        fallback_exclusive = {
            index: sum(1 for key in keys if len(fallback_users[key]) == 1)
            for index, keys in fallback_fronts.items()
        }
        fallback_order = sorted(
            fallback_indices,
            key=lambda index: (
                fallback_exclusive[index],
                len(fallback_pools[index]),
                index,
            ),
        )
        fallback_assigned: dict[str, int] = {}
        for index in fallback_order:
            for example, key in zip(
                fallback_pools[index], fallback_fronts[index]
            ):
                shared = len(fallback_users[key]) > 1
                if (
                    shared
                    and limit is not None
                    and fallback_exclusive[index] >= limit
                ):
                    extra_excluded[index].append(
                        _excluded_from_candidate(example, "shared_not_needed")
                    )
                    continue
                if limit is not None and len(selected_lists[index]) >= limit:
                    extra_excluded[index].append(
                        _excluded_from_candidate(example, "over_limit")
                    )
                    continue
                if not shared:
                    selected_lists[index].append(example)
                    fallback_added.add(index)
                    fallback_sources.setdefault(index, example.source)
                    continue
                owner = fallback_assigned.get(key)
                if owner is None:
                    fallback_assigned[key] = index
                    selected_lists[index].append(example)
                    fallback_added.add(index)
                    fallback_sources.setdefault(index, example.source)
                else:
                    extra_excluded[index].append(
                        _excluded_from_candidate(
                            example,
                            "allocated_to_other_word",
                            owner_word=selected_records[owner].word,
                            owner_batch=plan.batch,
                        )
                    )

    word_candidates: list[WordCandidates] = []
    warnings: list[str] = []

    for index, record in enumerate(selected_records):
        candidates = selected_lists[index]
        excluded = hard_excluded[index] + extra_excluded[index]
        notes: list[str] = []
        allocated_out = sum(
            1 for item in excluded if item.reason == "allocated_to_other_word"
        )
        if allocated_out:
            notes.append(f"allocated_out:{allocated_out}")
        if index in fallback_added:
            notes.append("fallback_used")
        if not candidates:
            notes.append("no_candidate")
            if allocated_out:
                warnings.append(f"{record.word}: 候选全部被其他词占用")
            else:
                warnings.append(f"{record.word}: 没有可用候选例句")
        word_candidates.append(
            WordCandidates(
                word=record.word,
                senses=record.collins_senses,
                candidates=candidates,
                excluded=excluded,
                notes=notes,
                fallback_used=index in fallback_added,
                fallback_source=fallback_sources.get(index, ""),
            )
        )

    return CandidatesFile(batch=plan.batch, words=word_candidates, warnings=warnings)
