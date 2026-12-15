import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

CLAUDE = Path(__file__).resolve().parents[1] / "files" / "claude"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bar = load(CLAUDE / "statusline.py")
task = load(CLAUDE / "skills/codex/scripts/codex_task.py")


def event(used, stamp=1, pool="codex"):
    limits = dict(limit_id=pool,
                  secondary=dict(window_minutes=300, used_percent=used, resets_at=200),
                  primary=dict(window_minutes=10080, used_percent=12, resets_at=400))
    return json.dumps(dict(type="event_msg", timestamp=f"2026-01-01T00:00:0{stamp}Z",
                           payload=dict(type="token_count", rate_limits=limits)))


class StatusLine(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cache = self.home / ".claude/cache"
        self.cache.mkdir(parents=True)
        root = self.home / ".codex/sessions"
        self.day = root / "2026/01/01"
        self.day.mkdir(parents=True)
        self.file = self.day / "rollout-a.jsonl"
        self.enterContext(patch.multiple(bar, ROLLOUTS=root, CODEX_RL=self.cache / "codex-rate-limits.json"))

    def test_preference_timestamp_reverse_and_partial_tail(self):
        self.file.write_text("\n".join([event(2), event(5, 4), event(90, 6, "other"),
                                        "x" * 66000, '{"type":']), encoding="utf8")
        (self.day / "rollout-b.jsonl").write_text(event(20, 3))
        with patch.object(bar.time, "time", return_value=100):
            self.assertEqual(bar.codex_limits(), {"5h": [5, 200], "wk": [12, 400]})

    def test_cache_and_independent_expiry(self):
        self.file.write_text(event(6))
        with patch.object(bar.time, "time", return_value=100) as clock:
            self.assertEqual(bar.codex_limits()["5h"][0], 6)
            with patch.object(bar, "rollout_snapshot", side_effect=AssertionError):
                clock.return_value = 200
                self.assertEqual(bar.codex_limits(), {"wk": [12, 400]})
                clock.return_value = 400
                self.assertEqual(bar.codex_limits(), {})
            clock.return_value = 100
            stamp = self.file.stat().st_mtime_ns
            self.file.write_text(event(19))
            os.utime(self.file, ns=(stamp, stamp))
            self.assertEqual(bar.codex_limits()["5h"][0], 19)
            self.file.write_text(event(20))
            os.utime(self.file, ns=(stamp, stamp + 2000000000))
            self.assertEqual(bar.codex_limits()["5h"][0], 20)

    def test_missing_invalid_and_fallback(self):
        self.assertEqual(bar.codex_limits(), {})
        self.file.write_text(event(7, pool=None) + "\n" + event(13).replace("event_msg", "other"))
        with patch.object(bar.time, "time", return_value=100):
            self.assertEqual(bar.codex_limits()["5h"][0], 7)

    def test_wrapper_stream_and_completion(self):
        root = self.cache / "codex-sessions"
        self.enterContext(patch.multiple(task, SESSION_DIR=root, LOG_DIR=self.cache / "logs",
                                         git_status=lambda cwd: set()))
        self.enterContext(patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="abc"))
        self.enterContext(patch.object(sys, "argv", ["task", "--no-pstack", "hello"]))
        self.enterContext(patch.object(sys, "stdout", unittest.mock.Mock()))

        def state():
            return bar.read_json(next((root / "abc").glob("*.json")))

        def run(*args):
            self.assertEqual(state()["state"], "running")
            usage = dict(input_tokens=100, cached_input_tokens=40, output_tokens=10, reasoning_output_tokens=5)
            parsed = task.parse_jsonl_events([json.dumps(dict(type="turn.completed", usage=usage))], args[-1])
            self.assertEqual(state()["tokens"], 110)
            return dict(parsed, answer="ok", rc=0, stderr="")

        with patch.object(task, "run_codex", run), self.assertRaises(SystemExit) as result:
            task.main()
        self.assertEqual(result.exception.code, 0)
        self.assertEqual((state()["state"], state()["status"], state()["ctx"]), ("done", "SUCCESS", 100))
        self.assertEqual(state()["role"], "task")

    def test_newest_ten_and_resumed_thread(self):
        for i in range(11):
            path = self.day / f"rollout-{i}.jsonl"
            path.write_text(event(75, 7) if i == 0 else event(1))
            os.utime(path, (100 + i, 100 + i))
        with patch.object(bar.time, "time", return_value=100):
            self.assertEqual(bar.codex_limits()["5h"][0], 1)
            os.utime(self.day / "rollout-0.jsonl", (120, 120))
            self.assertEqual(bar.codex_limits()["5h"][0], 75)

    def test_ascii_animation(self):
        self.assertEqual(bar.FRAMES, 60)
        for cols, rows in ((20, 4), (25, 5), (28, 6)):
            frames = []
            for frame in range(bar.FRAMES):
                art = bar.black_hole(cols, rows, heat=0.4, frame=frame)
                self.assertEqual(len(art), rows)
                plain = [bar.ANSI.sub("", line) for line in art]
                for line in plain:
                    self.assertEqual(len(line), cols)
                    self.assertTrue(line.isascii() and line.isprintable())
                frames.append(plain)
            for previous, current in zip(frames, frames[1:] + frames[:1]):
                self.assertNotEqual(previous, current)

    def test_frame_cache_ticks_every_second(self):
        path = self.cache / "blackhole-frames.json"
        path.write_text(json.dumps({"v8|28x4|0.0|0": ["old"]}))
        with patch.object(bar, "BH_CACHE", path), patch.object(bar.time, "time", side_effect=[60, 61, 120]):
            first = bar.black_hole_cached(28, 4)
            self.assertEqual(first, bar.black_hole(28, 4, frame=0))
            self.assertEqual(bar.black_hole_cached(28, 4), bar.black_hole(28, 4, frame=1))
            with patch.object(bar, "black_hole", side_effect=AssertionError):
                self.assertEqual(bar.black_hole_cached(28, 4), first)

    def test_hidden_windows_refresh(self):
        pythonw = self.home / "pythonw.exe"
        pythonw.touch()
        self.enterContext(patch.object(sys, "executable", str(self.home / "python.exe")))
        self.enterContext(patch.multiple(bar, CACHE_DIR=self.cache, LOCK=self.cache / "lock",
                                         REFRESH_LOG=self.cache / "log", NO_WINDOW=0x08000000))
        self.enterContext(patch.object(bar, "os", wraps=os)).name = "nt"
        self.enterContext(patch.multiple(subprocess, create=True, STARTF_USESHOWWINDOW=1,
                                         CREATE_NEW_PROCESS_GROUP=512,
                                         STARTUPINFO=lambda: SimpleNamespace(dwFlags=4, wShowWindow=1)))
        with patch.object(subprocess, "Popen", side_effect=[OSError, None]) as spawn:
            bar.maybe_spawn_refresh(None)
        self.assertEqual(spawn.call_count, 2)
        self.assertEqual(spawn.call_args.args[0][0], str(pythonw))
        with patch.object(subprocess, "run") as run:
            bar.run_agy("usage", "--json")
        for call in [*spawn.call_args_list, run.call_args]:
            self.assertTrue(call.kwargs["creationflags"] & 0x08000000)
            si = call.kwargs["startupinfo"]
            self.assertEqual(si.dwFlags, 5)
            self.assertEqual(si.wShowWindow, 0)

    def test_refresh_interval(self):
        self.enterContext(patch.multiple(bar, CACHE_DIR=self.cache, LOCK=self.cache / "lock",
                                         REFRESH_LOG=self.cache / "log"))
        self.enterContext(patch.object(bar.time, "time", return_value=1000))
        with patch.object(bar, "agy_activity") as activity, patch.object(subprocess, "Popen") as spawn:
            for age, changed, expected in ((299, False, False), (300, False, True),
                                           (11, True, False), (12, True, True)):
                activity.return_value = 2 if changed else 1
                bar.maybe_spawn_refresh(dict(ts=1000 - age, conv_mtime=1))
                self.assertEqual(spawn.called, expected)
                spawn.reset_mock()
                bar.LOCK.unlink(missing_ok=True)

    def test_render(self):
        now = int(time.time())
        (self.cache / "agy-usage.json").write_text(json.dumps(dict(ts=now, groups=[dict(name="Gemini")])))
        for provider, model in (("agy", "Gemini 4 Neon (High)"), ("codex", "gpt-6.3-astra")):
            folder = self.cache / (provider + "-sessions") / "abc"
            folder.mkdir(parents=True)
            for i, pid in enumerate([os.getpid(), os.getpid(), -1]):
                data = dict(model=model, pid=pid, updated=i, state="running", effort="medium",
                            role="review", tokens=30000, ctx=15000)
                (folder / f"{i}.json").write_text(json.dumps(data))
        self.file.write_text(event(5).replace('"resets_at": 200', f'"resets_at": {now+3600}'))
        sample = dict(session_id="abc", model=dict(display_name="Opus 5.5"), effort=dict(level="medium"),
                      context_window=dict(used_percentage=17, context_window_size=1000000, total_input_tokens=168000),
                      rate_limits=dict(five_hour=dict(used_percentage=38, resets_at=now+10800)))
        for width in (130, 80):
            env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), COLUMNS=str(width))
            result = subprocess.run([sys.executable, "-I", "-S", bar.__file__], input=json.dumps(sample),
                                    capture_output=True, encoding="utf8", env=env, check=True, creationflags=bar.NO_WINDOW)
            rows = bar.ANSI.sub("", result.stdout).splitlines()
            self.assertEqual(len(rows), 6)
            self.assertIn("●2", rows[2])
            self.assertIn(chr(0xF062F) + " Codex", rows[-1])
            self.assertIn("gpt-6.3-astra", rows[2])
            self.assertIn("3 runs · 90k", rows[2])
            self.assertIn(" 5%", rows[-1])
            self.assertIn("n/a", rows[-1])
            self.assertEqual(len({r.index("wk") for r in rows[3:]}), 1)
            self.assertLessEqual(max(map(len, rows)), width - 4)
            self.assertEqual(max(map(len, rows)) > 95, width == 130)
