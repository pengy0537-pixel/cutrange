"""只用合成信号测试，不依赖个人素材。"""

import argparse
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from cutrange import Scan, compare, default_ffmpeg, interval, main, scan, spans


class Rules(unittest.TestCase):
    def test_spans(self):
        self.assertEqual(spans([1, 2, 3, 6, 9, 10]), [[1, 3], [6, 6], [9, 10]])
        self.assertEqual(spans([]), [])

    def test_bounds(self):
        original = Scan(video=[(0, "A")])
        self.assertTrue(compare(original, original, [interval("0:0")])["ok"])
        with self.assertRaises(ValueError):
            compare(original, original, [(0, 1)])

    def test_timing_always_matters(self):
        report = compare(Scan(video=[(0, "A")]), Scan(video=[(1, "A")]), [(0, 0)])
        self.assertFalse(report["ok"])
        self.assertEqual(report["timing_changes"], [[0, 0]])

    def test_invalid_interval(self):
        for value in ("5:3", "-2:0", "2.5", "0:"):
            with self.assertRaises(argparse.ArgumentTypeError):
                interval(value)

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(io.StringIO()):
            path = str(Path(folder) / "missing.mp4")
            self.assertEqual(main([path, path]), 2)

    def test_frame_count_and_metadata(self):
        original = Scan(video=[(0, "A")])
        self.assertFalse(compare(original, Scan(video=[(0, "A"), (1, "B")]), [])["ok"])
        revised = Scan(video=original.video, header={"#dimensions 0": "128x72"})
        self.assertFalse(compare(original, revised, [])["ok"])


FFMPEG = default_ffmpeg()


@unittest.skipUnless(shutil.which(FFMPEG), "请安装 FFmpeg 或设置 FFMPEG 环境变量")
class Media(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def sample(self, name, change=False, frequency=None):
        path = self.base / (name + ".mkv")
        args = [FFMPEG, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "color=black:size=64x48:rate=8:duration=1"]
        if frequency:
            args += ["-f", "lavfi", "-i", f"sine=frequency={frequency}:duration=1"]
        if change:
            args += ["-vf", "negate=enable='between(n,2,4)'"]
        subprocess.run(args + ["-c:v", "ffv1", "-c:a", "pcm_s16le", str(path)], check=True)
        return scan(path, FFMPEG)

    def test_changed_video(self):
        a, b = self.sample("原 片"), self.sample("局部修改", True)
        self.assertEqual(compare(a, b, [])["changed_frames"], [[2, 4]])
        self.assertTrue(compare(a, b, [(2, 4)])["ok"])
        fail = compare(a, b, [(3, 3)])
        self.assertFalse(fail["ok"])
        self.assertEqual(fail["unexpected_frames"], [[2, 2], [4, 4]])

    def test_audio(self):
        a = self.sample("原声", frequency=440)
        b = self.sample("换声", frequency=880)
        self.assertTrue(compare(a, a, [])["ok"])
        self.assertFalse(compare(a, b, [(0, 7)])["ok"])
        self.assertFalse(compare(a, self.sample("静音"), [])["ok"])


if __name__ == "__main__":
    unittest.main()
