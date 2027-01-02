"""Local tkinter review UI.

Presentation only: every decision is applied by ``review.apply_decision`` and
saved through the same review/accepted/deferred files as the terminal CLI.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .config import Settings
from .deferred import load_queue, save_queue
from .models import AcceptedFile, CandidatesFile, DraftsFile, ReviewDecision, ReviewFile
from .review import (
    ReviewError,
    apply_decision,
    pending_items,
    record_decision,
    save_accepted,
    save_review,
)

REASON_HELP = {
    "defer": "模型建议延迟：当前没有可靠例句支撑主卡，不要为了出卡强行使用差例句。",
    "llm_needs_review": "模型主动标记需要人工确认。",
    "primary_needs_review": "主卡被模型标记为需要复核，通常表示义项或例句不确定。",
    "primary_example_missing": "主卡例句 ID 不在候选中，可能是模型输出错误；应改例句或拒绝。",
    "primary_missing": "模型建议 create，但没有给出主卡例句；不能直接批准。",
    "fallback": "模型建议兜底卡：没有合适例句，只保留义项。",
    "fallback_example": "主来源没有可用例句，使用了 Longman 兜底例句；必须确认义项和例句。",
    "example_poor": "主卡例句清晰度不足，可能让学习者难以提取目标词用法。",
    "target_usage_poor": "目标词在例句中的用法不够清晰，难以直接迁移。",
    "not_decoupled": "目标词用法与复杂句式耦合；句子分析难度压过了词汇学习。",
    "no_candidates": "没有可用候选例句；批准通常会进入延迟队列。",
    "supplement_example_missing": "补卡例句 ID 不在候选中，不能直接采用。",
    "supplement_no_suitable_example": "模型想补卡，但找不到合适例句；应放弃补卡、换例句或延迟。",
    "supplement_create": "模型建议补卡：为另一个常见义项建第二张卡；确认补卡义项独立、常见、例句不同。",
    "supplement_needs_review": "模型建议补卡但标记不确定；需要确认补卡是否值得。",
}

RISK_HELP = {
    "possible_proper_noun": "例句可能依赖专有名词；词义可能只在特定名称或语境下成立。",
    "possible_fragment": "例句可能是片段或不完整句，脱离上下文难以理解。",
    "possible_option_fragment": "例句像选择题选项片段，通常不适合作为学习例句。",
    "possible_context_dependency": "例句依赖上下文、指代或前文；单独看难以确定词义。",
    "possible_unbalanced_quote": "例句引号不配对或引文被截断，可能影响理解。",
    "empty_translation": "例句中文翻译为空；需要确认是否可接受或更换例句。",
}


def explain_reason(reason: str) -> str:
    """Return a short human explanation for a review reason code."""
    if reason in REASON_HELP:
        return REASON_HELP[reason]
    if reason.startswith("risk_"):
        flag = reason.removeprefix("risk_")
        return RISK_HELP.get(flag, "例句带有风险标记，需要确认是否适合学习。")
    if reason.startswith("confidence_"):
        level = reason.removeprefix("confidence_")
        if level == "medium":
            return "模型置信度中等；建议核对义项和例句，而不是直接依赖模型。"
        if level == "low":
            return "模型置信度低；应重点核对义项，必要时改句或延迟。"
        return f"模型置信度为 {level}，需要人工确认。"
    if reason.startswith("supplement_"):
        return "补卡相关原因；确认补卡义项是否独立、常见，例句是否与主卡不同。"
    return "需要人工确认的复核原因；请结合义项、例句和上下文判断。"


def _candidate_label(candidate) -> str:
    text = f"{candidate.example_id}  [{candidate.source}]  {candidate.en}"
    return text if len(text) <= 150 else text[:147] + "…"


class ReviewWindow:
    def __init__(
        self,
        root: tk.Tk,
        batch: str,
        review: ReviewFile,
        drafts: DraftsFile,
        candidates: CandidatesFile,
        accepted: AcceptedFile,
        settings: Settings,
        accepted_path: Path,
        *,
        include_done: bool = False,
        deferred_only: bool = False,
        word: str | None = None,
        view_only: bool = False,
    ) -> None:
        self.root = root
        self.batch = batch
        self.review = review
        self.drafts = drafts
        self.candidates = candidates
        self.accepted = accepted
        self.settings = settings
        self.accepted_path = accepted_path
        self.queue = load_queue(settings.deferred_path)
        self.include_done = include_done
        self.deferred_only = deferred_only
        self.word_filter = word
        self.view_only = view_only
        self.items = self._select_items()
        self.current_index = 0
        self.result = 3

        root.title(f"Anki Auto 复核 · {batch}")
        root.geometry("1100x720")
        root.minsize(900, 600)
        root.protocol("WM_DELETE_WINDOW", self.close)

        outer = ttk.Frame(root, padding=10)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(1, weight=1)

        header = ttk.Frame(outer)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.status_var = tk.StringVar()
        ttk.Label(header, textvariable=self.status_var, font=("", 11, "bold")).pack(
            side="left"
        )
        ttk.Button(header, text="复核手册", command=self.show_help).pack(
            side="right", padx=(0, 8)
        )
        ttk.Button(header, text="关闭", command=self.close).pack(side="right")

        left = ttk.Frame(outer)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        ttk.Label(left, text="待复核").pack(anchor="w")
        self.listbox = tk.Listbox(left, width=30, exportselection=False)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        right = ttk.Frame(outer)
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        self.detail = tk.Text(right, wrap="word", state="disabled")
        detail_scroll = ttk.Scrollbar(right, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")

        actions = ttk.Frame(outer)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.action_buttons: list[ttk.Button] = []
        for label, command in (
            ("批准 (a)", self.approve),
            ("仅保留主卡 (p)", self.approve_primary),
            ("改例句/义项 (c)", self.change),
            ("兜底 (f)", self.fallback),
            ("延迟 (d)", self.defer),
            ("跳过 (s)", self.skip),
            ("下一项 (n)", self.next_item),
        ):
            button = ttk.Button(actions, text=label, command=command)
            if self.view_only:
                button.configure(state="disabled")
            button.pack(side="left", padx=(0, 6))
            self.action_buttons.append(button)

        if not self.view_only:
            root.bind("<Key-a>", lambda _event: self.approve())
            root.bind("<Key-p>", lambda _event: self.approve_primary())
            root.bind("<Key-c>", lambda _event: self.change())
            root.bind("<Key-f>", lambda _event: self.fallback())
            root.bind("<Key-d>", lambda _event: self.defer())
            root.bind("<Key-s>", lambda _event: self.skip())
            root.bind("<Key-n>", lambda _event: self.next_item())
            root.bind("<Key-question>", lambda _event: self.show_help())

        self._refresh()

    @property
    def current(self):
        if not self.items:
            return None
        if self.current_index >= len(self.items):
            self.current_index = len(self.items) - 1
        return self.items[self.current_index]

    def _select_items(self):
        if self.word_filter:
            return [
                item
                for item in self.review.items
                if item.word.lower() == self.word_filter.lower()
            ]
        if self.deferred_only:
            return [
                item
                for item in self.review.items
                if item.decision is not None and item.decision.action == "defer"
            ]
        if self.include_done:
            return list(self.review.items)
        return pending_items(self.review)

    def _on_select(self, _event=None) -> None:
        selection = self.listbox.curselection()
        if selection:
            self.current_index = int(selection[0])
            self._show_current()

    def _refresh(self) -> None:
        self.items = self._select_items()
        self.listbox.delete(0, "end")
        for item in self.items:
            self.listbox.insert("end", f"{item.word}  ·  {', '.join(item.reasons)}")
        if self.items:
            self.current_index = min(self.current_index, len(self.items) - 1)
            self.listbox.selection_set(self.current_index)
            label = "只读查看" if self.view_only else "待复核"
            self.status_var.set(
                f"{self.batch} · {label} {len(self.items)} 项"
            )
            self._show_current()
            self.result = 0 if self.view_only else 3
        else:
            self.status_var.set(f"{self.batch} · 复核完成")
            self._set_detail("没有待复核项。")
            self.result = 0

    def _set_detail(self, text: str) -> None:
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def _show_current(self) -> None:
        item = self.current
        if item is None:
            self._set_detail("没有待复核项。")
            return
        draft = item.draft
        primary = draft.primary
        lines = [
            f"单词：{item.word}",
            f"原因：{', '.join(item.reasons)}",
            "",
            "复核说明：",
        ]
        for reason in item.reasons:
            lines.append(f"  - {reason}")
            lines.append(f"    {explain_reason(reason)}")
        lines.extend(
            [
                "",
                f"草稿：{draft.recommendation}",
                f"主卡：{primary.example_id or '(无例句)'}",
                f"义项：{primary.meaning}",
                f"置信度：{primary.confidence}",
                f"清晰度：{primary.example_quality}  decoupled={primary.decoupled}",
                "",
                "Collins 义项：",
            ]
        )
        for sense in item.senses:
            lines.append(f"  {sense.num}. [{sense.pos}] {sense.zh}")
        lines.extend(["", "候选例句："])
        for candidate in item.candidates:
            lines.append(f"  {candidate.example_id}  [{candidate.source}]")
            lines.append(f"    {candidate.en}")
            if candidate.zh:
                lines.append(f"    {candidate.zh}")
        supplement = draft.supplement
        if supplement.action != "none" or supplement.example_id:
            lines.extend(
                [
                    "",
                    f"补卡：{supplement.action}",
                    f"  例句：{supplement.example_id or '(无)'}",
                    f"  义项：{supplement.meaning}",
                ]
            )
        if item.previous:
            lines.extend(["", "历史总表："])
            for record in item.previous:
                lines.append(f"  [{record.batch}] {record.meaning}")
        self._set_detail("\n".join(lines))

    def _apply(self, decision: ReviewDecision) -> None:
        if self.view_only:
            return
        item = self.current
        if item is None:
            return
        decision.decided_at = datetime.now().isoformat(timespec="seconds")
        try:
            _cards, warnings = apply_decision(
                batch=self.batch,
                item=item,
                drafts=self.drafts,
                candidates=self.candidates,
                accepted=self.accepted,
                queue=self.queue,
                decision=decision,
            )
        except ReviewError as exc:
            messagebox.showerror("无法应用", str(exc), parent=self.root)
            return
        record_decision(self.review, item, decision)
        save_review(self.settings.runs_dir(self.batch) / "review.json", self.review)
        save_accepted(self.accepted_path, self.accepted)
        save_queue(self.settings.deferred_path, self.queue)
        if warnings:
            messagebox.showinfo("已保存", "\n".join(warnings), parent=self.root)
        self._refresh()

    def show_help(self) -> None:
        """Open a short review handbook; presentation only."""
        dialog = tk.Toplevel(self.root)
        dialog.title("复核手册")
        dialog.geometry("760x620")
        dialog.transient(self.root)
        frame = ttk.Frame(dialog, padding=10)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, wrap="word", padx=8, pady=8)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        content = [
            "复核手册",
            "",
            "目标：确认这个词的义项是否值得背，以及例句是否能独立支撑这个义项。",
            "",
            "判断顺序：",
            "1. 先看义项：是否是考研/阅读中常见、可迁移的义项；熟词生义只补真正常见的义项。",
            "2. 再看例句：目标词用法是否清晰；句子可以复杂，但词义不能依赖前文、指代或专名。",
            "3. 再看补卡：只有主卡义项确实常见、补卡义项独立时才保留补卡；补卡例句必须与主卡不同。",
            "4. 最后看风险：专有名词、片段、上下文依赖、空翻译等风险，优先换例句或延迟。",
            "",
            "动作：",
            "a 批准：草稿可以直接使用；草稿本身是 defer 时，批准会进入延迟队列。",
            "p 仅保留主卡：批准主卡并丢弃草稿补卡，不生成补卡。",
            "c 改例句/义项：修改主卡例句/义项，也可以选择补卡例句/义项；丢弃补卡请用 p。",
            "f 兜底：没有合适例句，只保留义项，生成兜底卡。",
            "d 延迟：当前没有可靠材料，留到后续批次再试。",
            "s 跳过：这个词不值得出卡，或不是目标词汇。",
            "",
            "补卡方向：",
            "不要在主卡 uncommon_sense=false 时强行创建补卡；补卡必须对应另一个独立、常见的义项。",
            "如果没有合适的补卡例句，宁可丢弃补卡，也不要硬凑。",
            "",
            "常见复核原因：",
        ]
        for reason, explanation in REASON_HELP.items():
            content.append(f"- {reason}：{explanation}")
        content.extend(["", "例句风险标记："])
        for flag, explanation in RISK_HELP.items():
            content.append(f"- risk_{flag}：{explanation}")
        content.extend(
            [
                "",
                "Longman 兜底：",
                "fallback_example 表示主来源没有可用例句，使用了 Longman 双语例句；",
                "必须确认义项和例句，Longman 例句不会自动覆盖 CET/Collins。",
            ]
        )
        text.insert("1.0", "\n".join(content))
        text.configure(state="disabled")
        ttk.Button(frame, text="关闭", command=dialog.destroy).pack(
            side="bottom", pady=(8, 0)
        )

    def approve(self) -> None:
        if self.current is not None:
            self._apply(ReviewDecision(action="approve"))

    def approve_primary(self) -> None:
        if self.current is not None:
            self._apply(ReviewDecision(action="approve_primary"))

    def change(self) -> None:
        item = self.current
        if item is None:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"改例句/义项 · {item.word}")
        dialog.geometry("900x760")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=10)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="主卡例句").pack(anchor="w")
        listbox = tk.Listbox(frame, height=8, width=110, exportselection=False)
        for candidate in item.candidates:
            listbox.insert("end", _candidate_label(candidate))
        listbox.pack(fill="both", expand=True)
        default_id = item.draft.primary.example_id
        for index, candidate in enumerate(item.candidates):
            if candidate.example_id == default_id:
                listbox.selection_set(index)
                listbox.see(index)
                break
        ttk.Label(frame, text="主卡义项").pack(anchor="w", pady=(8, 0))
        meaning_var = tk.StringVar(value=item.draft.primary.meaning)
        ttk.Entry(frame, textvariable=meaning_var, width=80).pack(fill="x")

        ttk.Label(
            frame,
            text="补卡例句（留空表示不修改/不新增补卡；丢弃补卡请用“仅保留主卡 (p)”）",
        ).pack(anchor="w", pady=(8, 0))
        supp_listbox = tk.Listbox(frame, height=6, width=110, exportselection=False)
        for candidate in item.candidates:
            supp_listbox.insert("end", _candidate_label(candidate))
        supp_listbox.pack(fill="both", expand=True)
        default_supp_id = item.draft.supplement.example_id
        for index, candidate in enumerate(item.candidates):
            if candidate.example_id == default_supp_id:
                supp_listbox.selection_set(index)
                supp_listbox.see(index)
                break
        ttk.Label(frame, text="补卡义项").pack(anchor="w", pady=(8, 0))
        supp_meaning_var = tk.StringVar(value=item.draft.supplement.meaning or "")
        ttk.Entry(frame, textvariable=supp_meaning_var, width=80).pack(fill="x")

        def confirm() -> None:
            selection = listbox.curselection()
            if not selection:
                messagebox.showerror("缺少例句", "请选择主卡例句", parent=dialog)
                return
            meaning = meaning_var.get().strip()
            if not meaning:
                messagebox.showerror("缺少义项", "请填写主卡义项", parent=dialog)
                return
            candidate = item.candidates[int(selection[0])]
            supp_selection = supp_listbox.curselection()
            supp_candidate = (
                item.candidates[int(supp_selection[0])]
                if supp_selection
                else None
            )
            supp_id = supp_candidate.example_id if supp_candidate else None
            supp_meaning = supp_meaning_var.get().strip()
            if bool(supp_id) != bool(supp_meaning):
                messagebox.showerror(
                    "补卡不完整",
                    "补卡例句和补卡义项必须同时填写，或都留空",
                    parent=dialog,
                )
                return
            if supp_id and supp_id == candidate.example_id:
                messagebox.showerror(
                    "补卡例句冲突",
                    "补卡例句不能与主卡例句相同",
                    parent=dialog,
                )
                return
            dialog.destroy()
            self._apply(
                ReviewDecision(
                    action="change",
                    primary_example_id=candidate.example_id,
                    primary_meaning=meaning,
                    supplement_example_id=supp_id,
                    supplement_meaning=supp_meaning or None,
                    drop_supplement=False,
                )
            )

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="确定", command=confirm).pack(side="left")
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(
            side="left", padx=(6, 0)
        )

    def fallback(self) -> None:
        item = self.current
        if item is None:
            return
        meaning = simpledialog.askstring(
            "兜底义项",
            "主卡义项",
            initialvalue=item.draft.primary.meaning,
            parent=self.root,
        )
        if meaning is None:
            return
        if not meaning.strip():
            messagebox.showerror("缺少义项", "兜底必须填写义项", parent=self.root)
            return
        self._apply(
            ReviewDecision(action="fallback", primary_meaning=meaning.strip())
        )

    def _comment(self, title: str) -> str | None:
        return simpledialog.askstring(title, "备注（可留空）", parent=self.root)

    def defer(self) -> None:
        if self.current is None:
            return
        comment = self._comment("延迟")
        if comment is None:
            return
        self._apply(ReviewDecision(action="defer", comment=comment))

    def skip(self) -> None:
        if self.current is None:
            return
        comment = self._comment("跳过")
        if comment is None:
            return
        self._apply(ReviewDecision(action="skip", comment=comment))

    def next_item(self) -> None:
        if not self.items:
            return
        self.current_index = (self.current_index + 1) % len(self.items)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(self.current_index)
        self._show_current()

    def close(self) -> None:
        self.result = 0 if self.view_only or not pending_items(self.review) else 3
        self.root.destroy()


def run_review_gui(
    batch: str,
    review: ReviewFile,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    accepted: AcceptedFile,
    settings: Settings,
    *,
    accepted_path: Path | None = None,
    include_done: bool = False,
    deferred_only: bool = False,
    word: str | None = None,
    view_only: bool = False,
) -> int:
    root = tk.Tk()
    window = ReviewWindow(
        root,
        batch,
        review,
        drafts,
        candidates,
        accepted,
        settings,
        accepted_path or settings.accepted_path(batch),
        include_done=include_done,
        deferred_only=deferred_only,
        word=word,
        view_only=view_only,
    )
    root.mainloop()
    return window.result
