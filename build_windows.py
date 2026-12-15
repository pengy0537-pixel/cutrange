"""在 Windows x64 上构建单文件版本。源文件和构建目录分开。"""

import hashlib
from pathlib import Path
import ssl
import subprocess
import sys
import urllib.request

from PIL import Image, ImageDraw
from cutrange import VERSION


def build():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise SystemExit("请使用 64 位 Windows 和 64 位 Python")
    base = Path(__file__).resolve().parent
    folder = base / "build"
    folder.mkdir(exist_ok=True)
    icon = Image.new("RGB", (256, 256), "#112a36")
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((38, 46, 218, 210), 26, outline="#78eed4", width=15)
    draw.polygon(((105, 90), (105, 166), (167, 128)), fill="#78eed4")
    for x in (58, 200):
        for y in (75, 121, 167):
            draw.rectangle((x-9, y, x+7, y+14), fill="#112a36")
    icon.save(folder / "cutrange.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
    openssl = folder / "OpenSSL.txt"
    ver = ssl.OPENSSL_VERSION.split()[1]
    url = f"https://raw.githubusercontent.com/openssl/openssl/openssl-{ver}/LICENSE.txt"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read()
    if b"Apache License" not in data:
        raise ValueError("下载 OpenSSL 许可失败")
    openssl.write_bytes(data)
    name = f"Cutrange-{VERSION}-Windows-x64"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noconfirm",
        "--name", name, "--icon", str(folder / "cutrange.ico"), "--noupx",
        "--specpath", str(folder), "--workpath", str(folder / "tmp"),
        "--distpath", str(base / "dist"), "--exclude-module", "imageio_ffmpeg",
        "--exclude-module", "PIL", "--add-data", f"{base / 'LICENSE'};.",
        "--add-data", f"{Path(sys.base_prefix) / 'LICENSE.txt'};.",
        "--add-data", f"{openssl};.", str(base / "cutrange_gui.pyw")], cwd=base, check=True)
    exe = base / "dist" / (name + ".exe")
    print(hashlib.sha256(exe.read_bytes()).hexdigest(), exe.name)


if __name__ == "__main__":
    build()
