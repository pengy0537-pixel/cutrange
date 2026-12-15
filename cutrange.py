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


@dataclass
class Scan:
    video: list = field(default_factory=list)
    audio: list = field(default_factory=list)
    header: dict = field(default_factory=dict)


def default_ffmpeg():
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
    command = [
        ffmpeg, "-nostdin", "-v", "error", "-xerror", "-copyts", "-noautorotate",
        "-protocol_whitelist", "file", "-i", str(source),
        "-map", "0:V:0", "-map", "0:a:0?", "-fps_mode:v", "passthrough",
        "-enc_time_base:v", "demux", "-c:v", "rawvideo", "-c:a", "copy",
        "-f", "framehash", "-hash", "sha256", "-",
    ]
    proc = subprocess.run(command, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip() or "FFmpeg 读取失败")
    result = Scan()
    for line in proc.stdout.decode("utf-8").splitlines():
        if line.startswith("#extradata "):
            key, _, value = line.partition(",")
            result.header[key] = value.strip()
        elif line.startswith("#"):
            key, sep, value = line.partition(":")
            if sep and key.endswith((" 0", " 1")):
                result.header[key] = value.strip()
        elif line.strip():
            stream, dts, pts, duration, *data = map(str.strip, line.split(","))
            if stream not in ("0", "1") or len(data) < 2 or not re.fullmatch("[0-9a-f]{64}", data[1]):
                raise ValueError("无法识别 FFmpeg 帧校验输出")
            record = ((int(dts), int(pts), int(duration)), tuple(data))
            (result.video if stream == "0" else result.audio).append(record)
    if not result.video or result.header.get("#media_type 0") != "video":
        raise ValueError("找不到可解码的视频帧")
    if result.header.get("#media_type 1") == "audio" and not result.audio:
        raise ValueError("音轨没有可供比较的音频包")
    return result


def spans(indices):
    """将递增的帧号压缩成首尾都包含的区间。"""
    output = []
    for i in indices:
        if output and i == output[-1][1] + 1:
            output[-1][1] = i
        else:
            output.append([i, i])
    return output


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
    parser.add_argument("before", help="原片文件")
    parser.add_argument("after", help="修改后的文件")
    parser.add_argument("--allow", type=interval, action="append", default=[],
                        help="允许画面变化的帧区间，首帧从 0 算起，包含两端，可重复")
    parser.add_argument("--ffmpeg",
                        help="FFmpeg 可执行文件路径，默认读取 FFMPEG 或系统 PATH")
    args = parser.parse_args(argv)
    try:
        ffmpeg = args.ffmpeg or default_ffmpeg()
        report = compare(scan(args.before, ffmpeg), scan(args.after, ffmpeg), args.allow)
    except (OSError, ValueError) as error:
        print(f"核验失败，{error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
