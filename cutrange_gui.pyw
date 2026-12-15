"""Cutrange 的中文桌面入口。"""

import argparse
import json
from pathlib import Path
from queue import Queue, Empty
import shutil
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from cutrange import compare, default_ffmpeg, interval, scan


def ranges_text(groups):
    if not groups:
        return "无"
    return "、".join(str(x) if x == y else f"{x}–{y}" for x, y in groups)


def summary(report):
    old, new = report["frame_counts"]
    audio = "一致" if report["audio_packets_equal"] else "有变化"
    if report["audio_packet_counts"] == [0, 0]:
        audio = "两版均无音轨"
    lines = [
        f"原版 {old:,} 帧    修订版 {new:,} 帧    音频包 {audio}",
        "画面有变化的帧    " + ranges_text(report["changed_frames"]),
        "超出允许范围的帧    " + ranges_text(report["unexpected_frames"]),
        "时间戳或帧时长变化    " + ranges_text(report["timing_changes"]),
        "变化的流参数    " + ("、".join(report["changed_stream_fields"]) or "无"),
    ]
    if old != new:
        lines.insert(1, "两版帧数不同，以下区间仅覆盖共有的帧号。")
    return "\n".join(lines)


class Window:
    def __init__(self, root):
        self.root = root
        root.title("Cutrange  ·  成片核验")
        root.minsize(580, 445)
        main = ttk.Frame(root, padding=(26, 22))
        main.pack(fill="both", expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(8, weight=1)
        ttk.Label(main, text="对比两版成片", font=("TkDefaultFont", 16, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        self.files = [tk.StringVar(root), tk.StringVar(root)]
        self.inputs = []
        for i, label in enumerate(("原版", "修订版")):
            ttk.Label(main, text=label).grid(row=i+1, column=0, sticky="w")
            box = ttk.Entry(main, width=48, textvariable=self.files[i])
            box.grid(row=i+1, column=1, sticky="ew", padx=10, pady=5)
            button = ttk.Button(main, text="选择文件…", command=lambda n=i: self.pick(n))
            button.grid(row=i+1, column=2)
            self.inputs.extend([box, button])
        ttk.Label(main, text="可改帧段").grid(row=3, column=0, sticky="w")
        self.allowed_text = tk.StringVar(root)
        self.allow = ttk.Entry(main, textvariable=self.allowed_text)
        self.allow.grid(row=3, column=1, sticky="ew", padx=10, pady=5)
        ttk.Label(main, text="留空则检查全片。帧号从 0 起，包含两端。多段用空格分隔，例如 12:23 40:42。",
                  wraplength=480).grid(row=4, column=0, columnspan=3, sticky="w", pady=(2, 14))
        self.start = ttk.Button(main, text="开始核验", command=self.run)
        self.start.grid(row=5, column=0, columnspan=2, sticky="w")
        self.inputs.extend([self.allow, self.start])
        self.copy = ttk.Button(main, text="复制报告", command=self.copy_report, state="disabled")
        self.copy.grid(row=5, column=2)
        self.progress = ttk.Progressbar(main, mode="indeterminate")
        self.progress.grid(row=6, column=0, columnspan=3, sticky="ew", pady=12)
        self.status = ttk.Label(main, text="只在本机读取文件，原片保持不变。")
        self.status.grid(row=7, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.output = tk.Text(main, width=52, height=7, padx=10, pady=8, wrap="word",
                              spacing3=4, state="disabled", relief="flat", font="TkDefaultFont")
        self.output.grid(row=8, column=0, columnspan=3, sticky="nsew")
        self.queue = Queue()
        self.ffmpeg = default_ffmpeg()
        for var in self.files:
            var.trace_add("write", self.invalidate)
        self.allowed_text.trace_add("write", self.invalidate)

    def invalidate(self, *_):
        if self.copy.instate(["!disabled"]):
            self.copy.configure(state="disabled")
            self.status.configure(text="输入已更改，请重新核验。")
            self.show("")

    def pick(self, i):
        path = filedialog.askopenfilename(title=("选择原版", "选择修订版")[i])
        if path:
            self.files[i].set(path)

    def show(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(json.dumps(self.report, indent=2))
        self.status.configure(text="已复制 JSON 报告，未包含文件路径。")

    def run(self):
        paths = [Path(v.get()) for v in self.files]
        try:
            if not all(p.is_file() for p in paths) or paths[0].samefile(paths[1]):
                raise ValueError("请选择两个不同的本地视频文件。")
            allowed = [interval(x) for x in self.allow.get().split()]
        except (OSError, ValueError, argparse.ArgumentTypeError) as exc:
            messagebox.showerror("请检查输入", str(exc))
            return
        if not shutil.which(self.ffmpeg):
            self.ffmpeg = filedialog.askopenfilename(title="请指定已安装的 FFmpeg 程序")
            if not self.ffmpeg:
                return
        self.show("")
        self.copy.configure(state="disabled")
        for widget in self.inputs:
            widget.configure(state="disabled")
        self.progress.start()
        Thread(target=self.work, args=(paths, allowed), daemon=True).start()
        self.root.after(100, self.poll)

    def work(self, paths, allowed):
        try:
            self.queue.put(("status", "正在逐帧读取原版…"))
            a = scan(paths[0], self.ffmpeg)
            self.queue.put(("status", "正在逐帧读取修订版…"))
            b = scan(paths[1], self.ffmpeg)
            self.queue.put(("result", compare(a, b, allowed)))
        except (ValueError, OSError) as exc:
            self.queue.put(("error", str(exc)))

    def poll(self):
        try:
            kind, value = self.queue.get_nowait()
        except Empty:
            self.root.after(100, self.poll)
            return
        if kind == "status":
            self.status.configure(text=value)
            self.root.after(100, self.poll)
            return
        self.progress.stop()
        for widget in self.inputs:
            widget.configure(state="normal")
        if kind == "error":
            self.status.configure(text="核验未完成，请检查输入文件和 FFmpeg 版本。")
            self.show(value)
        else:
            self.report = value
            self.copy.configure(state="normal")
            self.status.configure(text="通过，未发现计划外改动。" if value["ok"] else "未通过，请检查以下差异。")
            self.show(summary(value))


if __name__ == "__main__":
    app = tk.Tk()
    Window(app)
    app.mainloop()
