"""Minimal local GUI for the weekly auto flow.

The window is a thin wrapper around `cli.cmd_auto`; all rules and validation
remain in the CLI modules.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .cli import cmd_auto
from .config import Settings, resolve_home
from .inputs import infer_batch
from .run_view import format_token_usage


class _QueueWriter:
    def __init__(self, messages: queue.Queue) -> None:
        self.messages = messages

    def write(self, text: str) -> None:
        if text:
            self.messages.put(text)

    def flush(self) -> None:
        return None


class App:
    def __init__(self, root: tk.Tk, settings: Settings) -> None:
        self.root = root
        self.settings = settings
        self.running = False
        self.messages: queue.Queue = queue.Queue()
        self.batch: str | None = None

        root.title("Anki 词卡自动制卡")
        root.geometry("980x680")
        root.minsize(820, 560)

        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)

        inputs = ttk.LabelFrame(frame, text="输入 CSV", padding=8)
        inputs.pack(fill="x")
        inputs.columnconfigure(1, weight=1)

        self.cet_var = tk.StringVar()
        self.collins_var = tk.StringVar()
        self.batch_var = tk.StringVar()
        self.merge_var = tk.BooleanVar(value=False)

        ttk.Label(inputs, text="四六级 CSV").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(inputs, textvariable=self.cet_var).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Button(inputs, text="选择…", command=lambda: self._browse(self.cet_var)).grid(
            row=0, column=2, padx=(8, 0)
        )

        ttk.Label(inputs, text="科林斯 CSV").grid(row=1, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(inputs, textvariable=self.collins_var).grid(
            row=1, column=1, sticky="ew", pady=4
        )
        ttk.Button(
            inputs, text="选择…", command=lambda: self._browse(self.collins_var)
        ).grid(row=1, column=2, padx=(8, 0))

        ttk.Label(inputs, text="批次日期").grid(row=2, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(inputs, textvariable=self.batch_var).grid(
            row=2, column=1, sticky="ew", pady=4
        )
        ttk.Label(inputs, text="留空则从文件名解析，格式 YYYY-MM-DD").grid(
            row=2, column=2, sticky="w", padx=(8, 0)
        )

        options = ttk.Frame(frame)
        options.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(
            options,
            text="处理完成后自动合并总表（默认关闭）",
            variable=self.merge_var,
        ).pack(side="left")
        ttk.Label(options, text="Anki 导入仍需手动完成").pack(side="right")

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(10, 6))
        self.start_button = ttk.Button(actions, text="开始处理", command=self.start)
        self.start_button.pack(side="left")
        self.open_output_button = ttk.Button(
            actions, text="打开输出目录", command=self.open_output, state="disabled"
        )
        self.open_output_button.pack(side="left", padx=(8, 0))
        self.open_report_button = ttk.Button(
            actions, text="打开报告", command=self.open_report, state="disabled"
        )
        self.open_report_button.pack(side="left", padx=(8, 0))

        self.status_var = tk.StringVar(value="选择两个 CSV 后开始")
        ttk.Label(frame, textvariable=self.status_var).pack(anchor="w", pady=(0, 2))
        self.token_var = tk.StringVar(value="本次 API tokens：—")
        ttk.Label(
            frame,
            textvariable=self.token_var,
            font=("", 10, "bold"),
            wraplength=940,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        log_frame = ttk.Frame(frame)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, wrap="word", height=22, state="normal")
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.output_path: Path | None = None
        self.report_path: Path | None = None

    def _browse(self, variable: tk.StringVar) -> None:
        path = filedialog.askopenfilename(
            title="选择 CSV", filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")]
        )
        if path:
            variable.set(path)

    def _set_running(self, running: bool) -> None:
        self.running = running
        self.start_button.configure(state="disabled" if running else "normal")

    def start(self) -> None:
        cet = Path(self.cet_var.get().strip())
        collins = Path(self.collins_var.get().strip())
        if not cet.is_file() or not collins.is_file():
            messagebox.showerror("输入错误", "请选择两个存在的 CSV 文件。")
            return

        try:
            batch = infer_batch(cet, collins, self.batch_var.get().strip() or None)
        except ValueError as exc:
            messagebox.showerror("批次日期错误", str(exc))
            return

        self.batch_var.set(batch)
        self.batch = batch
        self.output_path = (
            self.settings.out_dir(batch)
            / f"Anki真题词汇卡_{batch}_例句版.txt"
        )
        self.report_path = self.settings.runs_dir(batch) / "report.md"
        self.log.delete("1.0", "end")
        self.status_var.set(f"处理中：批次 {batch}")
        self.token_var.set("本次 API tokens：—")
        self.open_output_button.configure(state="disabled")
        self.open_report_button.configure(state="disabled")
        self._set_running(True)

        args = argparse.Namespace(
            cet=str(cet),
            collins=str(collins),
            batch=batch,
            merge=bool(self.merge_var.get()),
        )
        self.messages = queue.Queue()
        threading.Thread(target=self._run, args=(args, batch), daemon=True).start()
        self.root.after(100, self._poll)

    def _run(self, args: argparse.Namespace, batch: str) -> None:
        old_stdout, old_stderr = sys.stdout, sys.stderr
        writer = _QueueWriter(self.messages)
        sys.stdout = writer
        sys.stderr = writer
        code = 1
        try:
            code = cmd_auto(args, self.settings)
        except BaseException as exc:  # noqa: BLE001 - surface worker failures in the UI
            writer.write(f"\n错误：{exc}\n")
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
            self.messages.put(("__DONE__", code, batch))

    def _poll(self) -> None:
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple):
                _, code, batch = item
                self._finish(code, batch)
            else:
                self.log.insert("end", item)
                self.log.see("end")

        if self.running:
            self.root.after(100, self._poll)

    def _finish(self, code: int, batch: str) -> None:
        self._set_running(False)
        summary_path = self.settings.runs_dir(batch) / "run_summary.json"
        cards = "?"
        token_text = "本次 API tokens：未知"
        if summary_path.exists():
            try:
                data = json.loads(summary_path.read_text(encoding="utf-8"))
                cards = str(data.get("cards", "?"))
                token_text = format_token_usage(data)
            except (OSError, ValueError):
                pass

        self.token_var.set(token_text)
        self.open_output_button.configure(state="normal")
        self.open_report_button.configure(state="normal")

        if code == 0:
            self.status_var.set(f"完成：{cards} 张卡")
        elif code == 2:
            self.status_var.set(f"部分完成：{cards} 张卡，有 LLM 失败")
            messagebox.showwarning(
                "部分完成",
                "有部分词调用失败，已保留成功产物。请查看日志和报告。",
            )
        elif code == 3:
            self.status_var.set("等待人工复核，尚未生成卡片")
            self.open_output_button.configure(state="disabled")
            self.open_report_button.configure(state="disabled")
            messagebox.showinfo(
                "等待人工复核",
                "草稿已生成。请在终端运行：\n"
                f"anki-auto review --batch {batch}\n"
                "复核完成后再运行：\n"
                f"anki-auto auto --resume --batch {batch}",
            )
        else:
            self.status_var.set("处理失败，请查看日志")
            messagebox.showerror("处理失败", "流程未完成，请查看日志和报告。")

    def _open_path(self, path: Path) -> None:
        if not path.exists():
            messagebox.showinfo("尚未生成", f"文件不存在：{path}")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror("打开失败", str(exc))

    def open_output(self) -> None:
        if self.output_path is None:
            return
        self._open_path(self.output_path.parent)

    def open_report(self) -> None:
        if self.report_path is None:
            return
        self._open_path(self.report_path)


def run_gui(settings: Settings | None = None) -> None:
    root = tk.Tk()
    App(root, settings or Settings.for_home(resolve_home()))
    root.mainloop()


def main() -> None:
    run_gui()


if __name__ == "__main__":
    main()
