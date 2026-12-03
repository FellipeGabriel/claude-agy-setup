"""Tests for the Stop hook files/claude/hooks/agy_review_gate.py, run as Claude Code runs it."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "files" / "claude" / "hooks" / "agy_review_gate.py"
REVIEW = 'python "C:/h/.claude/skills/agy/scripts/agy_task.py" --review --cwd C:/repo --prompt-file b.md'


T0 = "2020-01-01T10:00:00.000Z"


def at(entry: dict, ts: str) -> dict:
    return entry | {"timestamp": ts}


def prompt(text: str = "do it") -> dict:
    return {"type": "user", "message": {"role": "user", "content": text}}


def side(entry: dict, ts: str) -> dict:
    return entry | {"isSidechain": True, "agentId": "a1", "timestamp": ts}


def tool_result() -> dict:
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}


def call(name: str, **args) -> dict:
    return {"type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "x", "name": name, "input": args}]}}


class ReviewGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.transcript = Path(self._tmp.name) / "t.jsonl"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_subagent(self, entries: list, name: str = "agent-a1", mtime: float | None = None) -> None:
        folder = self.transcript.with_suffix("") / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
        if mtime is not None:
            os.utime(path, (mtime, mtime))

    def run_hook(self, entries: list | None = None, raw: str | None = None, active: bool = False,
                 message: str = "done"):
        if raw is None:
            raw = "\n".join(json.dumps(e) for e in entries) + "\n"
        self.transcript.write_text(raw, encoding="utf-8")
        event = {"session_id": "s", "transcript_path": str(self.transcript), "cwd": "C:/repo",
                 "stop_hook_active": active, "last_assistant_message": message}
        proc = subprocess.run([sys.executable, "-I", "-S", str(HOOK)],
                              input=json.dumps(event, ensure_ascii=False).encode("utf-8"),
                              capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        return proc.stdout.decode("utf-8")

    def assertBlocks(self, out: str, *paths: str) -> None:
        verdict = json.loads(out)
        self.assertEqual(verdict["decision"], "block")
        for p in paths:
            self.assertIn(p, verdict["reason"])
        self.assertIn("--review", verdict["reason"])

    def test_edit_without_review_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"),
                             tool_result(), call("Write", file_path="C:/repo/b.py")])
        self.assertBlocks(out, "C:/repo/a.py", "C:/repo/b.py")

    def test_edit_with_review_passes(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"),
                             call("PowerShell", command=REVIEW)])
        self.assertEqual(out, "")

    def test_stop_hook_active_passes(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py")], active=True)
        self.assertEqual(out, "")

    def test_no_edits_passes(self) -> None:
        out = self.run_hook([prompt(), call("Read", file_path="C:/repo/a.py"),
                             call("Bash", command="ls")])
        self.assertEqual(out, "")

    def test_temp_and_memory_edits_pass(self) -> None:
        out = self.run_hook([
            prompt(),
            call("Write", file_path="C:\\Users\\u\\AppData\\Local\\Temp\\x.py"),
            call("Write", file_path="C:/x/scratchpad/notes.md"),
            call("Edit", file_path="C:/Users/u/.claude/projects/C--Users-u/memory/MEMORY.md"),
        ])
        self.assertEqual(out, "")

    def test_garbage_transcript_passes(self) -> None:
        self.assertEqual(self.run_hook(raw="not json\n{broken\n\x00\x01"), "")

    def test_missing_transcript_passes(self) -> None:
        self._tmp.cleanup()
        event = json.dumps({"transcript_path": str(self.transcript), "stop_hook_active": False})
        proc = subprocess.run([sys.executable, "-I", "-S", str(HOOK)], input=event,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_tool_result_does_not_reset_turn(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"), tool_result()])
        self.assertBlocks(out, "C:/repo/a.py")

    def test_new_prompt_resets_turn(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"), prompt("thanks")])
        self.assertEqual(out, "")

    def test_review_in_earlier_turn_does_not_count(self) -> None:
        out = self.run_hook([prompt(), call("Bash", command=REVIEW), prompt("more"),
                             call("Edit", file_path="C:/repo/a.py")])
        self.assertBlocks(out, "C:/repo/a.py")

    def test_sidechain_lines_in_main_transcript_count(self) -> None:
        line = call("Edit", file_path="C:/repo/sub.py") | {"isSidechain": True}
        self.assertBlocks(self.run_hook([prompt(), line]), "C:/repo/sub.py")

    def test_lists_at_most_eight_files(self) -> None:
        out = self.run_hook([prompt()] + [call("Edit", file_path=f"C:/repo/f{i}.py") for i in range(10)])
        reason = json.loads(out)["reason"]
        self.assertIn("f7.py", reason)
        self.assertNotIn("f8.py", reason)
        self.assertIn("2 more", reason)

    def test_subagent_bash_heredoc_write_blocks(self) -> None:
        cmd = "python - <<'EOF'\nfrom pathlib import Path\nPath('C:/repo/a.py').write_text('x')\nEOF"
        self.write_subagent([side(call("Bash", command=cmd), "2020-01-01T10:01:00.000Z")])
        out = self.run_hook([at(prompt(), T0)])
        self.assertBlocks(out, "bash: python -")

    def test_subagent_edit_blocks(self) -> None:
        self.write_subagent([side(call("Edit", file_path="C:/repo/s.py"), "2020-01-01T10:01:00.000Z")])
        self.assertBlocks(self.run_hook([at(prompt(), T0)]), "C:/repo/s.py")

    def test_subagent_review_clears_main_work(self) -> None:
        self.write_subagent([side(call("Bash", command=REVIEW), "2020-01-01T10:02:00.000Z")])
        out = self.run_hook([at(prompt(), T0),
                             at(call("Edit", file_path="C:/repo/a.py"), "2020-01-01T10:01:00.000Z")])
        self.assertEqual(out, "")

    def test_old_subagent_file_is_ignored(self) -> None:
        self.write_subagent([side(call("Edit", file_path="C:/repo/old.py"), "2019-12-31T10:00:00.000Z")],
                            mtime=1577786400)  # 2019-12-31T10:00Z
        self.assertEqual(self.run_hook([at(prompt(), T0)]), "")

    def test_old_lines_in_fresh_subagent_file_are_ignored(self) -> None:
        self.write_subagent([side(call("Edit", file_path="C:/repo/old.py"), "2019-12-31T10:00:00.000Z")])
        self.assertEqual(self.run_hook([at(prompt(), T0)]), "")

    def test_delegating_agent_spawn_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Agent", subagent_type="pstack:poteto-agent", prompt="x")])
        self.assertBlocks(out, "subagent pstack:poteto-agent")

    def test_explore_spawn_passes(self) -> None:
        out = self.run_hook([prompt(), call("Agent", subagent_type="Explore", prompt="find x")])
        self.assertEqual(out, "")

    def test_injected_user_lines_do_not_reset_turn(self) -> None:
        injected = [
            {"type": "user", "message": {"content": "<task-notification>agent done</task-notification>"}},
            {"type": "user", "isMeta": True, "message": {"content": [{"type": "text", "text": "skill body"}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "x", "content": "ok"},
                {"type": "text", "text": "<system-reminder>r</system-reminder>"}]}},
            {"type": "user", "message": {"content": "<system-reminder>r</system-reminder>"}},
        ]
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py")] + injected)
        self.assertBlocks(out, "C:/repo/a.py")

    def test_edit_review_edit_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"), call("Bash", command=REVIEW),
                             call("Edit", file_path="C:/repo/b.py")])
        self.assertBlocks(out, "C:/repo/b.py", "--resume")
        self.assertNotIn("C:/repo/a.py", json.loads(out)["reason"])

    def test_bash_writes_to_exempt_paths_pass(self) -> None:
        out = self.run_hook([prompt(),
                             call("Bash", command="echo x > C:/x/scratchpad/n.md 2>/dev/null"),
                             call("Bash", command="cat > /tmp/a.txt <<'EOF'\nhi > there\nEOF"),
                             call("PowerShell", command="Set-Content C:\\Users\\u\\AppData\\Local\\Temp\\a.txt 'x'"),
                             call("Bash", command="python -c \"open('C:/u/Temp/o.txt','w').write('x')\""),
                             call("Bash", command="grep -i foo C:/repo/a.py 2>&1 | head")])
        self.assertEqual(out, "")

    def test_bash_writes_to_repo_block(self) -> None:
        for cmd in ["sed -i 's/a/b/' C:/repo/a.py", "echo x >> notes.txt", "rm C:/repo/a.py",
                    "perl -pi -e 's/a/b/' a.py", "git diff | tee C:/repo/d.txt",
                    "Get-Content a | Out-File C:/repo/b.txt"]:
            with self.subTest(cmd=cmd):
                self.assertBlocks(self.run_hook([prompt(), call("Bash", command=cmd)]), "bash: ")

    def test_review_with_redirect_is_not_work(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"),
                             call("Bash", command=REVIEW + " > out.txt 2>&1")])
        self.assertEqual(out, "")

    def test_mentions_of_review_do_not_clear_work(self) -> None:
        for cmd in ['git commit -m "enforce agy_task.py --review"',
                    "grep -- --review agy_task.py",
                    "cat > C:/x/scratchpad/b.md <<'EOF'\npython agy_task.py --review --cwd C:/repo\nEOF",
                    "echo 'python agy_task.py --review'",
                    "ls  # python agy_task.py --review",
                    'python -c "import agy_task" agy_task.py --review']:
            with self.subTest(cmd=cmd):
                out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"), call("Bash", command=cmd)])
                self.assertBlocks(out, "C:/repo/a.py")

    def test_real_review_invocation_clears_work(self) -> None:
        real = ('python -I C:/Users/x/.claude/skills/agy/scripts/agy_task.py --review --cwd C:/repo '
                '--prompt-file C:/tmp/b.md > C:/repo/out.txt 2>&1; echo "exit=$?"')
        two_line = ('{ echo "goal: x > y"; git diff; } > C:/Users/u/AppData/Local/Temp/b.md\n'
                    'FOO=1 "C:/Py/python.exe" -X utf8 "C:/h/agy_task.py" --review --prompt-file b.md')
        for cmd in [real, two_line, REVIEW]:
            with self.subTest(cmd=cmd):
                out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py"), call("Bash", command=cmd)])
                self.assertEqual(out, "")

    def test_quoted_gt_is_not_a_redirect(self) -> None:
        for cmd in ['python -c "print(len(x) > 0)"', 'grep "a > b" file.py', "git log --format='> %s'",
                    '{ echo "goal: x > y"; git diff; } > C:/Users/u/AppData/Local/Temp/b.md']:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.run_hook([prompt(), call("Bash", command=cmd)]), "")

    def test_plain_redirect_to_repo_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Bash", command="echo hi > C:/repo/out.txt")])
        self.assertBlocks(out, "bash: echo hi")

    def test_utf8_stdin_still_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py")], message="Á Í ”")
        self.assertBlocks(out, "C:/repo/a.py")


if __name__ == "__main__":
    unittest.main()
