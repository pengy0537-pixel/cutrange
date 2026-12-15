"""对成片作本地技术检查，所有帧区间从 0 开始，包含两端。"""

from array import array
from fractions import Fraction
import math
from pathlib import Path
import subprocess
import sys


def spans(indices):
    result = []
    for i in indices:
        if result and i == result[-1][1] + 1:
            result[-1][1] = i
        else:
            result.append([i, i])
    return result


def repeated(video, minimum):
    """用游程记录连续相同的解码帧。计数包含第一帧。"""
    start = 0
    runs = []
    for i in range(1, len(video) + 1):
        if i == len(video) or video[i][1][:2] != video[start][1][:2]:
            if i - start >= minimum:
                runs.append([start, i - 1])
            start = i
    return runs


def sync_info(scan, tolerance):
    if scan.audio_bounds is None:
        return {"status": "no_audio", "start_ms": None, "end_ms": None}
    ticks = Fraction(scan.header["#tb 0"])
    samples = Fraction(scan.header["#tb 2"])
    first, last = scan.audio_bounds
    start = 1000 * (first * samples - scan.video[0][0][1] * ticks)
    _, pts, duration = scan.video[-1][0]
    end = 1000 * (last * samples - (pts + duration) * ticks) if duration > 0 else None
    bad = abs(start) > tolerance or (end is not None and abs(end) > tolerance)
    return {
        "status": "review" if bad else ("ok" if end is not None else "partial"),
        "start_ms": round(float(start), 2),
        "end_ms": round(float(end), 2) if end is not None else None,
    }


def inspect_scan(scan, minimum=3, tolerance=80):
    if minimum < 2 or tolerance < 0:
        raise ValueError("重复帧数至少为 2，声画容差不能为负数")
    black = spans(scan.black)
    duplicates = repeated(scan.video, minimum)
    sync = sync_info(scan, tolerance)
    return {
        "frame_count": len(scan.video),
        "black_frames": black,
        "repeated_frames": duplicates,
        "sync": sync,
        "needs_review": bool(black or duplicates or sync["status"] in ("review", "partial")),
    }


def envelope(path, ffmpeg):
    """转为每 10 ms 一个短时能量值。最多读开头 90 秒，原始音频不落盘。"""
    args = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist",
            "file", "-i", str(Path(path).resolve(strict=True)), "-map", "0:a:0",
            "-t", "90", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    p = subprocess.run(args, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode:
        raise ValueError("无法读取音频包络，请检查第一条音轨")
    pcm = array("h", p.stdout)
    if sys.byteorder == "big":
        pcm.byteswap()
    return [math.sqrt(sum(x*x for x in pcm[i:i+80]) / 80)
            for i in range(0, len(pcm)-79, 80)]


def estimate_shift(a, b):
    """归一化互相关，正值表示修订版内容较晚。周期性强或变化太小则放弃估计。"""
    n = min(len(a), len(b))
    if n < 100:
        return None
    radius = min(100, n // 3)
    scores = {}
    for lag in range(-radius, radius + 1):
        length = n - abs(lag)
        x = a[max(0, -lag):max(0, -lag)+length]
        y = b[max(0, lag):max(0, lag)+length]
        sx, sy = sum(x), sum(y)
        vx = sum(t*t for t in x) - sx*sx/length
        vy = sum(t*t for t in y) - sy*sy/length
        if min(vx, vy) < length*25:
            continue
        scores[lag] = (sum(l*r for l, r in zip(x, y)) - sx*sy/length) / math.sqrt(vx*vy)
    if not scores:
        return None
    peak = max(scores, key=scores.get)
    alternative = max((s for k, s in scores.items() if abs(k-peak) > 4), default=-1)
    if scores[peak] < 0.8 or scores[peak]-alternative < 0.06:
        return None
    return {"content_ms": peak*10, "correlation": round(min(1.0, scores[peak]), 3)}


def quality_report(after, before=None, minimum=3, tolerance=80, shift=None):
    current = inspect_scan(after, minimum, tolerance)
    result = {
        "min_repeat": minimum,
        "sync_tolerance_ms": tolerance,
        "current": current,
        "needs_review": current["needs_review"],
    }
    if before is not None:
        ref = inspect_scan(before, minimum, tolerance)
        result["reference"] = ref
        status = "unreliable"
        if not before.audio or not after.audio:
            status = "no_audio"
        elif before.audio == after.audio:
            status = "identical"
            shift = {"content_ms": 0}
        elif shift is not None:
            status = "estimated"
        detail = {"status": status}
        if status in ("identical", "estimated"):
            delay = (current["sync"]["start_ms"] - ref["sync"]["start_ms"]
                     + shift["content_ms"])
            detail.update(shift, relative_ms=round(delay, 2))
            if abs(delay) > tolerance:
                result["needs_review"] = True
        result["audio_alignment"] = detail
    return result
