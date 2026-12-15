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
CODEX_REVIEW = 'python "C:/h/.claude/skills/codex/scripts/codex_task.py" --review --cwd C:/repo --prompt-file b.md'
CODEX_INVESTIGATE = 'python "C:/h/.claude/skills/codex/scripts/codex_task.py" --investigate --cwd C:/repo --prompt-file b.md'


T0 = "2020-01-01T10:00:00.000Z"


def at(entry: dict, ts: str) -> dict:
    return entry | {"timestamp": ts}


def prompt(text: str = "do it") -> dict:
    return {"type": "user", "message": {"role": "user", "content": text}}


def side(entry: dict, ts: str) -> dict:
    return entry | {"isSidechain": True, "agentId": "a1", "timestamp": ts}


def tool_result() -> dict:
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}


BIG = "\n".join(f"line {i}" for i in range(60))  # above the gate's MIN_LINES


def call(name: str, **args) -> dict:
    if name in ("Edit", "Write") and not {"old_string", "new_string", "content"} & args.keys():
        args["content"] = BIG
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
        self.write_subagent([side(call("Bash", command=cmd), "2020-01-01T10:01:00.000Z"),
                             side(call("Bash", command=cmd), "2020-01-01T10:01:30.000Z")])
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

    def test_agent_spawn_alone_passes(self) -> None:
        out = self.run_hook([prompt(), call("Agent", subagent_type="pstack:poteto-agent", prompt="x")])
        self.assertEqual(out, "")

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
                twice = [prompt(), call("Bash", command=cmd), call("Bash", command=cmd)]
                self.assertBlocks(self.run_hook(twice), "bash: ")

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
        cmd = "echo hi > C:/repo/out.txt"
        out = self.run_hook([prompt(), call("Bash", command=cmd), call("Bash", command=cmd)])
        self.assertBlocks(out, "bash: echo hi")

    def test_small_edit_passes(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py", old_string="a", new_string="b\nc"),
                             call("Bash", command="sed -i 's/a/b/' C:/repo/b.py")])
        self.assertEqual(out, "")

    def test_lines_add_up_across_edits(self) -> None:
        half = "\n".join(["x"] * 26)
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py", old_string="a", new_string=half),
                             call("Edit", file_path="C:/repo/a.py", old_string="b", new_string=half)])
        self.assertBlocks(out, "C:/repo/a.py", "~52 lines")

    def test_three_small_files_block(self) -> None:
        out = self.run_hook([prompt()] + [call("Edit", file_path=f"C:/repo/{n}.py", old_string="a", new_string="b")
                                          for n in "xyz"])
        self.assertBlocks(out, "C:/repo/z.py")

    def test_small_sensitive_edit_blocks(self) -> None:
        for path in ["C:/u/.claude/settings.json", "C:/repo/hooks/gate.py", "C:/repo/CLAUDE.md",
                     "C:/repo/.github/workflows/ci.yml", "C:/repo/db/migrations/001.sql"]:
            with self.subTest(path=path):
                out = self.run_hook([prompt(), call("Edit", file_path=path, old_string="a", new_string="b")])
                self.assertBlocks(out, path)

    def test_small_sensitive_bash_write_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Bash", command="sed -i 's/a/b/' C:/u/.claude/rules/m.md")])
        self.assertBlocks(out, "bash: sed")

    def test_writes_through_assigned_variable_to_scratchpad_pass(self) -> None:
        for cmd in ['S="C:/u/AppData/Local/Temp/claude/s/1/scratchpad"; cat > "$S/brief.md" <<\'EOF\'\nx\nEOF',
                    "D=/tmp/w && echo x > ${D}/n.txt",
                    '$S = "C:\\x\\scratchpad"; Set-Content "$S\\b.md" "x"']:
            with self.subTest(cmd=cmd):
                twice = [prompt(), call("Bash", command=cmd), call("Bash", command=cmd)]
                self.assertEqual(self.run_hook(twice), "")

    def test_multiedit_lines_count(self) -> None:
        edits = [{"old_string": "a", "new_string": "\n".join(["x"] * 30)} for _ in range(2)]
        out = self.run_hook([prompt(), call("MultiEdit", file_path="C:/repo/a.py", edits=edits)])
        self.assertBlocks(out, "C:/repo/a.py", "~60 lines")

    def test_reassigned_or_embedded_variables_are_not_expanded(self) -> None:
        for cmd in ["S=C:/repo/app.py; cat > \"$S\" <<'EOF'\nS = \"/tmp/default\"\nEOF",
                    "F=C:/repo/a.py; echo x > \"$F\"; F=/tmp/b.txt; echo y > \"$F\"",
                    "echo 'S=/tmp/x'; echo hi > $S/a.py"]:
            with self.subTest(cmd=cmd):
                twice = [prompt(), call("Bash", command=cmd), call("Bash", command=cmd)]
                self.assertBlocks(self.run_hook(twice), "bash: ")

    def test_relative_sensitive_shell_write_blocks(self) -> None:
        for cmd in ["sed -i 's/50/500/' hooks/agy_review_gate.py", "echo x >> CLAUDE.md",
                    "echo y > .github/workflows/ci.yml", "sed -i 's/a/b/' settings.json"]:
            with self.subTest(cmd=cmd):
                self.assertBlocks(self.run_hook([prompt(), call("Bash", command=cmd)]), "bash: ")

    def test_large_heredoc_write_blocks(self) -> None:
        cmd = "cat > C:/repo/big.py <<'EOF'\n" + BIG + "\nEOF"
        self.assertBlocks(self.run_hook([prompt(), call("Bash", command=cmd)]), "bash: cat")

    def test_utf8_stdin_still_blocks(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py")], message="Á Í ”")
        self.assertBlocks(out, "C:/repo/a.py")

    def test_codex_review_clears_work(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py", new_string=BIG),
                             call("Bash", command=CODEX_REVIEW)])
        self.assertEqual(out, "")

    def test_codex_investigate_does_not_clear_work(self) -> None:
        out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py", new_string=BIG),
                             call("Bash", command=CODEX_INVESTIGATE)])
        self.assertBlocks(out, "C:/repo/a.py")

    def test_mentions_of_codex_review_do_not_clear_work(self) -> None:
        for cmd in ['git commit -m "support codex_task.py --review"',
                    "echo 'python codex_task.py --review'",
                    'python -c "import codex_task" codex_task.py --review',
                    "python check_codex_task.py --review",
                    "python check_agy_task.py --review",
                    "python codex_task.py --review --help",
                    "python --help codex_task.py --review",
                    "python codex_task.py --review --investigate x",
                    "python codex_task.py --investigate -- --review"]:
            with self.subTest(cmd=cmd):
                out = self.run_hook([prompt(), call("Edit", file_path="C:/repo/a.py", new_string=BIG),
                                     call("Bash", command=cmd)])
                self.assertBlocks(out, "C:/repo/a.py")


if __name__ == "__main__":
    unittest.main()
