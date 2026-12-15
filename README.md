# Cutrange · 成片核验

只改了三帧字幕，怎么确认整条片子的其他部分还和上一版一样？

Cutrange 在本地比较两次视频导出。填入允许改动的帧段，它会列出区间外发生变化的帧，并独立检查帧数、时间戳、音频包和部分流参数。适合局部修片、换镜头、补字幕后的交付检查。

[下载源码 ZIP](https://github.com/pengy0537-pixel/cutrange/archive/refs/heads/main.zip) · [报告问题](https://github.com/pengy0537-pixel/cutrange/issues) · [MIT 许可证](LICENSE)

## 快速使用

准备 Python 3.10 或更新版本，推荐 FFmpeg 7.1 或更新版本。可从 [FFmpeg 下载页](https://ffmpeg.org/download.html) 获取程序并加入 PATH，也可以运行以下命令安装带 FFmpeg 的可选依赖。

```sh
python -m pip install imageio-ffmpeg
```

命令行版只需要 Python 标准库和 FFmpeg。窗口版另需要 Tkinter。在项目目录中运行以下命令，Windows 也可以直接双击 `cutrange_gui.pyw`。

```sh
python cutrange_gui.pyw
```

1. 选择原版和修订版。
2. 第一次检查可以留空，查看全部差异。已经知道计划中的改动时，在“可改帧段”填入例如 `12:23 40:42`。
3. 点击“开始核验”。需要交给同事时，点“复制报告”即可取得不含路径的 JSON。

**从第 0 帧开始计数，区间包含两端。** 例如 `12:23` 允许 12 帧改变。如果剪辑软件把第一帧标为 1，请把起止帧号各减 1。

## 命令行

```sh
python cutrange.py before.mp4 after.mp4 --allow 12:23 --allow 40:42
```

可通过 `--ffmpeg` 指定可执行文件。默认依次尝试环境变量 `FFMPEG`、系统 PATH 和已安装的 `imageio-ffmpeg`。省略 `--allow` 时，任何画面差异都会使核验失败。允许区间内没有变化也能通过。

| 退出码 | 含义 |
| --- | --- |
| 0 | 所有检查项通过 |
| 1 | 发现计划外改动，标准输出包含 JSON 报告 |
| 2 | 参数错误、找不到程序或媒体读取失败，详见标准错误 |

## 用一秒钟的样片复现

在装有 FFmpeg 的空目录下运行前两条命令，生成两段各 8 帧的无损视频。将脚本放在同一目录，运行最后两条命令。示例里的 `-n` 可防止覆盖同名文件。

```sh
ffmpeg -n -v error -f lavfi -i "color=black:size=64x48:rate=8:duration=1" -c:v ffv1 before.mkv
ffmpeg -n -v error -i before.mkv -vf "negate=enable='between(n,2,4)'" -c:v ffv1 after.mkv
python cutrange.py before.mkv after.mkv --allow 3:3
python cutrange.py before.mkv after.mkv --allow 2:4
```

第一次只允许第 3 帧变化，报告中的 `changed_frames` 为 `[[2,4]]`，`unexpected_frames` 为 `[[2,2],[4,4]]`，退出码为 1。第二次允许第 2 到 4 帧变化，退出码为 0。

## 结果的边界

- 只取第一条非封面视频流和第一条音轨。字幕轨、额外音轨、色彩标签和旋转元数据等没有全面覆盖。
- 用 FFmpeg 的 framehash 输出逐帧比较解码后的像素摘要，音频按编码包比较。整片重新有损编码可能造成大量差异，即使肉眼看不出来。两版都没有音轨时，音频包数量为零。
- 用帧序号对齐。增删帧会导致帧数检查失败，差异区间仅覆盖两版共有的帧号。时间基、部分流参数或音频包变化都会单独导致失败。
- 核验只读取输入文件。请使用可信的本地视频。长片需要完整解码两次导出，内存占用随帧数和音频包数增加。

## 测试和反馈

```sh
python -m unittest -v
```

测试会在临时目录合成视频和音频。如果未找到 FFmpeg，媒体测试会跳过。提交问题时请附上操作系统、Python 与 FFmpeg 版本、可复现的命令和预期结果。尽量使用合成样片，分享报错前请去掉本地路径和私人信息。

## 许可证

Cutrange 源码采用 [MIT 许可证](LICENSE)。FFmpeg 需另行安装，遵循其自身许可证。
