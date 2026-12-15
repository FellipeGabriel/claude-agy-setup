"""End-to-end tests for install.py against a temp home whose path contains a space."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

INSTALL = Path(__file__).resolve().parent.parent / "install.py"


def install(home: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(INSTALL), "--home", str(home), "--skip-external", *extra],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=300,
    )


def gate_entries(settings: dict) -> list:
    return [e for e in settings["hooks"]["Stop"]
            if any("agy_review_gate.py" in h["command"] for h in e["hooks"])]


class InstallTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="agy install ")
        self.home = Path(self._tmp.name) / "test home"
        self.home.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def assertOk(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL", proc.stdout, proc.stdout)

    def test_dry_run_creates_nothing(self) -> None:
        proc = install(self.home, "--dry-run")
        self.assertOk(proc)
        self.assertEqual(list(self.home.rglob("*")), [])

    def test_merges_existing_settings(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        seed = {
            "theme": "dark",
            "enabledPlugins": None,
            "extraKnownMarketplaces": {"other": {"source": {"source": "github", "repo": "x/y"}}},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "other-stop-hook"}]}]},
        }
        settings.write_text("\ufeff" + json.dumps(seed), encoding="utf-8")
        self.assertOk(install(self.home))
        data = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(data["theme"], "dark")
        self.assertIn("other", data["extraKnownMarketplaces"])
        self.assertIn("cursor-plugins", data["extraKnownMarketplaces"])
        self.assertIs(data["enabledPlugins"]["pstack@cursor-plugins"], True)
        script = (self.home / ".claude" / "statusline.py").as_posix()
        self.assertEqual(data["statusLine"]["command"], f'python -I -S "{script}"')
        self.assertTrue(list(settings.parent.glob("settings.json.bak-*")))
        self.assertEqual(data["hooks"]["Stop"][0]["hooks"][0]["command"], "other-stop-hook")
        self.assertEqual(len(gate_entries(data)), 1)
        for model_id in ("claude-opus-5-5", "claude-sonnet-5-5"):
            self.assertEqual(data["modelSettings"][model_id]["effortLevel"], "medium")
            self.assertEqual(data["modelSettings"][model_id]["autoCompactWindow"], 200000)

    def test_modified_payload_is_backed_up(self) -> None:
        self.assertOk(install(self.home))
        target = self.home / ".claude" / "CLAUDE.md"
        original = target.read_bytes()
        target.write_text("local edit\n", encoding="utf-8")
        proc = install(self.home)
        self.assertOk(proc)
        self.assertIn("updated (backup", proc.stdout)
        baks = list(target.parent.glob("CLAUDE.md.bak-*"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(baks[0].read_text(encoding="utf-8"), "local edit\n")
        self.assertEqual(target.read_bytes(), original)

    def test_second_run_is_unchanged(self) -> None:
        self.assertOk(install(self.home))
        proc = install(self.home)
        self.assertOk(proc)
        changed = [l for l in proc.stdout.splitlines() if l.startswith(("created ", "updated "))]
        self.assertEqual(changed, [], proc.stdout)
        self.assertIn("unchanged", proc.stdout)
        data = json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        hook = (self.home / ".claude" / "hooks" / "agy_review_gate.py").as_posix()
        self.assertEqual(gate_entries(data), [{"hooks": [{"type": "command",
                                                          "command": f'python -I -S "{hook}"'}]}])
        installed = Path(hook).read_text(encoding="utf-8")
        self.assertNotIn("__HOME__", installed)
        self.assertIn(self.home.as_posix(), installed)
        codex_skill = (self.home / ".claude" / "skills" / "codex" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("__HOME__", codex_skill)
        self.assertIn(self.home.as_posix(), codex_skill)
        self.assertTrue((self.home / ".claude" / "skills" / "codex" / "scripts" / "codex_task.py").is_file())

    def test_null_hooks_are_replaced(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": None}), encoding="utf-8")
        self.assertOk(install(self.home))
        data = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(len(gate_entries(data)), 1)


if __name__ == "__main__":
    unittest.main()
