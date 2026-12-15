"""Reproduce the Claude Code + Antigravity (agy) + Codex setup on this machine.

Usage: python install.py [--home PATH] [--skip-external] [--dry-run]
Stdlib only, idempotent, safe to rerun.
"""
from __future__ import annotations

import argparse
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent
PAYLOAD = REPO / "files"
TEXT_SUFFIXES = {".md", ".py"}
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
TIMEOUT = 300
PASS, FAIL, PLANNED = "PASS", "FAIL", "planned"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
STATUSLINE_INPUT = {
    "session_id": "install-check",
    "model": {"display_name": "Opus 5.5"},
    "context_window": {
        "used_percentage": 12,
        "total_input_tokens": 120000,
        "context_window_size": 1000000,
    },
}


def say(msg: str = "") -> None:
    print(msg, flush=True)


def backup_path(target: Path) -> Path:
    candidate = target.with_name(f"{target.name}.bak-{STAMP}")
    n = 1
    while candidate.exists():
        candidate = target.with_name(f"{target.name}.bak-{STAMP}-{n}")
        n += 1
    return candidate


def write_if_changed(target: Path, data: bytes, dry_run: bool) -> str:
    """Write data to target; back up a differing existing file. Return a status line."""
    if target.exists():
        if target.read_bytes() == data:
            return "unchanged"
        bak = backup_path(target)
        if not dry_run:
            shutil.copy2(target, bak)
            target.write_bytes(data)
        return f"{'would update' if dry_run else 'updated'} (backup {bak.as_posix()})"
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return "would create" if dry_run else "created"


def render(src: Path, home_fwd: str) -> bytes:
    raw = src.read_bytes()
    if src.suffix.lower() in TEXT_SUFFIXES:
        return raw.decode("utf-8").replace("__HOME__", home_fwd).encode("utf-8")
    return raw


def check_prereqs() -> dict[str, str | None]:
    say("== Prerequisites")
    say(f"python {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 11):
        say("WARN: python 3.11+ is expected")
    tools = {}
    for name in ("claude", "agy", "codex", "git"):
        path = shutil.which(name)
        tools[name] = path
        say(f"{name:7s}: {path or 'MISSING (steps that need it will be skipped)'}")
    return tools


def copy_payload(home: Path, dry_run: bool) -> None:
    say("\n== Payload")
    home_fwd = home.as_posix()
    for sub, dest in (("claude", home / ".claude"), ("gemini", home / ".gemini")):
        root = PAYLOAD / sub
        for src in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"):
            target = dest / src.relative_to(root)
            status = write_if_changed(target, render(src, home_fwd), dry_run)
            say(f"{status:9s}  {target.as_posix()}")


def script_command(home: Path, *parts: str) -> str:
    script = home.joinpath(".claude", *parts).as_posix()
    if any(ch.isspace() for ch in script):
        script = f'"{script}"'
    return f"python -I -S {script}"


def statusline_command(home: Path) -> str:
    return script_command(home, "statusline.py")


def add_review_gate_hook(settings: dict, home: Path) -> None:
    if not isinstance(settings.get("hooks"), dict):
        settings["hooks"] = {}
    stop = settings["hooks"].get("Stop")
    if not isinstance(stop, list):
        stop = settings["hooks"]["Stop"] = []
    for entry in stop:
        hooks = entry.get("hooks") if isinstance(entry, dict) else None
        for hook in hooks if isinstance(hooks, list) else ():
            if isinstance(hook, dict) and "agy_review_gate.py" in str(hook.get("command", "")):
                return
    stop.append({"hooks": [{"type": "command",
                            "command": script_command(home, "hooks", "agy_review_gate.py")}]})


def merge_settings(home: Path, dry_run: bool) -> None:
    say("\n== settings.json")
    path = home / ".claude" / "settings.json"
    data: dict = {}
    if path.exists():
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise SystemExit(f"ERROR: {path.as_posix()} root is {type(data).__name__}, "
                             "expected a JSON object; fix it by hand and rerun")
    merged = json.loads(json.dumps(data))
    merged["statusLine"] = {
        "type": "command",
        "command": statusline_command(home),
        "refreshInterval": 1,
    }
    for key in ("extraKnownMarketplaces", "enabledPlugins", "modelSettings"):
        if not isinstance(merged.get(key), dict):
            merged[key] = {}
    merged["extraKnownMarketplaces"]["cursor-plugins"] = {
        "source": {"source": "github", "repo": "cursor/plugins"}
    }
    merged["enabledPlugins"]["pstack@cursor-plugins"] = True
    for model_id in ("claude-opus-5-5", "claude-sonnet-5-5"):
        entry = merged["modelSettings"].get(model_id)
        if not isinstance(entry, dict):
            entry = {}
        entry["effortLevel"] = "medium"
        entry["autoCompactWindow"] = 200000
        merged["modelSettings"][model_id] = entry
    add_review_gate_hook(merged, home)
    if path.exists() and merged == data:
        say(f"unchanged  {path.as_posix()}")
        return
    text = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
    status = write_if_changed(path, text.encode("utf-8"), dry_run)
    say(f"{status:9s}  {path.as_posix()}")


def run(cmd: list[str], cwd: Path | None = None) -> tuple[int, str]:
    shown = " ".join(cmd)
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=TIMEOUT, cwd=cwd,
        )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        code = proc.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        out, code = str(exc), 1
    lines = [l for l in out.strip().splitlines() if l.strip()]
    summary = " | ".join(lines[-3:]) if lines else "(no output)"
    say(f"$ {shown}\n  -> exit {code}: {summary[:400]}")
    return code, out


def ok_or_already(code: int, out: str) -> bool:
    return code == 0 or "already" in out.lower()


def version_key(name: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"\d+(\.\d+)*", name):
        return None
    return tuple(int(p) for p in name.split("."))


def newest_pstack(home: Path) -> Path | None:
    base = home / ".claude" / "plugins" / "cache" / "cursor-plugins" / "pstack"
    if not base.is_dir():
        return None
    versions = [(version_key(p.name), p) for p in base.iterdir() if p.is_dir()]
    versions = [(k, p) for k, p in versions if k is not None]
    return max(versions)[1] if versions else None


def patch_model_inherit(agent_md: Path) -> None:
    lines = agent_md.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise RuntimeError(f"{agent_md}: no frontmatter")
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            break
        if lines[i].startswith("model:"):
            lines[i] = "model: inherit\n"
            agent_md.write_text("".join(lines), encoding="utf-8", newline="")
            return
    raise RuntimeError(f"{agent_md}: no model: line in frontmatter")


def plan(results: list[tuple[str, str]], name: str, detail: str) -> None:
    say(f"[dry-run] would {detail}")
    results.append((name, PLANNED))


def claude_steps(claude: str, dry_run: bool) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    for name, args in (("claude marketplace add", ["plugin", "marketplace", "add", "cursor/plugins"]),
                       ("claude plugin install pstack", ["plugin", "install", "pstack@cursor-plugins"])):
        if dry_run:
            plan(results, name, f"run: claude {' '.join(args)}")
            continue
        code, out = run([claude, *args])
        results.append((name, PASS if ok_or_already(code, out) else FAIL))
    return results


def stage_agy_copy(src: Path, tmp: Path) -> None:
    shutil.copytree(src, tmp)
    patch_model_inherit(tmp / "agents" / "poteto-agent.md")
    doc = tmp / "docs" / "harness" / "antigravity.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PAYLOAD / "pstack-agy" / "antigravity.md", doc)


def agy_steps(home: Path, agy: str, dry_run: bool) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    src = newest_pstack(home)
    cache = (home / ".claude" / "plugins" / "cache" / "cursor-plugins" / "pstack").as_posix()
    if dry_run:
        where = src.as_posix() if src else f"the newest version under {cache} (not present yet)"
        plan(results, "agy stage pstack copy",
             f"copy {where} to a temp dir, set agents/poteto-agent.md model: inherit, "
             "add docs/harness/antigravity.md")
        plan(results, "agy plugin validate", "run: agy plugin validate <tmp>")
        plan(results, "agy plugin uninstall pstack", "run: agy plugin uninstall pstack (only if `agy plugin list` shows pstack)")
        plan(results, "agy plugin install pstack", "run: agy plugin install <tmp>")
        return results
    if src is None:
        say(f"FAIL agy plugin: no pstack version under {cache}")
        return [("agy stage pstack copy", FAIL)]
    say(f"pstack source: {src.as_posix()}")
    with tempfile.TemporaryDirectory(prefix="pstack-agy-", ignore_cleanup_errors=True) as d:
        tmp = Path(d) / "pstack"
        try:
            stage_agy_copy(src, tmp)
        except (OSError, RuntimeError) as exc:
            say(f"FAIL preparing agy copy: {exc}")
            return [("agy stage pstack copy", FAIL)]
        results.append(("agy stage pstack copy", PASS))
        code, _ = run([agy, "plugin", "validate", str(tmp)])
        results.append(("agy plugin validate", PASS if code == 0 else FAIL))
        if code != 0:
            return results
        code, out = run([agy, "plugin", "list"])
        if code != 0:
            results.append(("agy plugin list", FAIL))
            return results
        if re.search(r"\bpstack\b", ANSI.sub("", out)):
            code, _ = run([agy, "plugin", "uninstall", "pstack"])
            results.append(("agy plugin uninstall pstack", PASS if code == 0 else FAIL))
            if code != 0:
                return results
        code, _ = run([agy, "plugin", "install", str(tmp)])
        results.append(("agy plugin install pstack", PASS if code == 0 else FAIL))
    return results


def external_steps(home: Path, tools: dict, dry_run: bool) -> list[tuple[str, str]]:
    say("\n== External steps")
    results: list[tuple[str, str]] = []
    claude, agy, git = tools.get("claude"), tools.get("agy"), tools.get("git")
    if not claude:
        say("SKIP claude plugin steps: `claude` not on PATH")
    elif not git:
        say("SKIP claude plugin steps: `git` not on PATH (needed to fetch the marketplace)")
    else:
        results += claude_steps(claude, dry_run)
    if agy:
        results += agy_steps(home, agy, dry_run)
    else:
        say("SKIP agy plugin steps: `agy` not on PATH")
    return results


def verify(home: Path) -> list[tuple[str, str]]:
    say("\n== Verification")
    results = []
    statusline = home / ".claude" / "statusline.py"
    scripts = home / ".claude" / "skills" / "agy" / "scripts"
    codex_scripts = home / ".claude" / "skills" / "codex" / "scripts"
    for name, path in (("compile statusline.py", statusline),
                       ("compile agy_task.py", scripts / "agy_task.py"),
                       ("compile codex_task.py", codex_scripts / "codex_task.py")):
        try:
            py_compile.compile(str(path), doraise=True)
            results.append((name, PASS))
        except (py_compile.PyCompileError, OSError) as exc:
            say(f"{name}: {exc}")
            results.append((name, FAIL))

    check = scripts / "check_agy_task.py"
    code, out = run([sys.executable, "-I", str(check)], cwd=scripts)
    results.append(("check_agy_task.py", PASS if code == 0 and "ALL CHECKS PASS" in out else FAIL))

    check_codex = codex_scripts / "check_codex_task.py"
    code, out = run([sys.executable, "-I", str(check_codex)], cwd=codex_scripts)
    results.append(("check_codex_task.py", PASS if code == 0 and "ALL CHECKS PASS" in out else FAIL))

    env = dict(os.environ, COLUMNS="120", PYTHONIOENCODING="utf-8")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", str(statusline)],
            input=json.dumps(STATUSLINE_INPUT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60, env=env,
        )
        rendered = proc.stdout.strip()
        passed = proc.returncode == 0 and bool(rendered)
        say(f"status line (exit {proc.returncode}): {rendered or proc.stderr.strip()[:300]}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        say(f"status line: {exc}")
        passed = False
    results.append(("render status line", PASS if passed else FAIL))
    return results


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", type=Path, default=Path.home())
    ap.add_argument("--skip-external", action="store_true",
                    help="skip every claude/agy command")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    args = ap.parse_args()
    home = args.home.expanduser().resolve()
    say(f"Target home: {home.as_posix()}{'  [DRY RUN]' if args.dry_run else ''}")
    if not args.skip_external and home != Path.home().resolve():
        say(f"WARN: --home differs from {Path.home().resolve().as_posix()}; the claude/agy "
            "commands still act on the real user profile, not on --home")

    tools = check_prereqs()
    copy_payload(home, args.dry_run)
    merge_settings(home, args.dry_run)

    results: list[tuple[str, str]] = []
    if args.skip_external:
        say("\n== External steps\nSKIP all claude/agy commands (--skip-external)")
    else:
        results += external_steps(home, tools, args.dry_run)

    if args.dry_run:
        say("\n== Verification\n[dry-run] skipped")
    else:
        results += verify(home)

    say("\n== Summary")
    for name, status in results:
        say(f"{status:7s}  {name}")
    say("\nManual steps:\n"
        "  1. Sign in to agy once: run `agy`\n"
        "  2. Sign in to Codex once (if using Codex): run `codex login`\n"
        "  3. Restart any open Claude Code sessions")
    return 1 if any(s == FAIL for _, s in results) else 0


if __name__ == "__main__":
    sys.exit(main())
