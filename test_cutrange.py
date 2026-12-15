"""只用合成信号测试，不依赖个人素材。"""

import argparse
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from cutrange import Scan, analyze, compare, default_ffmpeg, interval, main, scan, spans
from quality import estimate_shift, inspect_scan, repeated
from sample import sample_pair


class Rules(unittest.TestCase):
    def test_static_runs(self):
        frames = [(i, (1, x)) for i, x in enumerate("AABBBCCCDDDDE")]
        self.assertEqual(repeated(frames, 3), [[2, 4], [5, 7], [8, 11]])
        self.assertEqual(repeated(frames, 5), [])

    def test_invalid_parameters(self):
        for kwargs in ({"minimum": 1}, {"tolerance": -1}, {"allowed": [(0, 1)]}):
            with self.assertRaises(ValueError):
                analyze("unused", **kwargs)

    def test_no_guess_for_silence_or_repetition(self):
        for seq in ([0]*300, [0, 150, 300, 50]*80, [0]*20):
            self.assertIsNone(estimate_shift(seq, seq))

    def test_negative_shift(self):
        data = [(n**3 % 479) for n in range(340)]
        self.assertEqual(estimate_shift(data, data[12:]+[0]*12)["content_ms"], -120)

    def test_sync_boundaries(self):
        movie = Scan(video=[((0, 0, 1000), (1, "a"))], audio_bounds=(80, 1080),
                     header={"#tb 0": "1/1000", "#tb 2": "1/1000"})
        self.assertFalse(inspect_scan(movie)["needs_review"])
        self.assertTrue(inspect_scan(movie, tolerance=79)["needs_review"])
        movie.audio_bounds = (-100, 1000)
        self.assertEqual(inspect_scan(movie)["sync"]["start_ms"], -100)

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

    def test_single_clip(self):
        self.sample("短片", True)
        path = self.base / "短片.mkv"
        report = analyze(path)
        self.assertTrue(report["ok"])
        qc = report["quality"]["current"]
        self.assertEqual(qc["black_frames"], [[0, 1], [5, 7]])
        self.assertEqual(qc["repeated_frames"], [[2, 4], [5, 7]])
        self.assertEqual(qc["sync"]["status"], "no_audio")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(path), "--strict-qc"]), 1)
            self.assertEqual(main([str(path)]), 0)

    def test_demo_pair(self):
        original, revision = sample_pair(self.base, FFMPEG)
        report = analyze(revision, original)
        self.assertFalse(report["ok"])
        self.assertEqual(report["changed_frames"], [[24, 25], [55, 62]])
        qc = report["quality"]
        self.assertEqual(qc["current"]["black_frames"], [[24, 25]])
        self.assertEqual(qc["current"]["repeated_frames"], [[54, 62]])
        self.assertFalse(qc["reference"]["needs_review"])
        self.assertEqual(qc["audio_alignment"]["relative_ms"], 160)
        self.assertNotIn(str(self.base), str(report))

    def test_delayed_track(self):
        name = self.base / "延后.mkv"
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=80x60:r=20:d=1",
                        "-itsoffset", "0.2", "-f", "lavfi", "-i", "sine=duration=1",
                        "-c:v", "ffv1", "-c:a", "pcm_s16le", str(name)], check=True)
        sync = analyze(name)["quality"]["current"]["sync"]
        self.assertEqual(sync["status"], "review")
        self.assertAlmostEqual(sync["start_ms"], 200, delta=2)

    def test_audio(self):
        a = self.sample("原声", frequency=440)
        b = self.sample("换声", frequency=880)
        self.assertTrue(compare(a, a, [])["ok"])
        self.assertFalse(compare(a, b, [(0, 7)])["ok"])
        self.assertFalse(compare(a, self.sample("静音"), [])["ok"])


if __name__ == "__main__":
    unittest.main()
