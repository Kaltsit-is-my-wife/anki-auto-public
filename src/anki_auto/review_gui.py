"""Local tkinter review UI.

Presentation only: every decision is applied by ``review.apply_decision`` and
saved through the same review/accepted/deferred files as the terminal CLI.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from . import desktop_style as ui
from .config import Settings
from .deferred import load_queue, save_queue
from .models import (
    AcceptedFile,
    CandidateExample,
    CandidatesFile,
    DraftsFile,
    ReviewDecision,
    ReviewFile,
    ReviewItem,
)
from .review import (
    ReviewError,
    apply_decision,
    pending_items,
    record_decision,
    save_accepted,
    save_review,
)
from .wordforms import find_highlight

_REVIEW_REASONS = {
    "defer": "草稿建议延后",
    "llm_needs_review": "模型建议复查",
    "primary_needs_review": "主卡需要确认",
    "confidence_medium": "模型把握一般",
    "confidence_low": "模型把握较低",
    "primary_example_missing": "选中的例句不可用",
    "primary_missing": "主卡缺少例句",
    "supplement_create": "核对补充卡片",
    "supplement_needs_review": "补充卡片需要确认",
    "supplement_no_suitable_example": "补卡缺少合适例句",
    "supplement_example_missing": "补卡例句不可用",
    "fallback": "草稿仅保留词义",
    "example_poor": "例句质量需要核对",
    "target_usage_poor": "例句中的词义不明确",
    "not_decoupled": "例句需要上下文才能理解",
    "fallback_example": "使用了备用词典的例句",
    "no_candidates": "没有可选例句",
}


def _candidate_label(candidate: CandidateExample) -> str:
    text = f"{candidate.source}  ·  {candidate.en}"
    return text if len(text) <= 150 else text[:147] + "…"


class ReviewWindow:
    def __init__(
        self,
        root: tk.Tk | tk.Toplevel,
        batch: str,
        review: ReviewFile,
        drafts: DraftsFile,
        candidates: CandidatesFile,
        accepted: AcceptedFile,
        settings: Settings,
        accepted_path: Path,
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
        self.items = pending_items(review)
        self.current_index = 0
        self.result = 3

        root.title(f"Anki Auto · 审核草稿 · {batch}")
        root.geometry("1120x740")
        root.minsize(910, 600)
        root.configure(background=ui.BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)

        family = ui.configure(root)
        self.family = family
        self.status_var = tk.StringVar(master=root)
        self.word_var = tk.StringVar(master=root)
        self.reason_var = tk.StringVar(master=root)
        header = ui.header(root, family, "审核草稿", f"制卡批次  {batch}")
        ttk.Button(
            header, text="关闭", command=self.close, style="Anki.Header.TButton",
        ).pack(side="right", padx=24)
        ui.label(header, family, textvariable=self.status_var, color=ui.ON_NAVY).pack(
            side="right", padx=(12, 0),
        )

        body = tk.Frame(root, background=ui.BACKGROUND)
        body.pack(fill="both", expand=True, padx=22, pady=(18, 12))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        queue_panel = ui.panel(body)
        queue_panel.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        left = tk.Frame(queue_panel, background=ui.PAPER)
        left.pack(fill="both", expand=True, padx=13, pady=13)
        ui.label(left, family, "待审核词条", size=13, bold=True).pack(anchor="w", pady=(0, 12))

        queue_list = tk.Frame(left, background=ui.WASH)
        queue_list.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            queue_list, width=19, exportselection=False, selectmode="browse", activestyle="none",
            background=ui.WASH, foreground=ui.INK, font=(family, 12), borderwidth=0,
            highlightthickness=1, highlightbackground=ui.WASH, highlightcolor=ui.ACCENT,
            selectbackground=ui.ACCENT_WASH, selectforeground=ui.ACCENT,
        )
        queue_scroll = ttk.Scrollbar(
            queue_list, orient="vertical", command=self.listbox.yview,
            style="Anki.Vertical.TScrollbar",
        )
        self.listbox.configure(yscrollcommand=queue_scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        queue_scroll.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        detail_panel = ui.panel(body)
        detail_panel.grid(row=0, column=1, sticky="nsew")
        right = tk.Frame(detail_panel, background=ui.PAPER)
        right.pack(fill="both", expand=True, padx=18, pady=15)
        ui.label(right, family, textvariable=self.word_var, size=23, bold=True).pack(anchor="w")
        reason = ui.label(right, family, textvariable=self.reason_var, color=ui.CAUTION)
        reason.pack(fill="x", pady=(2, 12))
        right.bind("<Configure>", lambda event: reason.configure(wraplength=max(1, event.width)))

        cards = tk.Frame(right, background=ui.PAPER)
        cards.pack(fill="x", pady=(0, 12))
        cards.columnconfigure(0, weight=6, uniform="card")
        cards.columnconfigure(1, weight=4, uniform="card")
        self.front = self._card_face(cards, family, "卡片正面  ·  例句", 0)
        self.front.tag_configure("target", foreground=ui.ACCENT, font=(family, 12, "bold"))
        self.back = self._card_face(cards, family, "卡片背面  ·  词义", 1)

        reference = tk.Frame(right, background=ui.PAPER)
        reference.pack(fill="both", expand=True)
        self.detail = tk.Text(
            reference, height=5, wrap="word", state="disabled", background=ui.PAPER,
            foreground=ui.INK, font=(family, 10), relief="flat", highlightthickness=0,
            padx=1, pady=2, spacing3=4,
        )
        self.detail.tag_configure("section", font=(family, 11, "bold"), spacing1=8)
        self.detail.tag_configure("meta", foreground=ui.MUTED, font=(family, 9))
        detail_scroll = ttk.Scrollbar(
            reference, orient="vertical", command=self.detail.yview,
            style="Anki.Vertical.TScrollbar",
        )
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side="left", fill="both", expand=True)
        detail_scroll.pack(side="right", fill="y")

        actions = tk.Frame(root, background=ui.BACKGROUND)
        actions.pack(fill="x", padx=22, pady=(0, 16))
        self.action_buttons = []
        for key, title, command in (
            ("a", "批准 (a)", self.approve),
            ("c", "改例句/义项 (c)", self.change),
            ("f", "仅保留词义 (f)", self.fallback),
            ("d", "延后 (d)", self.defer),
            ("s", "跳过 (s)", self.skip),
            ("n", "下一项 (n)", self.next_item),
        ):
            button = ttk.Button(
                actions, text=title, command=command,
                style="Anki.Primary.TButton" if key == "a" else "Anki.Quiet.TButton",
            )
            if key == "n":
                button.pack(side="right")
            else:
                button.pack(side="left", padx=(0, 7))
            self.action_buttons.append(button)
            root.bind(f"<Key-{key}>", lambda _event, action=button: action.invoke())

        self._refresh()

    def _card_face(self, cards: tk.Frame, family: str, title: str, column: int) -> tk.Text:
        face = tk.Frame(cards, background=ui.ACCENT_WASH if column == 0 else ui.WASH)
        face.grid(row=0, column=column, sticky="nsew", padx=(0, 8) if column == 0 else (0, 0))
        ui.label(face, family, title, color=ui.MUTED, size=9, bold=True).pack(
            fill="x", padx=12, pady=(9, 5),
        )
        text = tk.Text(
            face, height=3, width=1, wrap="word", state="disabled", background=face.cget("background"),
            foreground=ui.INK, font=(family, 12), relief="flat", highlightthickness=0, spacing3=3,
        )
        text.pack(fill="both", expand=True, padx=12, pady=(0, 9))
        return text

    @property
    def current(self):
        if not self.items:
            return None
        if self.current_index >= len(self.items):
            self.current_index = len(self.items) - 1
        return self.items[self.current_index]

    def _on_select(self, _event=None) -> None:
        selection = self.listbox.curselection()
        if selection:
            self.current_index = int(selection[0])
            self._show_current()

    def _refresh(self) -> None:
        self.items = pending_items(self.review)
        self.listbox.delete(0, "end")
        for item in self.items:
            self.listbox.insert("end", f"  {item.word}")
        for button in self.action_buttons:
            button.configure(state="normal" if self.items else "disabled")
        if self.items:
            self.current_index = min(self.current_index, len(self.items) - 1)
            self.listbox.selection_set(self.current_index)
            self.listbox.see(self.current_index)
            self.status_var.set(f"待审核  {len(self.items)} / {len(self.review.items)}")
            self.result = 3
        else:
            self.status_var.set("审核完成")
            self.result = 0
        self._show_current()

    @staticmethod
    def _fill_face(text: tk.Text, value: str, word: str = "") -> None:
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("1.0", value)
        match = find_highlight(value, word) if word else None
        if match:
            _, start, end = match
            text.tag_add("target", f"1.0 + {start} chars", f"1.0 + {end} chars")
        text.configure(state="disabled")

    def _detail_section(self, name: str, lines: list[tuple[str, str]]) -> None:
        if lines:
            self.detail.insert("end", f"{name}\n", "section")
            for text, tag in lines:
                self.detail.insert("end", f"{text}\n", tag)

    def _show_current(self) -> None:
        item = self.current
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if item is None:
            self.word_var.set("本批次已审核")
            self.reason_var.set("审核结果已保存，可以继续生成卡片。")
            self._fill_face(self.front, "")
            self._fill_face(self.back, "")
        else:
            self._show_item(item)
        self.detail.yview_moveto(0)
        self.detail.configure(state="disabled")

    def _show_item(self, item: ReviewItem) -> None:
        primary = item.draft.primary
        self.word_var.set(item.word)
        reasons = dict.fromkeys(
            _REVIEW_REASONS.get(reason, "草稿需要人工确认") for reason in item.reasons
        )
        self.reason_var.set(" · ".join(reasons) or "请确认例句和词义")
        selected = next(
            (candidate for candidate in item.candidates if candidate.example_id == primary.example_id),
            None,
        )
        self._fill_face(self.front, selected.en if selected else "暂无建议例句", item.word)
        self._fill_face(self.back, primary.meaning or "暂无建议词义")

        examples: list[tuple[str, str]] = []
        for candidate in item.candidates:
            prefix = "当前建议  ·  " if candidate is selected else ""
            examples.extend(((prefix + candidate.source, "meta"), (candidate.en, "")))
            if candidate.zh:
                examples.append((candidate.zh, "meta"))
        self._detail_section("例句与译文", examples)
        self._detail_section(
            "词典义项", [(f"{sense.pos}  {sense.zh}".strip(), "") for sense in item.senses],
        )
        supplement = item.draft.supplement
        if supplement.action != "none" or supplement.example_id:
            self._detail_section(
                "补卡建议", [(supplement.meaning or "补卡需要确认", ""), (supplement.reason, "meta")],
            )
        self._detail_section(
            "历史词义", [(f"{record.batch}  ·  {record.meaning}", "") for record in item.previous],
        )

    def _apply(self, decision: ReviewDecision) -> None:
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

    def approve(self) -> None:
        if self.current is not None:
            self._apply(ReviewDecision(action="approve"))

    def change(self) -> None:
        item = self.current
        if item is None:
            return
        previous_grab = self.root.grab_current()
        dialog = tk.Toplevel(self.root)
        dialog.title(f"改例句和义项 · {item.word}")
        dialog.geometry("770x440")
        dialog.minsize(630, 420)
        dialog.configure(background=ui.BACKGROUND)
        dialog.transient(self.root)
        dialog.grab_set()

        panel = ui.panel(dialog)
        panel.pack(fill="both", expand=True, padx=16, pady=16)
        frame = tk.Frame(panel, background=ui.PAPER)
        frame.pack(fill="both", expand=True, padx=15, pady=13)
        family = self.family
        ui.label(frame, family, f"调整主卡  ·  {item.word}", size=15, bold=True).pack(anchor="w")
        ui.label(frame, family, "选择例句", bold=True).pack(anchor="w", pady=(11, 5))
        examples = tk.Frame(frame, background=ui.WASH)
        examples.pack(fill="both", expand=True)
        listbox = tk.Listbox(
            examples, height=6, width=1, exportselection=False, font=(family, 10),
            background=ui.WASH, foreground=ui.INK, selectbackground=ui.ACCENT_WASH,
            selectforeground=ui.ACCENT, activestyle="none", borderwidth=0,
            highlightthickness=1, highlightbackground=ui.LINE, highlightcolor=ui.ACCENT,
        )
        listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(
            examples, orient="vertical", command=listbox.yview, style="Anki.Vertical.TScrollbar",
        )
        scroll.pack(side="right", fill="y")
        listbox.configure(yscrollcommand=scroll.set)
        for index, candidate in enumerate(item.candidates):
            listbox.insert("end", f"  {_candidate_label(candidate)}")
            if candidate.example_id == item.draft.primary.example_id:
                listbox.selection_set(index)
                listbox.see(index)
        ui.label(frame, family, "词义", bold=True).pack(anchor="w", pady=(11, 5))
        meaning_var = tk.StringVar(master=dialog, value=item.draft.primary.meaning)
        ttk.Entry(
            frame, textvariable=meaning_var, style="Anki.TEntry", font=(family, 10),
        ).pack(fill="x")
        drop_supplement = tk.BooleanVar(master=dialog, value=False)
        ttk.Checkbutton(
            frame, text="丢弃补卡草稿", variable=drop_supplement, style="Anki.TCheckbutton",
        ).pack(anchor="w", pady=(6, 0))

        def close() -> None:
            dialog.destroy()
            if previous_grab is not None:
                previous_grab.grab_set()

        def confirm() -> None:
            selection = listbox.curselection()
            if not selection:
                messagebox.showerror("缺少例句", "请选择主卡例句。", parent=dialog)
                return
            meaning = meaning_var.get().strip()
            if not meaning:
                messagebox.showerror("缺少词义", "请填写主卡词义。", parent=dialog)
                return
            decision = ReviewDecision(
                action="change",
                primary_example_id=item.candidates[int(selection[0])].example_id,
                primary_meaning=meaning,
                drop_supplement=drop_supplement.get(),
            )
            close()
            self._apply(decision)

        dialog.protocol("WM_DELETE_WINDOW", close)
        buttons = tk.Frame(frame, background=ui.PAPER)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(
            buttons, text="保存改动", command=confirm, style="Anki.Primary.TButton",
        ).pack(side="right")
        ttk.Button(
            buttons, text="取消", command=close, style="Anki.Quiet.TButton",
        ).pack(side="right", padx=(0, 8))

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
        self.listbox.see(self.current_index)
        self._show_current()

    def close(self) -> None:
        self.result = 0 if not pending_items(self.review) else 3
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
    parent: tk.Tk | None = None,
) -> int:
    root = tk.Tk() if parent is None else tk.Toplevel(parent)
    window = ReviewWindow(
        root,
        batch,
        review,
        drafts,
        candidates,
        accepted,
        settings,
        accepted_path or settings.accepted_path(batch),
    )
    if parent is None:
        root.mainloop()
    else:
        try:
            root.transient(parent)
            root.grab_set()
            parent.wait_window(root)
        finally:
            if root.winfo_exists():
                root.destroy()
    return window.result
