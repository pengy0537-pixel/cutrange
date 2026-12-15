"""Cutrange 中文桌面版。"""

import argparse
import json
from pathlib import Path
from queue import SimpleQueue, Empty
import shutil
import sys
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from cutrange import VERSION, analyze, default_ffmpeg, interval
from sample import sample_pair
from win_runtime import download

NAVY, SEA, INK, MUTED, BG = "#112a36", "#087664", "#132f3b", "#486370", "#f0f5f6"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "TkDefaultFont"


def intervals(groups):
    return "  /  ".join(str(a) if a == b else f"{a}–{b}" for a, b in groups) or "未发现"


def offset(ms):
    return "未知" if ms is None else f"{ms:+g} ms"


def summary(report):
    qc = report["quality"]
    item = qc["current"]
    sync = item["sync"]
    lines = []
    if "frame_counts" in report:
        old, new = report["frame_counts"]
        audio = "相同" if report["audio_packets_equal"] else "有变化"
        if report["audio_packet_counts"] == [0, 0]:
            audio = "均无音轨"
        lines.extend([f"原版 {old:,} 帧    修订版 {new:,} 帧    音频包{audio}",
                      "画面变化    " + intervals(report["changed_frames"]),
                      "超出范围    " + intervals(report["unexpected_frames"])])
        if old != new:
            lines.append("帧数不同，变化区间只列出两版共有的帧号。")
        if report["timing_changes"]:
            lines.append("时间戳变化    " + intervals(report["timing_changes"]))
        if report["changed_stream_fields"]:
            lines.append("参数变化    " + "、".join(report["changed_stream_fields"]))
    else:
        lines.append(f"成片共 {item['frame_count']:,} 帧")
    lines += ["近黑画面    " + intervals(item["black_frames"]),
              "连续相同    " + intervals(item["repeated_frames"])]
    if sync["status"] == "no_audio":
        lines.append("未找到音轨，跳过声画检查。")
    else:
        lines.append(f"音频相对画面    开始 {offset(sync['start_ms'])}    结束 {offset(sync['end_ms'])}")
    align = qc.get("audio_alignment", {})
    if align.get("relative_ms") is not None:
        lines.append("声音相对原版    " + offset(align["relative_ms"]) + "    正数表示滞后")
    elif align.get("status") == "unreliable":
        lines.append("声音特征不够匹配，无法可靠估计整体偏移。")
    return "\n".join(lines)


class Window:
    def __init__(self, root):
        self.root = root
        self.queue = SimpleQueue()
        self.ffmpeg = default_ffmpeg()
        self.report = None
        self.busy = False
        root.title("Cutrange  ·  成片核验")
        root.configure(bg=BG)
        root.minsize(640, 560)
        root.geometry(f"790x{min(735, max(560, root.winfo_screenheight()-100))}")
        head = tk.Frame(root, bg=NAVY)
        head.pack(fill="x")
        tk.Label(head, text="▣  Cutrange", font=("Segoe UI", 17, "bold"),
                 fg="#78eed4", bg=NAVY).pack(side="left", padx=(23, 14), pady=12)
        tk.Button(head, text="成片核验   /   " + VERSION, font=(FONT, 10),
                  fg="white", bg=NAVY, relief="flat", cursor="hand2",
                  command=self.about).pack(side="left")
        self.inputs = []
        self.demo = self.button(head, "试用合成样片", self.example, "#245061", "white")
        self.demo.pack(side="right", padx=22)
        self.inputs.append(self.demo)
        panel = tk.Frame(root, bg=BG, padx=24, pady=14)
        panel.pack(fill="x")
        panel.columnconfigure(1, weight=1)
        self.vars = [tk.StringVar(root) for _ in range(5)]
        self.vars[3].set("3")
        self.vars[4].set("80")
        for i, name in enumerate(["待检成片", "参考原版"]):
            self.label(panel, name).grid(row=i, column=0, sticky="w", pady=4)
            box = self.entry(panel, i)
            box.grid(row=i, column=1, sticky="ew", padx=12, ipady=5)
            button = self.button(panel, "选择文件" if not i else "选填原版", lambda n=i: self.pick(n))
            button.grid(row=i, column=2, pady=3)
            self.inputs.append(button)
        self.label(panel, "可改帧段").grid(row=2, column=0, sticky="w")
        self.entry(panel, 2).grid(row=2, column=1, sticky="ew", padx=12, ipady=5)
        clear = self.button(panel, "清空输入", self.clear)
        clear.grid(row=2, column=2, pady=3)
        self.inputs.append(clear)
        self.label(panel, "只选成片即可单独检查。双片对比可填 12:23 40:42，帧号从 0 起，包含两端。", True).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(4, 10))
        controls = tk.Frame(panel, bg=BG)
        controls.grid(row=4, column=0, columnspan=3, sticky="ew")
        for i, title, unit in [(3, "连续相同", "帧"), (4, "声画容差", "毫秒")]:
            self.label(controls, title).pack(side="left")
            self.entry(controls, i, 5).pack(side="left", padx=7, ipady=4)
            self.label(controls, unit, True).pack(side="left", padx=(0, 15))
        self.start = self.button(controls, "开始核验  →", self.run, SEA, "white")
        self.start.pack(side="right")
        self.inputs.append(self.start)
        self.progress = ttk.Progressbar(root, mode="indeterminate")
        self.progress.pack(fill="x", padx=24)
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=24, pady=(10, 5))
        self.status = self.label(bar, "准备就绪  ·  仅在本机分析")
        self.status.pack(side="left")
        self.copy = self.button(bar, "复制报告", self.copy_report)
        self.copy.pack(side="right", padx=(8, 0))
        self.save = self.button(bar, "保存 JSON", self.save_report)
        self.save.pack(side="right")
        self.timeline = tk.Canvas(root, bg="white", height=88, highlightthickness=0)
        self.timeline.pack(fill="x", padx=24)
        self.timeline.bind("<Configure>", self.paint)
        result = tk.Frame(root, bg="white")
        result.pack(fill="both", expand=True, padx=24, pady=(2, 16))
        scroll = ttk.Scrollbar(result)
        scroll.pack(side="right", fill="y")
        self.output = tk.Text(result, width=48, height=6, padx=16, pady=10, wrap="word",
                              spacing3=4, relief="flat", fg=INK, bg="white", font=(FONT, 10),
                              yscrollcommand=scroll.set)
        self.output.pack(fill="both", expand=True)
        scroll.configure(command=self.output.yview)
        self.reset()
        for v in self.vars:
            v.trace_add("write", self.reset)

    def about(self):
        window = tk.Toplevel(self.root)
        window.title("关于 Cutrange")
        pane = tk.Text(window, width=76, height=30, wrap="word", padx=14, pady=12)
        scroll = ttk.Scrollbar(window, command=pane.yview)
        pane.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        pane.pack(fill="both", expand=True)
        pane.insert("end", f"Cutrange {VERSION}\n\n视频在本机处理。FFmpeg 需单独提供，按其自身许可使用。\n\n")
        for name in ("LICENSE", "LICENSE.txt", "OpenSSL.txt"):
            path = Path(__file__).parent / name
            if path.is_file():
                pane.insert("end", path.read_text(encoding="utf-8", errors="replace")+"\n\n")
        pane.configure(state="disabled")

    def label(self, parent, text, small=False):
        return tk.Label(parent, text=text, bg=BG, fg=MUTED if small else INK,
                        font=(FONT, 9 if small else 10, "normal" if small else "bold"))

    def button(self, parent, text, action, bg="#dce9ec", color=INK):
        return tk.Button(parent, text=text, font=(FONT, 10), command=action, bg=bg, fg=color,
                         padx=13, pady=5, relief="flat", cursor="hand2", activebackground="#b5e7dc")

    def entry(self, parent, i, width=24):
        widget = tk.Entry(parent, width=width, textvariable=self.vars[i], font=(FONT, 10),
                          bg="white", fg=INK, relief="flat", highlightthickness=1,
                          highlightbackground="#cbdadc", highlightcolor=SEA)
        self.inputs.append(widget)
        return widget

    def clear(self):
        for v in self.vars[:3]:
            v.set("")

    def reset(self, *_):
        self.report = None
        self.status.config(text="准备就绪  ·  仅在本机分析", fg=INK)
        self.show("试用合成样片，可查看黑帧、定格和声音滞后的示例。\n提示只供复看，正常的淡出与静帧也可能被标记。")
        for b in (self.copy, self.save):
            b.config(state="disabled")
        self.paint()

    def paint(self, event=None):
        canvas = self.timeline
        canvas.delete("all")
        width = max(120, canvas.winfo_width() - 18)
        item = self.report["quality"]["current"] if self.report else {}
        total = item.get("frame_count", 1)
        rows = [("近黑画面", item.get("black_frames", []), "#8757ce"),
                ("连续相同", item.get("repeated_frames", []), "#df9028"),
                ("超出范围", (self.report or {}).get("unexpected_frames", []), "#cf4647")]
        for i, (name, groups, color) in enumerate(rows):
            y = 18 + i * 26
            canvas.create_text(16, y, anchor="w", text=name, fill=INK, font=(FONT, 9))
            canvas.create_rectangle(94, y-4, width, y+4, fill="#e7eff1", width=0)
            previous = -10
            for a, b in groups:
                left = int(94+(width-94)*a/total)
                right = max(left+2, int(94+(width-94)*(b+1)/total))
                if right > previous:
                    canvas.create_rectangle(left, y-5, right, y+5, fill=color, width=0)
                    previous = right

    def pick(self, i):
        path = filedialog.askopenfilename(title=("选择待检成片", "选择参考原版")[i])
        if path:
            self.vars[i].set(path)

    def show(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.configure(state="disabled")

    def export(self):
        return json.dumps(self.report, ensure_ascii=False, indent=2)

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.export())
        self.status.config(text="已复制报告  ·  不含文件路径", fg=SEA)

    def save_report(self):
        name = filedialog.asksaveasfilename(defaultextension=".json", initialfile="cutrange.json",
                                            filetypes=[("JSON 报告", "*.json")])
        if name:
            try:
                target = Path(name)
                if target.suffix.lower() != ".json" or any(
                    v.get() and target.exists() and target.samefile(v.get()) for v in self.vars[:2]):
                    raise ValueError("请选择单独的 JSON 文件")
                target.write_text(self.export()+"\n", encoding="utf-8")
                self.status.config(text="已保存报告", fg=SEA)
            except (ValueError, OSError) as error:
                messagebox.showerror("保存失败", str(error))

    def example(self):
        self.run(True)

    def run(self, demo=False):
        if self.busy:
            return
        current, ref, spec, repeat, sync = [v.get().strip().strip('"') for v in self.vars]
        try:
            if demo:
                args = (None, None, [], 3, 80)
            else:
                if not Path(current).is_file() or (ref and not Path(ref).is_file()):
                    raise ValueError("请选择完整的本地视频文件")
                if ref and Path(current).samefile(ref):
                    raise ValueError("请使用两个不同的文件")
                if not repeat.isdecimal() or not sync.isdecimal():
                    raise ValueError("重复帧数和容差需要填写整数")
                args = (current, ref, [interval(x) for x in spec.split()], int(repeat), int(sync))
        except (ValueError, OSError, argparse.ArgumentTypeError) as exc:
            messagebox.showerror("请检查输入", str(exc))
            return
        if not self.ffmpeg or not shutil.which(self.ffmpeg):
            answer = messagebox.askyesnocancel("准备 FFmpeg",
                "需要 FFmpeg 才能读视频。选择“是”从 PyPI 下载约 31 MB 并校验，"
                "“否”可选择已有的 ffmpeg.exe。视频不会上传。")
            if answer is None:
                return
            self.ffmpeg = None if answer else filedialog.askopenfilename(title="选择 FFmpeg 可执行文件")
            if not answer and not self.ffmpeg:
                return
        self.reset()
        self.busy = True
        self.show("正在分析，输入文件保持不变。")
        self.status.config(text="正在准备…")
        for widget in self.inputs:
            widget.configure(state="disabled")
        self.progress.start()
        Thread(target=self.work, args=(demo, args), daemon=True).start()
        self.root.after(75, self.poll)

    def work(self, demo, args):
        def update(text):
            self.queue.put(("status", text))
        try:
            if not self.ffmpeg:
                update("正在连接 PyPI…")
                self.ffmpeg = download(update)
            if demo:
                update("正在生成四秒合成样片…")
                with tempfile.TemporaryDirectory() as temp:
                    a, b = sample_pair(temp, self.ffmpeg)
                    report = analyze(b, a, ffmpeg=self.ffmpeg, progress=update)
                    report["demo"] = True
            else:
                report = analyze(*args, ffmpeg=self.ffmpeg, progress=update)
            self.queue.put(("result", report))
        except Exception as exc:
            self.queue.put(("error", str(exc)))

    def poll(self):
        while True:
            try:
                kind, value = self.queue.get_nowait()
            except Empty:
                self.root.after(75, self.poll)
                return
            if kind != "status":
                break
            self.status.configure(text=value)
        self.progress.stop()
        self.busy = False
        for widget in self.inputs:
            widget.configure(state="normal")
        if kind == "error":
            self.status.configure(text="检查未完成", fg="#b64036")
            self.show(value)
            return
        self.report = value
        if value.get("demo"):
            text, color = "合成样片  ·  请复看下方标记", SEA
        elif not value["ok"]:
            text, color = "对比未通过  ·  检出计划外差异", "#b64036"
        elif value["quality"]["needs_review"]:
            text, color = "建议复看标记位置", "#995411"
        else:
            text, color = "检查完成  ·  未见异常标记", SEA
        self.status.config(text=text, fg=color)
        self.show(summary(value))
        self.paint()
        for b in (self.copy, self.save):
            b.config(state="normal")


def self_test():
    """打包后在无控制台环境中检查 GUI、合成样片、解码和报告。"""
    root = tk.Tk()
    root.withdraw()
    app = Window(root)
    if not app.ffmpeg or not shutil.which(app.ffmpeg):
        return 2
    app.example()
    result = [1]

    def check():
        if app.busy:
            root.after(100, check)
            return
        if app.report:
            q = app.report["quality"]
            if (q["current"]["black_frames"] == [[24, 25]]
                    and q["current"]["repeated_frames"] == [[54, 62]]
                    and q["audio_alignment"].get("relative_ms") == 160):
                result[0] = 0
        root.quit()
    root.after(100, check)
    root.after(60000, root.quit)
    root.mainloop()
    root.destroy()
    return result[0]


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(self_test())
    app = tk.Tk()
    Window(app)
    app.mainloop()
