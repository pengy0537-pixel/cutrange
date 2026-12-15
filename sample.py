"""用合成画面和短音符生成四秒演示片，不读取用户媒体。"""

from array import array
import math
from pathlib import Path
import subprocess
import sys
import wave


def sample_pair(folder, ffmpeg):
    """传入空的临时目录。两个文件各 96 帧，声音长度均为 4 秒。"""
    root = Path(folder)
    paths = []
    for changed in (False, True):
        stem = "revision" if changed else "original"
        path = root / (stem + ".mkv")
        sound = root / (stem + ".wav")
        if sound.exists() or path.exists():
            raise ValueError("请使用空文件夹生成示例")
        rate = 24000
        signal = array("h", [0]) * (4 * rate)
        for j, t in enumerate([0.16, 0.53, 0.91, 1.54, 1.78, 2.23, 2.81, 3.17, 3.56]):
            start = round((t + 0.16 * changed) * rate)
            freq = (440, 554, 659, 880, 494)[j % 5]
            for i in range(4560):
                amp = min(i/96, 1) * math.exp(-i/850) * (9700 if j % 3 else 14500)
                signal[start+i] = int(amp * math.sin(2*math.pi*freq*i/rate))
        if sys.byteorder == "big":
            signal.byteswap()
        with wave.open(str(sound), "wb") as f:
            f.setparams((1, 2, rate, 0, "NONE", ""))
            f.writeframes(signal.tobytes())
        scene = (
            "color=0x102831:s=480x270:r=24:d=4,"
            "drawgrid=w=30:h=30:t=1:c=0x2f4852@0.65,"
            "drawbox=x=20:y=134:w=440:h=2:c=0x3b6871:t=fill[bg];"
            "color=0x52e1bf:s=44x44:r=24:d=4,"
            "drawbox=x=8:y=8:w=28:h=28:c=0x12343b:t=4[chip];"
            "[bg][chip]overlay=x='12+4*n':y='113-68*sin(n*PI/24)'"
        )
        if changed:
            scene += (",split[a][b];[a][b]freezeframes=first=54:last=62:replace=54,"
                      "drawbox=c=black:t=fill:enable='between(n,24,25)'")
        cmd = [ffmpeg, "-v", "error", "-nostdin", "-n", "-f", "lavfi", "-i", scene,
               "-i", str(sound), "-c:v", "ffv1", "-c:a", "pcm_s16le", str(path)]
        proc = subprocess.run(cmd, capture_output=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode:
            raise ValueError(proc.stderr.decode("utf-8", "replace")[-500:])
        paths.append(path)
    return paths
