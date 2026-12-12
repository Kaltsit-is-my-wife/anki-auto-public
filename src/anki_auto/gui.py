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

from . import desktop_style as ui
from .api.models import ProgressEvent, WeeklyRequest, WeeklyResult
from .config import Settings, resolve_home
from .inputs import infer_batch
from .models import AcceptedFile, CandidatesFile, DraftsFile
from .review import load_review, pending_items
from .review_gui import run_review_gui
from .run_view import format_token_usage
from .services.stages import read_model, review_path
from .services.weekly import WeeklyPipelineService, run_weekly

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
    def __init__(
        self,
        root: tk.Tk,
        settings: Settings,
        *,
        pipeline: WeeklyPipelineService | None = None,
    ) -> None:
        self.root = root
        self.settings = settings
        self._injected_pipeline = pipeline
        self.pipeline = pipeline or WeeklyPipelineService(settings)
        self.running = False
        self.review_open = False
        self.messages: queue.Queue[ProgressEvent | WeeklyResult] = queue.Queue()
        self.request: WeeklyRequest | None = None
        self.review_count: int | None = None
        self.output_path: Path | None = None
        self.report_path: Path | None = None

        root.title("Anki Auto · 词汇制卡")
        root.geometry("1060x690")
        root.minsize(890, 580)
        root.configure(background=ui.BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self._close)

        family = ui.configure(root)
        self.cet_var = tk.StringVar(master=root)
        self.collins_var = tk.StringVar(master=root)
        self.batch_var = tk.StringVar(master=root)
        self.merge_var = tk.BooleanVar(master=root)
        self.status_var = tk.StringVar(master=root)
        self.hint_var = tk.StringVar(master=root)
        self.token_var = tk.StringVar(master=root)

        bar = ui.header(root, family, "Anki Auto", "词汇制卡工作台")
        batch_display = ui.label(bar, family, "批次  未选择", color=ui.ON_NAVY)
        batch_display.pack(side="right", padx=24)
        self.batch_var.trace_add(
            "write",
            lambda *_: batch_display.configure(text=f"批次  {self.batch_var.get() or '未选择'}"),
        )

        body = tk.Frame(root, background=ui.BACKGROUND)
        body.pack(fill="both", expand=True, padx=22, pady=20)
        body.columnconfigure(0, weight=4, uniform="body")
        body.columnconfigure(1, weight=6, uniform="body")
        body.rowconfigure(0, weight=1)

        form = ui.panel(body)
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        inputs = tk.Frame(form, background=ui.PAPER)
        inputs.pack(fill="both", expand=True, padx=18, pady=17)
        self.start_button = ttk.Button(
            inputs, text="生成草稿", command=self.start, style="Anki.Primary.TButton",
        )
        self.start_button.pack(side="bottom", fill="x")
        ui.label(inputs, family, "批次设置", size=15, bold=True).pack(anchor="w")
        ui.label(
            inputs, family, "导入欧路词典导出的两份 CSV", color=ui.MUTED,
        ).pack(anchor="w", pady=(3, 20))

        self.input_controls: list[ttk.Widget] = []
        for title, variable in (
            ("四六级词表", self.cet_var),
            ("科林斯词表", self.collins_var),
        ):
            ui.label(inputs, family, title, bold=True).pack(anchor="w")
            field = tk.Frame(inputs, background=ui.PAPER)
            field.pack(fill="x", pady=(6, 15))
            browse = ttk.Button(
                field, text="浏览…", style="Anki.Quiet.TButton",
                command=lambda value=variable: self._browse(value),
            )
            browse.pack(side="right", padx=(7, 0))
            entry = ttk.Entry(field, textvariable=variable, style="Anki.TEntry", font=(family, 10))
            entry.pack(side="left", fill="x", expand=True)
            variable.trace_add(
                "write", lambda *_, widget=entry: widget.after_idle(self._show_path_end, widget),
            )
            entry.bind("<FocusOut>", lambda event: self._show_path_end(event.widget))
            entry.bind("<Configure>", lambda event: self._show_path_end(event.widget))
            self.input_controls.extend((entry, browse))

        ui.label(inputs, family, "批次号", bold=True).pack(anchor="w")
        batch_entry = ttk.Entry(
            inputs, textvariable=self.batch_var, style="Anki.TEntry", font=(family, 10),
        )
        batch_entry.pack(fill="x", pady=(6, 4))
        ui.label(inputs, family, "留空时从文件名读取日期", color=ui.MUTED, size=9).pack(anchor="w")
        merge = ttk.Checkbutton(
            inputs, text="校验后自动更新总表", variable=self.merge_var, style="Anki.TCheckbutton",
        )
        merge.pack(anchor="w", pady=(15, 0))
        self.input_controls.extend((batch_entry, merge))

        workspace = ui.panel(body)
        workspace.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        progress = tk.Frame(workspace, background=ui.PAPER)
        progress.pack(fill="both", expand=True, padx=18, pady=17)
        progress.columnconfigure(0, weight=1)
        progress.rowconfigure(6, weight=1)
        ui.label(progress, family, "制卡进度", size=15, bold=True).grid(row=0, column=0, sticky="w")

        steps = tk.Frame(progress, background=ui.PAPER)
        steps.grid(row=1, column=0, sticky="ew", pady=(12, 10))
        self.step_labels = []
        for index, title in enumerate(("导入", "生成", "审核", "导出")):
            steps.columnconfigure(index, weight=1, uniform="step")
            indicator = ui.label(steps, family, title, size=9, bold=True)
            indicator.configure(anchor="center", pady=6)
            indicator.grid(row=0, column=index, sticky="ew", padx=(0, 5 if index < 3 else 0))
            self.step_labels.append(indicator)

        status = tk.Frame(progress, background=ui.ACCENT_WASH)
        status.grid(row=2, column=0, sticky="ew")
        self.status_panel = status
        self.status_label = ui.label(status, family, textvariable=self.status_var, size=17, bold=True)
        self.status_label.pack(fill="x", padx=14, pady=(10, 2))
        self.hint_label = ui.label(status, family, textvariable=self.hint_var, color=ui.MUTED)
        self.hint_label.pack(fill="x", padx=14, pady=(0, 11))
        self.progress = ttk.Progressbar(
            progress, mode="indeterminate", style="Anki.Horizontal.TProgressbar",
        )

        actions = tk.Frame(progress, background=ui.PAPER)
        actions.grid(row=4, column=0, sticky="ew", pady=(12, 15))
        self.review_button = ttk.Button(
            actions, text="打开审核", command=self._open_review, style="Anki.Primary.TButton",
            state="disabled",
        )
        self.review_button.pack(side="left", padx=(0, 7))
        self.continue_button = ttk.Button(
            actions, text="继续批次", command=self._continue, style="Anki.Quiet.TButton",
        )
        self.continue_button.pack(side="left")

        ui.label(progress, family, "处理记录", bold=True).grid(row=5, column=0, sticky="w")
        log_frame = tk.Frame(progress, background=ui.WASH)
        log_frame.grid(row=6, column=0, sticky="nsew", pady=(6, 4))
        self.log = tk.Text(
            log_frame, wrap="word", state="disabled", height=1, background=ui.WASH,
            foreground=ui.INK, font=(family, 10), relief="flat", highlightthickness=0,
            padx=10, pady=7, spacing3=3,
        )
        scroll = ttk.Scrollbar(
            log_frame, orient="vertical", command=self.log.yview, style="Anki.Vertical.TScrollbar",
        )
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        ui.label(progress, family, textvariable=self.token_var, color=ui.MUTED, size=9).grid(
            row=7, column=0, sticky="w", pady=(2, 0),
        )

        files = tk.Frame(progress, background=ui.PAPER)
        files.grid(row=8, column=0, sticky="ew", pady=(10, 0))
        self.open_output_button = ttk.Button(
            files, text="打开导出目录", command=self.open_output, style="Anki.Quiet.TButton",
            state="disabled",
        )
        self.open_output_button.pack(side="left", padx=(0, 7))
        self.open_report_button = ttk.Button(
            files, text="打开报告", command=self.open_report, style="Anki.Quiet.TButton",
            state="disabled",
        )
        self.open_report_button.pack(side="left")

        self._show_phase(0, "等待导入", "也可以输入批次号，继续之前的制卡任务。")

    def _show_phase(
        self, phase: int, title: str, hint: str, *, tone: str = "normal",
    ) -> None:
        self.status_var.set(title)
        self.hint_var.set(hint)
        fill, ink = {
            "normal": (ui.ACCENT_WASH, ui.INK),
            "review": (ui.CAUTION_WASH, ui.CAUTION),
            "success": (ui.SUCCESS_WASH, ui.SUCCESS),
            "error": (ui.WASH, ui.DANGER),
        }[tone]
        self.status_panel.configure(background=fill)
        self.status_label.configure(background=fill, foreground=ink)
        self.hint_label.configure(background=fill)
        for index, indicator in enumerate(self.step_labels):
            if index == phase:
                step_fill, step_ink = (ui.SUCCESS, ui.PAPER) if tone == "success" else (ui.ACCENT, ui.PAPER)
            elif index < phase:
                step_fill, step_ink = ui.ACCENT_WASH, ui.ACCENT
            else:
                step_fill, step_ink = ui.WASH, ui.MUTED
            indicator.configure(background=step_fill, foreground=step_ink)

    def _show_path_end(self, entry: ttk.Entry) -> None:
        if entry.winfo_exists() and self.root.focus_get() is not entry:
            entry.xview_moveto(1)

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
            style="Anki.Primary.TButton" if self.review_count == 0 else "Anki.Quiet.TButton",
        )
        self.open_output_button.configure(
            state="normal" if self.output_path else "disabled",
            style="Anki.Primary.TButton" if self.output_path else "Anki.Quiet.TButton",
        )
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
        self._show_phase(2 if request.resume else 0, "正在处理", f"批次 {request.batch}")
        self.token_var.set("")
        self._write_log(
            f"{'继续' if request.resume else '开始'}批次 {request.batch}",
            clear=not request.resume,
        )
        self._update_buttons()
        self.progress.grid(row=3, column=0, sticky="ew")
        self.progress.start(12)
        threading.Thread(target=self._run, args=(request,), daemon=True).start()
        self.root.after(60, self._poll)

    def _run(self, request: WeeklyRequest) -> None:
        try:
            if self._injected_pipeline is not None:
                result = self._injected_pipeline.run(request, progress=self.messages.put)
            else:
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
                title = _STAGE_LABELS.get(item.stage, item.stage)
                phase = 0 if item.stage == "inspect" else 1
                if item.stage in ("build", "verify", "merge"):
                    phase = 3
                self._show_phase(phase, title, "当前批次正在处理中。")
                self._write_log(title)
            elif item.message and item.event in ("stage_end", "warning", "review_pending"):
                self._write_log(item.message)
        if self.running:
            self.root.after(60, self._poll)

    def _finish(self, result: WeeklyResult) -> None:
        self.running = False
        self.progress.stop()
        self.progress.grid_remove()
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
            self._show_phase(
                3, f"{state} · {result.cards} 张卡",
                "在 Anki 中导入导出目录里的文本文件。",
                tone="review" if result.exit_code == 2 else "success",
            )
            if self.output_path:
                self._write_log(f"导出：{self.output_path.name}。请在 Anki 中导入该文件。")
            if result.llm_failures:
                self._write_log(f"生成草稿失败的词：{', '.join(result.llm_failures)}")
        else:
            self._show_phase(1, "处理失败", "请查看下方处理记录。", tone="error")
            self._write_log(result.message or "处理未完成。")
        self._update_buttons()

    def _set_review_count(self, count: int) -> None:
        self.review_count = count
        if count:
            self._show_phase(2, f"待审核 {count} 项", "确认词义和例句后继续生成卡片。", tone="review")
        else:
            self._show_phase(2, "审核完成", "点击「继续生成」校验和导出卡片。", tone="success")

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
