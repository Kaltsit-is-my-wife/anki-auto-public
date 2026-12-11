"""Tkinter desktop UI for importing, reviewing, and exporting a weekly batch."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .api.models import ProgressEvent, WeeklyRequest, WeeklyResult
from .config import Settings, resolve_home
from .inputs import infer_batch
from .models import AcceptedFile, CandidatesFile, DraftsFile
from .review import load_review, pending_items
from .review_gui import run_review_gui
from .run_view import format_token_usage
from .services.stages import read_model, review_path
from .services.weekly import run_weekly

_STAGE_LABELS = {
    "inspect": "检查输入",
    "plan": "整理词表",
    "candidates": "准备候选",
    "draft": "生成草稿",
    "build": "生成卡片",
    "verify": "校验导出",
    "merge": "更新总表",
}


class App:
    def __init__(self, root: tk.Tk, settings: Settings) -> None:
        self.root = root
        self.settings = settings
        self.running = False
        self.review_open = False
        self.messages: queue.Queue[ProgressEvent | WeeklyResult] = queue.Queue()
        self.request: WeeklyRequest | None = None
        self.review_count: int | None = None
        self.output_path: Path | None = None
        self.report_path: Path | None = None

        root.title("Anki 词汇制卡")
        root.geometry("960x660")
        root.minsize(760, 540)
        root.protocol("WM_DELETE_WINDOW", self._close)

        self.cet_var = tk.StringVar(master=root)
        self.collins_var = tk.StringVar(master=root)
        self.batch_var = tk.StringVar(master=root)
        self.merge_var = tk.BooleanVar(master=root)
        self.status_var = tk.StringVar(master=root, value="请选择四六级和科林斯 CSV。")
        self.token_var = tk.StringVar(master=root)

        frame = ttk.Frame(root, padding=(22, 18))
        frame.pack(fill="both", expand=True)
        style = ttk.Style(root)
        style.configure("AnkiTitle.TLabel", font=("TkDefaultFont", 19, "bold"))
        style.configure("AnkiStatus.TLabel", font=("TkDefaultFont", 11, "bold"))
        ttk.Label(frame, text="Anki 词汇制卡", style="AnkiTitle.TLabel").pack(anchor="w")

        inputs = ttk.LabelFrame(frame, text="批次输入", padding=(12, 8))
        inputs.pack(fill="x", pady=(12, 10))
        inputs.columnconfigure(1, weight=1)
        self.input_controls: list[ttk.Widget] = []
        for row, label, variable in (
            (0, "四六级 CSV", self.cet_var),
            (1, "科林斯 CSV", self.collins_var),
        ):
            ttk.Label(inputs, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12))
            entry = ttk.Entry(inputs, textvariable=variable)
            entry.grid(row=row, column=1, sticky="ew", pady=4)
            browse = ttk.Button(inputs, text="选择…", command=lambda v=variable: self._browse(v))
            browse.grid(row=row, column=2, padx=(8, 0))
            self.input_controls.extend((entry, browse))

        ttk.Label(inputs, text="批次").grid(row=2, column=0, sticky="w", padx=(0, 12))
        batch_entry = ttk.Entry(inputs, textvariable=self.batch_var)
        batch_entry.grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Label(inputs, text="留空从文件名读取日期").grid(row=2, column=2, padx=(8, 0))
        merge = ttk.Checkbutton(
            inputs, text="生成并校验后自动更新总表", variable=self.merge_var
        )
        merge.grid(row=3, column=1, sticky="w", pady=(4, 0))
        self.input_controls.extend((batch_entry, merge))

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(0, 10))
        self.start_button = ttk.Button(actions, text="生成草稿", command=self.start)
        self.start_button.pack(side="left")
        self.review_button = ttk.Button(
            actions, text="打开审核", command=self._open_review, state="disabled"
        )
        self.review_button.pack(side="left", padx=(8, 0))
        self.continue_button = ttk.Button(actions, text="继续批次", command=self._continue)
        self.continue_button.pack(side="left", padx=(8, 0))
        self.open_report_button = ttk.Button(
            actions, text="打开报告", command=self.open_report, state="disabled"
        )
        self.open_report_button.pack(side="right")
        self.open_output_button = ttk.Button(
            actions, text="打开导出目录", command=self.open_output, state="disabled"
        )
        self.open_output_button.pack(side="right", padx=(0, 8))

        progress = ttk.LabelFrame(frame, text="制卡进度", padding=(12, 8))
        progress.pack(fill="both", expand=True)
        ttk.Label(progress, textvariable=self.status_var, style="AnkiStatus.TLabel").pack(
            anchor="w"
        )
        self.progress = ttk.Progressbar(progress, mode="indeterminate")
        self.progress.pack(fill="x", pady=(6, 8))
        ttk.Label(progress, textvariable=self.token_var).pack(anchor="w")

        log_frame = ttk.Frame(progress)
        log_frame.pack(fill="both", expand=True, pady=(5, 0))
        self.log = tk.Text(log_frame, wrap="word", state="disabled", padx=8, pady=6)
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _browse(self, variable: tk.StringVar) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="选择 CSV", filetypes=[("CSV 文件", "*.csv")]
        )
        if path:
            variable.set(path)

    def _update_buttons(self) -> None:
        pending = bool(self.review_count)
        input_state = "disabled" if self.running or self.review_count is not None else "normal"
        for control in self.input_controls:
            control.configure(state=input_state)
        self.start_button.configure(state=input_state)
        self.review_button.configure(state="normal" if pending and not self.review_open else "disabled")
        self.continue_button.configure(
            state="disabled" if pending or self.running else "normal",
            text="继续生成" if self.review_count == 0 else "继续批次",
        )
        self.open_output_button.configure(state="normal" if self.output_path else "disabled")
        self.open_report_button.configure(state="normal" if self.report_path else "disabled")

    def _write_log(self, message: str, *, clear: bool = False) -> None:
        self.log.configure(state="normal")
        if clear:
            self.log.delete("1.0", "end")
        self.log.insert("end", f"{message}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def start(self) -> None:
        cet = Path(self.cet_var.get().strip())
        collins = Path(self.collins_var.get().strip())
        if not cet.is_file() or not collins.is_file():
            messagebox.showerror("输入错误", "请选择两个存在的 CSV 文件。", parent=self.root)
            return
        try:
            batch = infer_batch(cet, collins, self.batch_var.get().strip() or None)
        except ValueError as exc:
            messagebox.showerror("批次错误", str(exc), parent=self.root)
            return
        self.batch_var.set(batch)
        self._start_request(
            WeeklyRequest(cet=str(cet), collins=str(collins), batch=batch, merge=self.merge_var.get())
        )

    def _continue(self) -> None:
        if self.review_count == 0 and self.request is not None:
            batch, merge = self.request.batch, self.request.merge
        else:
            batch, merge = self.batch_var.get().strip(), self.merge_var.get()
        if not batch:
            messagebox.showinfo("继续批次", "请先输入要继续的批次。", parent=self.root)
            return
        self.batch_var.set(batch)
        self._start_request(WeeklyRequest(batch=batch, merge=merge, resume=True))

    def _start_request(self, request: WeeklyRequest) -> None:
        if self.running:
            return
        self.request = request
        self.running = True
        self.review_count = None
        self.output_path = self.report_path = None
        self.status_var.set(f"正在处理批次 {request.batch}…")
        self.token_var.set("")
        self._write_log(
            f"{'继续' if request.resume else '开始'}批次 {request.batch}",
            clear=not request.resume,
        )
        self._update_buttons()
        self.progress.start(12)
        threading.Thread(target=self._run, args=(request,), daemon=True).start()
        self.root.after(60, self._poll)

    def _run(self, request: WeeklyRequest) -> None:
        try:
            result = run_weekly(request, self.settings, progress=self.messages.put)
        except Exception as exc:  # noqa: BLE001 - surface worker errors on the UI thread.
            result = WeeklyResult(batch=request.batch or "", message=str(exc))
        self.messages.put(result)

    def _poll(self) -> None:
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, WeeklyResult):
                self._finish(item)
            elif item.event == "stage_start":
                self._write_log(_STAGE_LABELS.get(item.stage, item.stage))
            elif item.message and item.event in ("stage_end", "warning", "review_pending"):
                self._write_log(item.message)
        if self.running:
            self.root.after(60, self._poll)

    def _finish(self, result: WeeklyResult) -> None:
        self.running = False
        self.progress.stop()
        if result.tokens:
            self.token_var.set(format_token_usage(result.public_summary()))
        for warning in result.warnings:
            self._write_log(f"提示：{warning}")
        if result.status != "review_pending" and result.report and Path(result.report).is_file():
            self.report_path = Path(result.report)

        if result.status == "review_pending":
            self._set_review_count(result.review_pending)
        elif result.status == "completed":
            if result.output and Path(result.output).is_file():
                self.output_path = Path(result.output)
            state = "部分完成" if result.exit_code == 2 else "校验完成"
            self.status_var.set(f"{state} · {result.cards} 张卡")
            if self.output_path:
                self._write_log(f"导出：{self.output_path.name}。请在 Anki 中导入该文件。")
            if result.llm_failures:
                self._write_log(f"生成草稿失败的词：{', '.join(result.llm_failures)}")
        else:
            self.status_var.set("处理失败")
            self._write_log(result.message or "处理未完成。")
        self._update_buttons()

    def _set_review_count(self, count: int) -> None:
        self.review_count = count
        if count:
            self.status_var.set(f"待审核 {count} 项 · 审核完成后可继续生成")
        else:
            self.status_var.set("审核完成 · 点击「继续生成」完成校验和导出")

    def _open_review(self) -> None:
        if self.review_open or self.request is None or not self.request.batch:
            return
        self.review_open = True
        self._update_buttons()
        batch = self.request.batch
        runs_dir = self.settings.runs_dir(batch)
        accepted_path = self.settings.accepted_path(batch)
        try:
            review = load_review(review_path(self.settings, batch))
            run_review_gui(
                batch,
                review,
                read_model(runs_dir / "drafts.json", DraftsFile),
                read_model(runs_dir / "candidates.json", CandidatesFile),
                read_model(accepted_path, AcceptedFile),
                self.settings,
                accepted_path=accepted_path,
                parent=self.root,
            )
            self._set_review_count(len(pending_items(load_review(review_path(self.settings, batch)))))
        except (OSError, ValueError, tk.TclError) as exc:
            messagebox.showerror("无法打开审核", str(exc), parent=self.root)
        finally:
            self.review_open = False
            self._update_buttons()

    def _open_path(self, path: Path) -> None:
        if not path.exists():
            messagebox.showinfo("文件不存在", str(path), parent=self.root)
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror("打开失败", str(exc), parent=self.root)

    def open_output(self) -> None:
        if self.output_path is not None:
            self._open_path(self.output_path.parent)

    def open_report(self) -> None:
        if self.report_path is not None:
            self._open_path(self.report_path)

    def _close(self) -> None:
        if self.review_open:
            messagebox.showinfo("正在审核", "请先关闭审核窗口。", parent=self.root)
        elif self.running:
            messagebox.showinfo("批次正在处理", "请等当前批次处理完成后再关闭。", parent=self.root)
        else:
            self.root.destroy()


def run_gui(settings: Settings | None = None) -> None:
    root = tk.Tk()
    App(root, settings or Settings.for_home(resolve_home()))
    root.mainloop()


def main() -> None:
    run_gui()


if __name__ == "__main__":
    main()
