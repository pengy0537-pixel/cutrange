"""Windows 单文件版可选的本地 FFmpeg 准备步骤。"""

import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile

URL = ("https://files.pythonhosted.org/packages/2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/"
       "imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl")
WHEEL_HASH = "02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a"
BINARY_HASH = "2ce797a0f88d7f067180338fb227f7b1928ea727bd9a4d7a1d022f7c52af71a3"
MEMBER = "imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe"


def cache_path():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Cutrange" / "ffmpeg-7.1.exe"


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            value.update(block)
    return value.hexdigest()


def find_binary():
    path = cache_path()
    if path.is_file() and digest(path) == BINARY_HASH:
        return str(path)
    configured = os.environ.get("FFMPEG")
    if configured and Path(configured).is_absolute() and Path(configured).is_file():
        return configured
    return shutil.which("ffmpeg.exe")


def download(progress):
    """只访问固定版本的 PyPI 文件，整包和指定成员校验均通过后再放入缓存。"""
    target = cache_path()
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        wheel = Path(directory) / "runtime.whl"
        binary = Path(directory) / "ffmpeg.exe"
        total = 0
        with urllib.request.urlopen(URL, timeout=35) as reply, wheel.open("wb") as out:
            if reply.geturl() != URL:
                raise ValueError("下载地址变化，请手动指定 FFmpeg")
            while block := reply.read(256*1024):
                total += len(block)
                if total > 31246824:
                    raise ValueError("下载长度异常")
                out.write(block)
                progress(f"正在准备 FFmpeg    {total/1000000:.1f} / 31.2 MB")
        if digest(wheel) != WHEEL_HASH:
            raise ValueError("下载校验失败，请重试或选择本机 FFmpeg")
        with zipfile.ZipFile(wheel) as archive, archive.open(MEMBER) as src, binary.open("wb") as out:
            shutil.copyfileobj(src, out)
        if digest(binary) != BINARY_HASH:
            raise ValueError("FFmpeg 文件校验失败")
        os.replace(binary, target)
    return str(target)
