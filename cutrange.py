"""逐帧检查两次导出之间是否发生了计划外的画面或音轨改动。"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

from quality import envelope, estimate_shift, quality_report, spans

VERSION = "0.2.0"


@dataclass
class Scan:
    video: list = field(default_factory=list)
    audio: list = field(default_factory=list)
    header: dict = field(default_factory=dict)
    black: list = field(default_factory=list)
    audio_bounds: tuple | None = None


def default_ffmpeg():
    if getattr(sys, "frozen", False):
        from win_runtime import find_binary
        return find_binary()
    configured = os.getenv("FFMPEG") or shutil.which("ffmpeg")
    if configured:
        return configured
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError):
        return "ffmpeg"


def scan(path, ffmpeg):
    source = Path(path).resolve(strict=True)
    if not source.is_file():
        raise ValueError("输入必须是本地文件")
    # 保留原始时间基和变帧率时间戳。音频直接比较编码包，避免二次编码。
    # 黑帧检查走独立分支，避免位深转换影响原始画面的指纹。
    filters = ("split=2[origin][qc];[qc]format=yuv444p,blackframe=amount=98:threshold=32,"
               r"metadata=mode=print:key=lavfi.blackframe.pblack:file='pipe\:2',nullsink;"
               "[origin]null")
    command = [
        ffmpeg, "-nostdin", "-v", "error", "-xerror", "-copyts", "-noautorotate",
        "-protocol_whitelist", "file", "-i", str(source),
        "-map", "0:V:0", "-map", "0:a:0?", "-map", "0:a:0?",
        "-vf", filters, "-fps_mode:v", "passthrough",
        "-enc_time_base:v", "demux", "-c:v", "rawvideo", "-c:a:0", "copy",
        "-c:a:1", "pcm_s16le",
        "-f", "framehash", "-hash", "sha256", "-",
    ]
    proc = subprocess.run(command, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip()[-1200:] or "FFmpeg 读取失败")
    result = Scan()
    result.black = [int(n) for n in re.findall(rb"(?m)^frame:(\d+)\s+pts:", proc.stderr)]
    for line in proc.stdout.decode("utf-8").splitlines():
        if line.startswith("#extradata "):
            key, _, value = line.partition(",")
            result.header[key] = value.strip()
        elif line.startswith("#"):
            key, sep, value = line.partition(":")
            if sep and (key.endswith((" 0", " 1")) or key == "#tb 2"):
                result.header[key] = value.strip()
        elif line.strip():
            stream, dts, pts, duration, *data = map(str.strip, line.split(","))
            if stream not in ("0", "1", "2") or len(data) < 2 or not re.fullmatch("[0-9a-f]{64}", data[1]):
                raise ValueError("无法识别 FFmpeg 帧校验输出")
            if stream == "2":
                # 用解码后的首尾采样时间，避免把 AAC 编码预留的静音误计为偏移。
                start = result.audio_bounds[0] if result.audio_bounds else int(pts)
                result.audio_bounds = (start, int(pts) + int(duration))
                continue
            record = ((int(dts), int(pts), int(duration)), tuple(data))
            (result.video if stream == "0" else result.audio).append(record)
    if not result.video or result.header.get("#media_type 0") != "video":
        raise ValueError("找不到可解码的视频帧")
    if result.header.get("#media_type 1") == "audio" and not (result.audio and result.audio_bounds):
        raise ValueError("音轨没有可供比较的音频包")
    return result


def analyze(current, reference=None, allowed=(), minimum=3, tolerance=80,
            strict=False, ffmpeg=None, progress=lambda text: None):
    if not reference and allowed:
        raise ValueError("可改帧段只适用于双片对比")
    if minimum < 2 or tolerance < 0:
        raise ValueError("重复帧数至少为 2，声画容差不能为负数")
    ffmpeg = ffmpeg or default_ffmpeg()
    if not ffmpeg:
        raise ValueError("请先准备 FFmpeg")
    ref = None
    shift = None
    if reference:
        progress("正在检查原版…")
        ref = scan(reference, ffmpeg)
    progress("正在逐帧检查成片…")
    output = scan(current, ffmpeg)
    report = compare(ref, output, allowed) if ref else {"ok": True}
    if ref and ref.audio and output.audio and ref.audio != output.audio:
        progress("正在比对两版声音的时间位置…")
        shift = estimate_shift(envelope(reference, ffmpeg), envelope(current, ffmpeg))
    qc = quality_report(output, ref, minimum, tolerance, shift)
    report.update(mode="compare" if ref else "inspect", quality=qc,
                  allowed_frames=list(allowed), strict_qc=strict, version=VERSION)
    if strict and qc["needs_review"]:
        report["ok"] = False
    return report


def compare(before, after, allowed):
    if any(not 0 <= start <= end < len(before.video) for start, end in allowed):
        raise ValueError("允许修改的区间超出了原片范围")
    changed, timing = [], []
    for i, (a, b) in enumerate(zip(before.video, after.video)):
        if a[1] != b[1]:
            changed.append(i)
        if a[0] != b[0]:
            timing.append(i)
    unexpected = [i for i in changed if not any(lo <= i <= hi for lo, hi in allowed)]
    fields = sorted(k[1:] for k in before.header.keys() | after.header.keys()
                    if before.header.get(k) != after.header.get(k))
    equal_length = len(before.video) == len(after.video)
    audio_equal = before.audio == after.audio
    return {
        "ok": equal_length and audio_equal and not (fields or unexpected or timing),
        "frame_counts": [len(before.video), len(after.video)],
        "changed_frames": spans(changed),
        "unexpected_frames": spans(unexpected),
        "timing_changes": spans(timing),
        "audio_packet_counts": [len(before.audio), len(after.audio)],
        "audio_packets_equal": audio_equal,
        "changed_stream_fields": fields,
    }


def interval(value):
    match = re.fullmatch(r"([0-9]+):([0-9]+)", value)
    if not match:
        raise argparse.ArgumentTypeError("请按 起始帧:结束帧 填写，例如 12:23")
    lo, hi = map(int, match.groups())
    if lo > hi:
        raise argparse.ArgumentTypeError("起始帧不能晚于结束帧")
    return lo, hi


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("before", help="单片检查的成片或双片对比的原版")
    parser.add_argument("after", nargs="?", help="可选的修订版")
    parser.add_argument("--min-repeat", type=int, default=3, help="最少连续相同帧数，默认 3")
    parser.add_argument("--sync-ms", type=int, default=80, help="声画起止时间差容限，默认 80 毫秒")
    parser.add_argument("--strict-qc", action="store_true", help="将画面或声画复看提示也视为失败")
    parser.add_argument("--allow", type=interval, action="append", default=[],
                        help="允许画面变化的帧区间，首帧从 0 算起，包含两端，可重复")
    parser.add_argument("--ffmpeg",
                        help="FFmpeg 可执行文件路径，默认读取 FFMPEG 或系统 PATH")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.after or args.before, args.before if args.after else None,
                         args.allow, args.min_repeat, args.sync_ms, args.strict_qc, args.ffmpeg)
    except (OSError, ValueError) as error:
        print(f"核验失败，{error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
