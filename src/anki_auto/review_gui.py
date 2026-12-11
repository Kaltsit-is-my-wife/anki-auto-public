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


def _candidate_label(candidate) -> str:
    text = f"{candidate.example_id}  [{candidate.source}]  {candidate.en}"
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
        self.status_var = tk.StringVar(master=root)
        ttk.Label(header, textvariable=self.status_var, font=("", 11, "bold")).pack(
            side="left"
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
        for label, command in (
            ("批准 (a)", self.approve),
            ("改例句/义项 (c)", self.change),
            ("兜底 (f)", self.fallback),
            ("延迟 (d)", self.defer),
            ("跳过 (s)", self.skip),
            ("下一项 (n)", self.next_item),
        ):
            ttk.Button(actions, text=label, command=command).pack(
                side="left", padx=(0, 6)
            )

        root.bind("<Key-a>", lambda _event: self.approve())
        root.bind("<Key-c>", lambda _event: self.change())
        root.bind("<Key-f>", lambda _event: self.fallback())
        root.bind("<Key-d>", lambda _event: self.defer())
        root.bind("<Key-s>", lambda _event: self.skip())
        root.bind("<Key-n>", lambda _event: self.next_item())

        self._refresh()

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
            self.listbox.insert("end", f"{item.word}  ·  {', '.join(item.reasons)}")
        if self.items:
            self.current_index = min(self.current_index, len(self.items) - 1)
            self.listbox.selection_set(self.current_index)
            self.status_var.set(
                f"{self.batch} · 待复核 {len(self.items)} 项"
            )
            self._show_current()
            self.result = 3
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
            f"草稿：{draft.recommendation}",
            f"主卡：{primary.example_id or '(无例句)'}",
            f"义项：{primary.meaning}",
            f"置信度：{primary.confidence}",
            f"清晰度：{primary.example_quality}  decoupled={primary.decoupled}",
            "",
            "Collins 义项：",
        ]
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
        dialog = tk.Toplevel(self.root)
        dialog.title(f"改例句/义项 · {item.word}")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="主卡例句").pack(anchor="w")
        listbox = tk.Listbox(frame, height=10, width=110, exportselection=False)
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
        drop_supplement = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frame, text="丢弃草稿补卡", variable=drop_supplement
        ).pack(anchor="w", pady=(6, 0))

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
            dialog.destroy()
            self._apply(
                ReviewDecision(
                    action="change",
                    primary_example_id=candidate.example_id,
                    primary_meaning=meaning,
                    drop_supplement=drop_supplement.get(),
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
