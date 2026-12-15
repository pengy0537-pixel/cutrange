# Cutrange · 成片核验

改了两行字幕，怎么确认其他镜头没变？Cutrange 会列出改动的帧号，标出连续重复和近黑画面，还能检查声音相对原版是否整体提前或滞后。

**[下载 Windows 免安装版](https://github.com/pengy0537-pixel/cutrange/releases/download/v0.2.0/Cutrange-0.2.0-Windows-x64.exe)**　·　[28 秒演示视频](https://github.com/pengy0537-pixel/cutrange/releases/download/v0.2.0/Cutrange-0.2.0-Demo.mp4)　·　[English](README.en.md)　·　[版本记录](CHANGELOG.md)　·　[反馈问题](https://github.com/pengy0537-pixel/cutrange/issues/new/choose)

## 先用四秒样片试一遍

1. 在 64 位 Windows 双击 EXE，无需安装 Python。若没有 FFmpeg，程序会询问是否下载约 31 MB 的组件，或由你指定本机程序。组件准备好后可以断网使用。
2. 点击右上角的「试用合成样片」。软件会在临时目录生成两条各 96 帧的测试片，并在检查结束后清理。
3. 试着读一次时间轴。紫色标出近黑画面，橙色标出连续相同帧，红色标出计划外变化。点「保存 JSON」可导出不含文件路径的报告。

| 预设问题 | 应看到的结果 | 如何理解 |
| --- | --- | --- |
| 短暂黑屏 | 第 24–25 帧 | 24 帧每秒的片子里，仅持续约 83 毫秒 |
| 意外定格 | 第 54–62 帧 | 共 9 帧相同，第 54 帧是参照帧，实际改变的是 55–62 |
| 音轨内容整体推后 | +160 ms | 两条音轨时长相同，仍可测出声音错位 |

![Cutrange 分析四秒合成样片的实际窗口](docs/preview.png)

## 检查自己的成片

- **单片检查**　选择「待检成片」，点击「开始核验」。检查近黑帧、连续相同帧和音频相对画面的起止时间。
- **双片对比**　再选择「参考原版」。可改帧段留空时检查整片，填入 `12:23 40:42` 就放行这两个区间的画面变化。音轨、时间戳、帧数与流参数仍会检查。
- **帧号从 0 开始，包含两端。** 如果剪辑软件第一帧编号为 1，请把起止编号都减 1。两版长度不同时，只对齐共有帧号。

「建议复看」方便人工判断有意的淡出、停顿或片尾黑场。「对比未通过」表示发现未放行的差异。整片重新有损编码可能改变几乎每帧的像素。精确比较最适合局部无损修订或保留未修改片段的工作流。

## 命令行与源码运行

需要 Python 3.10+ 和 FFmpeg，已测试 FFmpeg 7.1。可将 [FFmpeg](https://ffmpeg.org/download.html) 加入 PATH，或安装可选依赖 `python -m pip install imageio-ffmpeg==0.6.0`。窗口版另需 Tkinter。

```sh
python cutrange_gui.pyw
python cutrange.py movie.mp4 --min-repeat 3 --sync-ms 80
python cutrange.py before.mp4 after.mp4 --allow 12:23 --allow 40:42
python cutrange.py movie.mp4 --strict-qc > report.json
```

命令行支持 `--ffmpeg` 指定程序路径，或设置 `FFMPEG` 环境变量。退出码 0 表示未触发失败规则，1 表示发现未放行的变化，2 表示输入错误或处理失败。默认只把技术检查结果放在 `quality.needs_review` 中，加上 `--strict-qc` 可让需要复看的检查项也返回 1。详见[样片报告](docs/example.json)。

## 检测范围

- 读取第一条非封面视频流和第一条音轨。按解码帧序号比较 SHA-256 摘要，原音频按编码包比较。暂不全面检查字幕轨、额外音轨、色彩或旋转标签。
- 单独转换到 8 位 YUV，亮度值小于 32 的像素达到 98% 即标记近黑。连续相同默认至少 3 帧，要求解码像素完全一致。压缩噪点会影响识别。
- 音频相对画面的起止差以毫秒表示，正数为滞后。使用解码后的音轨，默认容差为 80 毫秒。无音轨时会明确标注。
- 两版音频包不同时，最多取各自开头 90 秒的短时能量，以 10 毫秒为步长，在最大 ±1 秒的范围内计算互相关，再计入两版起始时间的差值。持续静音、重复节奏、素材过短或相关性不足时可能没有可靠估计。这个量反映整体偏移，无法逐字判断口型或定位整片中的局部漂移。
- 视频在本机处理，无需上传。长片需要完整解码，内存开销随帧数和音频包数增加。请使用可信的本地文件。

## 测试、构建与参与

```sh
python -m unittest -v
```

16 项测试覆盖边界帧、黑帧、静帧、无声片、提前或延后、音频歧义、命令行退出码等。未找到 FFmpeg 会跳过媒体测试。欢迎提交可复现的 [Issue](https://github.com/pengy0537-pixel/cutrange/issues/new/choose) 或带测试的修复。分享报告前请检查内容，无需提供私人影片。

构建 Windows x64 版时，推荐在干净的 Python 3.14 虚拟环境中运行以下命令。构建过程会获取与 Python 对应的 OpenSSL 许可证，产物在 `dist` 目录。安装了 FFmpeg 或已准备缓存的电脑可以运行 EXE 加 `--self-test` 做离线自检。

```sh
python -m pip install pyinstaller==6.22.3 pillow==13.0.0
python build_windows.py
```

## 许可证与下载校验

Cutrange 源码使用 [MIT 许可证](LICENSE)。Windows 版未签名，发布页附带 SHA-256 校验文件。程序本身不捆绑 FFmpeg。用户选择自动下载时，从 [PyPI 的 imageio-ffmpeg 0.6.0](https://pypi.org/project/imageio-ffmpeg/0.6.0/) 获取指定 Windows 文件，校验压缩包及程序的 SHA-256 后缓存到 `%LOCALAPPDATA%\Cutrange`。FFmpeg 按[其自身许可](https://ffmpeg.org/legal.html)使用。点击窗口顶部版本号可查看软件许可。
