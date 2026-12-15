#!/usr/bin/env python3
"""Delegate an investigation or review task to the official OpenAI Codex CLI in headless mode.

Runs the unmodified `codex` binary through `codex exec --json -` (prompt via stdin, avoiding
Windows command-line limits) using GPT-6.3 Astra at medium reasoning effort by default.

Prints a compact report for Claude Code: status, thread_id (to resume), final response,
tools/commands used, files touched, token/cache usage, and raw JSONL log path.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

LOG_DIR = Path.home() / ".claude" / "cache" / "codex-runs"
SESSION_DIR = LOG_DIR.parent / "codex-sessions"
MAX_RESPONSE_CHARS = 8000
MAX_TOOL_LINES = 25
DEFAULT_MODEL = "gpt-6.3-astra"
DEFAULT_EFFORT = "medium"
ALLOWED_EFFORTS = ("low", "medium", "high")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def hidden_startupinfo():
    """Windows STARTUPINFO with SW_HIDE so child console apps stay hidden."""
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si
REVIEW_GATE = Path(__file__).with_name("review_gate.md")
INVESTIGATE_PROMPT = Path(__file__).with_name("investigate_prompt.md")
QUOTA_RE = re.compile(
    r"rate[ _-]?limit|usage[ _-]?limit|quota|insufficient_quota|too many requests|\b429\b|exhausted",
    re.IGNORECASE,
)


def disallowed_model(model: str | None) -> str | None:
    """Return the model name if it is not allowed in Codex (Claude/Gemini/arbitrary models are refused)."""
    if not model or not model.strip():
        return None
    low = model.strip().lower()
    if "claude" in low or "gemini" in low:
        return model.strip()
    if not re.match(r"^(?:gpt-|codex-|o\d)", low):
        return model.strip()
    return None


def disallowed_effort(effort: str | None) -> str | None:
    """Return the effort if it is outside the allowed budget (low/medium/high)."""
    if not effort:
        return None
    low = effort.strip().lower()
    return None if low in ALLOWED_EFFORTS else effort.strip()


def fallback_hint(review: bool, investigate: bool) -> str:
    """Fallback seat when Codex hits a quota/rate limit."""
    if review:
        return "agy --review (gemini-4-neon-medium), or native opus medium"
    if investigate:
        return "agy --mode plan (gemini-4-neon-medium), or native opus medium"
    return "native sonnet medium"


def is_quota_error(text: str) -> bool:
    """True when Codex error/stderr text indicates a rate limit or quota exhaustion."""
    return bool(text and QUOTA_RE.search(text))


def has_valid_verdict(text: str) -> bool:
    """True when the last non-empty line is an exact VERDICT: PASS or VERDICT: FAIL line."""
    lines = [l.strip().strip("*_`") for l in (text or "").splitlines() if l.strip()]
    if not lines:
        return False
    return bool(re.fullmatch(r"VERDICT:\s*(PASS|FAIL)", lines[-1]))


def truncate_response(text: str, limit: int, log_path: Path) -> str:
    """Truncate long responses while preserving the tail (so terminal VERDICT lines are never dropped)."""
    if len(text) <= limit:
        return text
    tail = min(1500, limit // 4)
    head = limit - tail
    return f"{text[:head]}\n…[truncated; full log: {log_path}]…\n{text[-tail:]}"


def pstack_worker_rules() -> str | None:
    """worker.md from the newest installed pstack (Claude Code plugin cache, else agy's copy)."""
    roots = [
        Path.home() / ".claude" / "plugins" / "cache" / "cursor-plugins" / "pstack",
        Path.home() / ".gemini" / "config" / "plugins",
    ]
    for root in roots:
        def version(f: Path) -> tuple[int, int, int]:
            m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(f))
            return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

        hits = sorted(root.glob("**/skills/poteto-mode/worker.md"), key=version)
        if hits:
            try:
                return hits[-1].read_text(encoding="utf-8")
            except OSError:
                pass
    return None


def short(v, n: int = 120) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def git_status(cwd: str) -> set[str] | None:
    try:
        r = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd, capture_output=True, text=True, timeout=20,
            stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, startupinfo=hidden_startupinfo(),
        )
        return set(r.stdout.splitlines()) if r.returncode == 0 else None
    except Exception:
        return None


def build_cmd(a: argparse.Namespace, cwd: str) -> list[str]:
    """Build the `codex exec` or `codex exec resume` argv (prompt always passed on stdin via `-`)."""
    exe = shutil.which("codex") or "codex"
    common = [
        "-m", a.model,
        "-c", f'model_reasoning_effort="{a.effort}"',
        "-c", 'approval_policy="never"',
        "--skip-git-repo-check",
        "--json",
    ]
    if a.ephemeral:
        common.append("--ephemeral")
    if a.resume:
        return [exe, "exec", "resume", a.resume, *common, "-c", f'sandbox_mode="{a.sandbox}"', "-"]
    cmd = [exe, "exec", *common, "-s", a.sandbox, "-C", cwd]
    for d in a.add_dir or []:
        cmd += ["--add-dir", d]
    cmd.append("-")
    return cmd


def parse_jsonl_events(lines, on_usage=None) -> dict:
    """Parse Codex `--json` JSONL stream into a structured run summary."""
    thread_id = None
    messages: list[str] = []
    final_messages: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    usage: dict = {}
    errors: list[str] = []

    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        if kind == "thread.started":
            thread_id = ev.get("thread_id") or thread_id
        elif kind == "item.completed":
            item = ev.get("item") or {}
            itype = item.get("type")
            if itype == "agent_message":
                text = (item.get("text") or "").strip()
                if text:
                    messages.append(text)
                    if item.get("phase") == "final_answer":
                        final_messages.append(text)
            elif itype == "command_execution":
                cmd = short(item.get("command") or "", 100)
                exit_code = item.get("exit_code")
                entry = f"cmd {cmd}".strip()
                if exit_code not in (None, 0):
                    entry += f"  [EXIT {exit_code}]"
                tools.append(entry)
            elif itype == "file_change":
                changes = item.get("changes") or []
                for ch in changes:
                    p = ch.get("path") if isinstance(ch, dict) else None
                    if p:
                        files.append(p)
                        tools.append(f"file_change {short(p, 100)}")
            elif itype == "mcp_tool_call":
                tools.append(f"mcp {short(item.get('tool') or item.get('name') or '', 100)}".strip())
            elif itype == "web_search":
                tools.append(f"web_search {short(item.get('query') or '', 100)}".strip())
            elif itype == "error":
                msg = item.get("message") or item.get("text") or ""
                if msg:
                    errors.append(str(msg))
        elif kind == "turn.completed":
            if isinstance(ev.get("usage"), dict):
                usage = ev["usage"]
                if on_usage:
                    on_usage(usage)
        elif kind in ("turn.failed", "error"):
            err = ev.get("error") or ev.get("message") or ev
            if isinstance(err, dict):
                err = err.get("message") or json.dumps(err, ensure_ascii=False)
            errors.append(str(err))

    answer = (final_messages[-1] if final_messages else (messages[-1] if messages else "")).strip()
    return {
        "thread_id": thread_id,
        "answer": answer,
        "tools": tools,
        "files": files,
        "usage": usage,
        "error": "\n".join(e for e in errors if e),
    }


def run_codex(cmd: list[str], prompt: str, cwd: str, log, timeout_s: int, on_usage=None) -> dict:
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, startupinfo=hidden_startupinfo(),
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
    except OSError:
        pass

    timed_out = threading.Event()

    def kill_on_timeout():
        timed_out.set()
        try:
            proc.kill()
        except OSError:
            pass

    timer = threading.Timer(timeout_s, kill_on_timeout)
    timer.daemon = True
    timer.start()

    errs: list[str] = []
    drain = threading.Thread(target=lambda: errs.append(proc.stderr.read()), daemon=True)
    drain.start()

    def logged_lines():
        for line in proc.stdout:
            log.write(line)
            yield line

    parsed = parse_jsonl_events(logged_lines(), on_usage)
    timer.cancel()
    drain.join()
    rc = proc.wait()
    if timed_out.is_set():
        parsed["error"] = (parsed["error"] + "\n" if parsed["error"] else "") + f"timed out after {timeout_s}s"
    parsed["stderr"] = "".join(errs)
    parsed["rc"] = rc
    return parsed


def compose_prompt(
    prompt: str,
    *,
    review: bool,
    investigate: bool,
    resuming: bool,
    no_pstack: bool,
    worker_rules: str | None = None,
) -> str:
    """Assemble final prompt with mode header (always) and pstack worker rules (new threads only)."""
    body = prompt.strip()
    if review:
        body = REVIEW_GATE.read_text(encoding="utf-8").strip() + "\n\n" + body
    elif investigate:
        body = INVESTIGATE_PROMPT.read_text(encoding="utf-8").strip() + "\n\n" + body
    if not resuming and not no_pstack:
        worker = worker_rules if worker_rules is not None else pstack_worker_rules()
        if worker:
            body = (
                f'<operator_rules source="pstack worker.md">\n{worker.strip()}\n</operator_rules>\n\n'
                + body
            )
    return body


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prompt", nargs="?", help="task text (or use --prompt-file / stdin '-')")
    p.add_argument("--prompt-file", help="read the prompt from a file (best for long prompts)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true",
                      help="deterministic review gate: prepend review_gate.md and force read-only sandbox")
    mode.add_argument("--investigate", action="store_true",
                      help="root-cause & impact investigation: prepend investigate_prompt.md and force read-only sandbox")
    p.add_argument("--model", default=DEFAULT_MODEL,
                   help=f"OpenAI model slug (default {DEFAULT_MODEL}; claude-* and gemini-* refused)")
    p.add_argument("--effort", default=DEFAULT_EFFORT,
                   help=f"reasoning effort: {', '.join(ALLOWED_EFFORTS)} (default {DEFAULT_EFFORT})")
    p.add_argument("--sandbox", default="read-only", choices=["read-only", "workspace-write"],
                   help="Codex sandbox policy (default read-only; forced read-only with --review/--investigate)")
    p.add_argument("--cwd", default=os.getcwd(), help="workspace directory Codex works in")
    p.add_argument("--add-dir", action="append", help="extra directory (repeatable)")
    p.add_argument("--resume", help="continue a previous Codex thread_id")
    p.add_argument("--ephemeral", action="store_true", help="do not persist Codex session to disk")
    p.add_argument("--timeout", type=int, default=20, help="minutes before Codex is killed (default 20)")
    p.add_argument("--full", action="store_true", help="do not truncate the response")
    p.add_argument("--no-pstack", action="store_true", help="don't prepend pstack worker.md rules")
    a = p.parse_args()

    bad_model = disallowed_model(a.model)
    if bad_model:
        print(f"model not allowed in codex: {bad_model}. Use native Claude or agy instead.")
        sys.exit(2)
    bad_effort = disallowed_effort(a.effort)
    if bad_effort:
        print(f"effort not allowed in codex: {bad_effort}. Allowed: {', '.join(ALLOWED_EFFORTS)}.")
        sys.exit(2)
    a.effort = a.effort.strip().lower()
    if a.review or a.investigate:
        a.sandbox = "read-only"

    if a.prompt_file:
        prompt = Path(a.prompt_file).read_text(encoding="utf-8")
    elif a.prompt == "-" or (a.prompt is None and not sys.stdin.isatty()):
        prompt = sys.stdin.read()
    else:
        prompt = a.prompt
    if not prompt or not prompt.strip():
        p.error("empty prompt")

    try:
        full_prompt = compose_prompt(
            prompt,
            review=a.review,
            investigate=a.investigate,
            resuming=bool(a.resume),
            no_pstack=a.no_pstack,
        )
    except OSError as exc:
        p.error(f"cannot read prompt template: {exc}")

    cwd = str(Path(a.cwd).resolve())
    before = git_status(cwd)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = LOG_DIR / f"{stamp}-{os.getpid()}.ndjson"

    role = "review" if a.review else ("investigate" if a.investigate else "task")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    t0 = time.time()
    state = dict(state="running", status="RUNNING", model=a.model, effort=a.effort, role=role,
                 started=t0, ctx=0, tokens=0, pid=os.getpid())

    def save_state(**changes):
        if not sid or Path(sid).name != sid or sid == "..":
            return
        path = SESSION_DIR / sid / (log_path.stem + ".json")
        state.update(changes, updated=time.time())
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass

    def record_usage(usage):
        # Cached input and reasoning are already included in input and output.
        inputs = usage.get("input_tokens") or 0
        save_state(ctx=inputs, tokens=state["tokens"] + inputs + (usage.get("output_tokens") or 0))

    save_state()
    try:
        with open(log_path, "w", encoding="utf-8") as log:
            run = run_codex(build_cmd(a, cwd), full_prompt, cwd, log, a.timeout * 60, record_usage)
    except BaseException:
        save_state(state="done", status="ERROR")
        raise
    elapsed = time.time() - t0

    response = run["answer"]
    if not a.full:
        response = truncate_response(response, MAX_RESPONSE_CHARS, log_path)

    after = git_status(cwd)
    changed = sorted(after - before) if (before is not None and after is not None) else None

    if a.review and run["answer"] and not has_valid_verdict(run["answer"]):
        missing_verdict = "review response missing terminal VERDICT: PASS|FAIL"
        run["error"] = f"{run['error']}\n{missing_verdict}" if run["error"] else missing_verdict
    ok = run["rc"] == 0 and not run["error"] and bool(run["answer"])
    status = "SUCCESS" if ok else "ERROR"
    save_state(state="done", status=status)

    out = [
        f"codex status: {status} (exit {run['rc']}, {elapsed:.0f}s, role {role}, "
        f"model {a.model}, effort {a.effort}, sandbox {a.sandbox})",
        f"thread_id: {run['thread_id'] or a.resume}  (resume with --resume <id>)",
    ]
    if run["error"]:
        out.append(f"error: {short(run['error'], 500)}")
    tools = run["tools"]
    if tools:
        errors = [t for t in tools if "[EXIT " in t]
        if len(tools) <= MAX_TOOL_LINES:
            out.append("tools used:")
            out += [f"  - {t}" for t in tools]
        else:
            counts: dict[str, int] = {}
            for t in tools:
                k = t.split(" ", 1)[0]
                counts[k] = counts.get(k, 0) + 1
            out.append(f"tools used ({len(tools)}): " + ", ".join(f"{k}×{v}" for k, v in counts.items()))
            out += [f"  - {t}" for t in errors[:10]]
    if run["files"]:
        out.append("files written: " + ", ".join(dict.fromkeys(run["files"])))
    if changed is not None:
        out.append("git status delta: " + (", ".join(changed) if changed else "none"))
    u = run["usage"]
    if u:
        total_in = u.get("input_tokens", 0)
        cached = u.get("cached_input_tokens", 0)
        fresh = max(0, total_in - cached)
        hit = cached / total_in * 100 if total_in else 0.0
        out.append(
            f"tokens: in {fresh} + cached {cached} ({hit:.0f}% cache) / "
            f"out {u.get('output_tokens', 0)} / reasoning {u.get('reasoning_output_tokens', 0)}"
        )
    err = "\n".join(l for l in run["stderr"].splitlines() if l.strip())
    if err and not ok:
        out.append("stderr: " + short(err, 800))
    out.append(f"log: {log_path}")
    out.append("")
    out.append("----- codex response -----")
    out.append(response or "(empty response)")

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("\n".join(out))

    if not ok and is_quota_error(run["error"] + "\n" + run["stderr"]):
        print("\n".join([
            "",
            f"HANDOFF: codex rate limit/quota hit; continue with {fallback_hint(a.review, a.investigate)}.",
            f"thread_id: {run['thread_id'] or a.resume}",
            "git status delta: " + ("unknown" if changed is None else ", ".join(changed) or "(none)"),
            "last response:",
            response or "(none)",
        ]))
        sys.exit(4)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
