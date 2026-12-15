#!/usr/bin/env python3
"""Delegate a task to the official Antigravity CLI (agy) in headless mode.

Runs the unmodified `agy` binary through its documented print mode
(Antigravity ToS cl.6 permits "calling it as a tool or subagent from another
harness"). It never reads or reuses agy credentials and never calls Antigravity
endpoints directly.

Prints a compact report for Claude Code: status, conversation_id (to resume),
the agent's answer, tools it used, files it touched, denied actions, tokens.
"""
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

LOG_DIR = Path.home() / ".claude" / "cache" / "agy-runs"
SESSION_DIR = Path.home() / ".claude" / "cache" / "agy-sessions"
MAX_RESPONSE_CHARS = 8000      # keeps Claude's context small; --full lifts it
MAX_TOOL_LINES = 25
ARGV_PROMPT_MAX = 8000         # longer prompts go through stdin (Windows command-line limit)
CTX_COMPACT_HINT = 120_000     # suggest /compact when an agy conversation gets this big
USAGE_CACHE = Path.home() / ".claude" / "cache" / "agy-usage.json"  # written by the status line
POOL_LIMITS = {"gemini": 90.0}  # % used per pool before a model is skipped (exit 3 when none is left)
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0  # no console flash for child processes


def hidden_startupinfo():
    """Windows STARTUPINFO with SW_HIDE so child console apps (and their helpers) stay hidden."""
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si
REVIEW_MODEL = "gemini-4-neon-medium"
REVIEW_GATE = Path(__file__).with_name("review_gate.md")
RECOVERY_PROMPT = ("A tool call was denied: that command is not on your allow-list in this headless run. Do not retry "
                   "or rephrase it. Commands that are on the allow-list still work: use them as single plain commands "
                   "(no `;`, pipes or variables). Finish the task, run the checks the brief asked for, and give your "
                   "final answer.")
QUOTA_RE = re.compile(r"resource_exhausted|quota|rate[ -]limit|\b429\b|exhausted", re.IGNORECASE)


def disallowed_models(spec: str | None, default: str | None = None) -> list[str]:
    """Models agy must not run (any Claude or GPT): from a --model value (one slug or a comma list), or agy's
    default model (slug or display name) when the value names none."""
    models = [m.strip() for m in (spec or "").split(",") if m.strip()] or ([default] if default else [])
    return [m for m in models if "claude" in m.lower() or "gpt" in m.lower()]


def model_slug(name: str) -> str:
    """agy slug for a model name: 'Gemini 4 Neon (Medium)' -> 'gemini-4-neon-medium'; slugs pass through."""
    return re.sub(r"[^a-z0-9.]+", "-", name.lower()).strip("-")


def native_fallback(review: bool) -> str:
    """Native model that takes over a run whose agy pool ran out: reviews use opus medium, other work sonnet medium."""
    return "opus medium" if review else "sonnet medium"


def is_quota_error(text: str) -> bool:
    """True when an agy error/stderr text says the model pool ran out (quota, rate limit, 429)."""
    return bool(text and QUOTA_RE.search(text))


def response_text(run: dict) -> str:
    """The agent's answer for one run_agy() result: the result event's response, else the streamed text."""
    return (run["result"].get("response") or "".join(run["texts"])).strip()


def needs_recovery(run: dict) -> bool:
    """A run that hit a denied action and then stopped without answering."""
    return bool(run["result"].get("denied_actions")) and not response_text(run)


def merge_runs(first: dict, second: dict) -> dict:
    """One report for a run plus its recovery: the second run's outcome, both runs' tools/files/denials/tokens."""
    r1, r2 = first["result"], second["result"]
    u1, u2 = r1.get("usage") or {}, r2.get("usage") or {}
    usage = {k: u1.get(k, 0) + u2.get(k, 0) for k in dict.fromkeys([*u1, *u2])
             if isinstance(u1.get(k, 0), (int, float)) and isinstance(u2.get(k, 0), (int, float))}
    result = dict(r2, conversation_id=r2.get("conversation_id") or r1.get("conversation_id"),
                  denied_actions=(r1.get("denied_actions") or []) + (r2.get("denied_actions") or []), usage=usage)
    return {"conv_id": first["conv_id"] or second["conv_id"], "result": result,
            "tools": first["tools"] + second["tools"], "texts": second["texts"],
            "files": first["files"] + second["files"],
            "stderr": "\n".join(s for s in (first["stderr"], second["stderr"]) if s), "rc": second["rc"]}


def pick_model(candidates: list[str], groups: list[dict], limits: dict[str, float]) -> tuple[str | None, list[str]]:
    """First candidate whose quota group is under its pool's limit (% used) in every window; plus skip reasons."""
    skipped = []
    for slug in candidates:
        pool = "gemini"
        limit_pct = limits[pool]
        group = next((g for g in groups if g.get("name", "").startswith("Gemini")), None)
        full = [f"{b.get('window')} {(1 - b.get('remaining_fraction', 1)) * 100:.0f}% used"
                for b in (group or {}).get("buckets", [])
                if (1 - b.get("remaining_fraction", 1)) * 100 >= limit_pct]
        if not full:
            return slug, skipped
        skipped.append(f"{slug}: {group.get('name')} {', '.join(full)} ({pool} limit {limit_pct:g}%)")
    return None, skipped


def usage_groups():
    """Quota groups from the status-line cache if fresh (<60 s), else `agy usage --json`; [] on failure."""
    try:
        c = json.loads(USAGE_CACHE.read_text(encoding="utf-8"))
        if time.time() - c["ts"] < 60:
            return c["groups"]
    except Exception:
        pass
    try:
        r = subprocess.run([shutil.which("agy") or "agy", "usage", "--json"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                           creationflags=NO_WINDOW, startupinfo=hidden_startupinfo())
        return json.loads(r.stdout)["command"]["data"]["groups"]
    except Exception:
        return []


def build_cmd(a, prompt):
    exe = shutil.which("agy") or "agy"
    cmd = [exe, "--output-format", "stream-json", "--mode", a.mode]
    if a.model:
        cmd += ["--model", a.model]
    if a.effort:
        cmd += ["--effort", a.effort]
    if a.agent:
        cmd += ["--agent", a.agent]
    if a.resume:
        cmd += ["--conversation", a.resume]
    elif a.cont:
        cmd += ["--continue"]
    for d in a.add_dir or []:
        cmd += ["--add-dir", d]
    if a.timeout:
        cmd += ["--print-timeout", f"{a.timeout}m"]
    if a.yolo:
        cmd += ["--dangerously-skip-permissions"]
    if a.sandbox:
        cmd += ["--sandbox"]

    rules = list(a.allow_rule or [])
    for prefix in a.allow_cmd or []:
        # exact command, or the command followed by any arguments
        rules.append(f"command(regex:^{re.escape(prefix)}(\\s.*)?$)")
    if rules:
        cmd += ["--settings", json.dumps({"permissions": {"allow": rules}})]

    if len(prompt) > ARGV_PROMPT_MAX:
        # Windows caps a command line at ~32k chars (WinError 206): long prompts go through stdin as stream-json
        cmd += ["--input-format", "stream-json"]
        return cmd, json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
    cmd += ["--print", prompt]  # prompt last
    return cmd, None


def run_agy(built, cwd, log, state, save_state):
    """Run one agy call (built = (cmd, stdin_payload) from build_cmd), tee its stream to log and parse it."""
    cmd, payload = built
    # stdin must be closed: agy can block forever on an open stdin pipe. A stream-json payload is written, then closed.
    proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE if payload else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW, startupinfo=hidden_startupinfo())
    if payload:
        proc.stdin.write(payload)
        proc.stdin.close()
    # drain stderr concurrently: a full stderr pipe would block agy while we wait on stdout
    errs = []
    drain = threading.Thread(target=lambda: errs.append(proc.stderr.read()), daemon=True)
    drain.start()

    conv_id, result, tools, texts, files = None, None, [], [], []
    for line in proc.stdout:
        log.write(line)
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        kind = ev.get("event")
        if kind == "init":
            conv_id = ev.get("conversation_id")
            save_state(conversation_id=conv_id, model=(ev.get("init") or {}).get("model") or state["model"])
        elif kind == "step_update":
            su = ev.get("step_update", {})
            conv_id = conv_id or su.get("conversation_id")
            u = su.get("usage")
            if su.get("step_type") == "agent_response" and su.get("state") == "DONE" and u:
                # context the model saw on its latest call = fresh input + cached input
                save_state(ctx=u.get("input_tokens", 0) + u.get("cache_read_tokens", 0),
                           tokens=state["tokens"] + u.get("total_tokens", 0))
            if su.get("text_delta"):
                texts.append(su["text_delta"])
            if su.get("step_type") == "tool" and su.get("state") in ("DONE", "ERROR"):
                ti = su.get("tool_info", {})
                params = ti.get("parameters", {}) or {}
                target = (params.get("Path") or params.get("TargetFile") or params.get("AbsolutePath")
                          or params.get("CommandLine") or params.get("Query") or params.get("Url") or "")
                if su.get("tool_name", "").startswith(("write", "edit", "replace", "multi_replace", "create")) and target:
                    files.append(target)
                entry = f"{su.get('tool_name')} {short(target, 100)}".strip()
                if su.get("state") == "ERROR":
                    entry += f"  [ERROR: {short((ti.get('error') or {}).get('message', ''), 160)}]"
                tools.append(entry)
        elif kind == "result":
            result = ev.get("result", {})
    drain.join()
    rc = proc.wait()
    return {"conv_id": conv_id, "result": result or {}, "tools": tools, "texts": texts, "files": files,
            "stderr": "".join(errs), "rc": rc}


def pstack_worker_rules():
    """worker.md from the newest installed pstack (Claude Code plugin cache, else agy's copy)."""
    roots = [Path.home() / ".claude" / "plugins" / "cache" / "cursor-plugins" / "pstack",
             Path.home() / ".gemini" / "config" / "plugins"]
    for root in roots:
        def version(f):
            m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(f))
            return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
        hits = sorted(root.glob("**/skills/poteto-mode/worker.md"), key=version)
        if hits:
            try:
                return hits[-1].read_text(encoding="utf-8")
            except OSError:
                pass
    return None


def default_model():
    """agy's configured default model name (plain settings value, no credentials)."""
    try:
        cfg = json.loads((Path.home() / ".gemini" / "antigravity-cli" / "settings.json").read_text(encoding="utf-8"))
        return cfg.get("model")
    except Exception:
        return None


def short(v, n=120):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = s.replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def git_status(cwd):
    try:
        r = subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True,
                           text=True, timeout=20, stdin=subprocess.DEVNULL,
                           creationflags=NO_WINDOW, startupinfo=hidden_startupinfo())
        return set(r.stdout.splitlines()) if r.returncode == 0 else None
    except Exception:
        return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prompt", nargs="?", help="task text (or use --prompt-file / stdin '-')")
    p.add_argument("--prompt-file", help="read the prompt from a file (best for long prompts)")
    p.add_argument("--mode", default=None, choices=["plan", "accept-edits", "auto"],
                   help="plan = read-only (default with --review); accept-edits = may edit files (default); "
                        "auto = agy decides (personal accounts)")
    p.add_argument("--model", help="agy model slug, see `agy models` (e.g. gemini-4-neon-high, gemini-4-neon-medium); "
                                   "a comma-separated list picks the first whose quota pool is under its limit "
                                   f"(default {REVIEW_MODEL} with --review)")
    p.add_argument("--pool-limit", type=float, default=None,
                   help="skip a model once its pool is this %% used in either window; exit 3 when every "
                        "model is skipped (default: gemini pool 90)")
    p.add_argument("--review", action="store_true",
                   help="strict review gate: prepend review_gate.md to the prompt; defaults to "
                        f"--model {REVIEW_MODEL} and --mode plan")
    p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--agent", help="custom agy agent, see `agy agents`")
    p.add_argument("--cwd", default=os.getcwd(), help="workspace directory agy works in")
    p.add_argument("--add-dir", action="append", help="extra workspace dir (repeatable)")
    p.add_argument("--resume", help="continue a previous agy conversation_id")
    p.add_argument("--continue", dest="cont", action="store_true", help="continue the most recent agy conversation")
    p.add_argument("--allow-cmd", action="append",
                   help="allow a shell command prefix without prompting, e.g. 'npm test', 'python', 'git status' (repeatable)")
    p.add_argument("--allow-rule", action="append", help="raw agy permission rule, e.g. 'command(regex:npm run (build|lint))'")
    p.add_argument("--yolo", action="store_true", help="--dangerously-skip-permissions (approve every tool call)")
    p.add_argument("--sandbox", action="store_true", help="run agy terminal commands in its sandbox")
    p.add_argument("--timeout", type=int, default=30, help="minutes before agy gives up (default 30)")
    p.add_argument("--full", action="store_true", help="do not truncate the response")
    p.add_argument("--no-pstack", action="store_true",
                   help="don't prepend pstack's worker.md operator rules (default: prepend on new conversations)")
    p.add_argument("--compact", action="store_true",
                   help="with --resume/--continue: compact the agy conversation first (agy /compact), then do the task")
    a = p.parse_args()
    a.mode = a.mode or ("plan" if a.review else "accept-edits")
    if a.review and not a.model:
        a.model = REVIEW_MODEL
    candidates = [m.strip() for m in (a.model or "").split(",") if m.strip()]
    agy_default = None if candidates else default_model()  # agy runs its own default when --model names none
    banned = disallowed_models(a.model, agy_default)
    if banned:
        print(f"model not allowed in agy: {banned[0]}. Use a native Claude subagent instead.")
        sys.exit(2)

    if a.prompt_file:
        prompt = Path(a.prompt_file).read_text(encoding="utf-8")
    elif a.prompt == "-" or (a.prompt is None and not sys.stdin.isatty()):
        prompt = sys.stdin.read()
    else:
        prompt = a.prompt
    if not prompt or not prompt.strip():
        p.error("empty prompt")
    if a.compact:
        if not (a.resume or a.cont):
            p.error("--compact needs --resume ID or --continue")
        prompt = "/compact " + prompt.strip()
    elif not (a.resume or a.cont):
        if a.review:
            # lands right after the pstack operator_rules block (added below), before the task itself
            try:
                prompt = REVIEW_GATE.read_text(encoding="utf-8").strip() + "\n\n" + prompt.strip()
            except OSError as e:
                p.error(f"--review: cannot read {REVIEW_GATE}: {e}")
        # pstack operator rules go first: stable prefix (cache-friendly), same rules as Claude's subagents.
        worker = None if a.no_pstack else pstack_worker_rules()
        if worker:
            prompt = (f"<operator_rules source=\"pstack worker.md\">\n{worker.strip()}\n</operator_rules>\n"
                      "Work in pstack poteto-mode style (skills such as /poteto-mode and principle-* are "
                      "installed in this agy; read a principle's SKILL.md only when you apply it).\n\n"
                      + prompt.strip())
    pick_line = None
    checked = candidates or ([model_slug(agy_default)] if agy_default else [])  # unknown default: no check
    if checked:
        limits = dict(POOL_LIMITS) if a.pool_limit is None else dict.fromkeys(POOL_LIMITS, a.pool_limit)
        chosen, skipped = pick_model(checked, usage_groups(), limits)
        if not chosen:
            print(f"agy pools exhausted: {'; '.join(skipped)}; run this work natively")
            sys.exit(3)
        if len(checked) > 1:
            pick_line = f"model pick: {chosen} (skipped: {'; '.join(skipped) or 'none'})"
    a.model = chosen if candidates else None  # None: agy keeps its own default

    cwd = str(Path(a.cwd).resolve())
    before = git_status(cwd)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = LOG_DIR / f"{stamp}.ndjson"

    # per-Claude-session activity file, read by ~/.claude/statusline.py
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    state_path = (SESSION_DIR / sid / f"{stamp}-{os.getpid()}.json") if sid else None
    state = {"state": "running", "model": a.model or default_model(), "started": time.time(), "timeout_s": a.timeout * 60,
             "ctx": 0, "tokens": 0, "cwd": cwd, "pid": os.getpid()}

    def save_state(**kw):
        if not state_path:
            return
        state.update(kw, updated=time.time())
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            os.replace(tmp, state_path)
        except OSError:
            pass

    save_state()
    t0 = time.time()
    recovered = False
    with open(log_path, "w", encoding="utf-8") as log:
        run = run_agy(build_cmd(a, prompt), cwd, log, state, save_state)
        prev_id = run["conv_id"] or run["result"].get("conversation_id")
        if needs_recovery(run) and prev_id:
            # one automatic resume of the same conversation, same model/mode/cwd/permissions/timeout
            ra = argparse.Namespace(**vars(a))
            ra.resume, ra.cont = prev_id, False
            run = merge_runs(run, run_agy(build_cmd(ra, RECOVERY_PROMPT), cwd, log, state, save_state))
            recovered = True
    conv_id, result, tools, files, stderr, rc = (run[k] for k in ("conv_id", "result", "tools", "files", "stderr", "rc"))
    elapsed = time.time() - t0

    save_state(state="done", status=result.get("status") or ("ERROR" if rc else "UNKNOWN"))
    response = response_text(run)
    if not a.full and len(response) > MAX_RESPONSE_CHARS:
        response = response[:MAX_RESPONSE_CHARS] + f"\n…[truncated; full log: {log_path}]"

    after = git_status(cwd)
    changed = sorted(after - before) if (before is not None and after is not None) else None

    out = []
    out.append(f"agy status: {result.get('status', 'UNKNOWN')} (exit {rc}, {elapsed:.0f}s, mode {a.mode}"
               + (f", model {a.model}" if a.model else "") + ")")
    if pick_line:
        out.append(pick_line)
    if recovered:
        out.append("auto-recovered: resumed once after a denied action")
    out.append(f"conversation_id: {conv_id or result.get('conversation_id')}  (resume with --resume <id>)")
    if result.get("error"):
        out.append(f"error: {short(result['error'], 500)}")
    if tools:
        errors = [t for t in tools if "[ERROR" in t]
        if len(tools) <= MAX_TOOL_LINES:
            out.append("tools used:")
            out += [f"  - {t}" for t in tools]
        else:  # summarise instead of flooding Claude's context
            counts = {}
            for t in tools:
                counts[t.split(" ", 1)[0]] = counts.get(t.split(" ", 1)[0], 0) + 1
            out.append(f"tools used ({len(tools)}): " + ", ".join(f"{k}×{v}" for k, v in counts.items()))
            out += [f"  - {t}" for t in errors[:10]]
    if files:
        out.append("files written: " + ", ".join(dict.fromkeys(files)))
    if changed is not None:
        out.append("git status delta: " + (", ".join(changed) if changed else "none"))
    denied = result.get("denied_actions") or []
    if denied:
        out.append("DENIED (needs --allow-cmd / --allow-rule / --yolo): "
                   + ", ".join(f"{d.get('action')}:{d.get('display_name')}" for d in denied))
    u = result.get("usage") or {}
    if u:
        fresh, cached = u.get("input_tokens", 0), u.get("cache_read_tokens", 0)
        hit = cached / (fresh + cached) * 100 if fresh + cached else 0
        out.append(f"tokens: in {fresh} + cached {cached} ({hit:.0f}% cache) / out {u.get('output_tokens', 0)} "
                   f"/ thinking {u.get('thinking_tokens', 0)} · agy context now ~{state['ctx'] // 1000}k")
        if state["ctx"] > CTX_COMPACT_HINT:
            out.append("hint: agy context is large — next follow-up use --resume <id> --compact, or start fresh")
    err = "\n".join(l for l in stderr.splitlines() if l.strip())
    if err and (rc != 0 or denied or not response):
        out.append("stderr: " + short(err, 800))
    out.append(f"log: {log_path}")
    out.append("")
    out.append("----- agy response -----")
    out.append(response or "(empty response)")

    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))
    err_text = result.get("error") or ""
    err_text = err_text if isinstance(err_text, str) else json.dumps(err_text, ensure_ascii=False)
    if result.get("status") != "SUCCESS" and is_quota_error(err_text + "\n" + stderr):
        print("\n".join([
            "",
            f"HANDOFF: agy pool exhausted mid-run; continue natively (Agent tool, {native_fallback(a.review)}).",
            f"conversation_id: {conv_id or result.get('conversation_id')}",
            "files written: " + (", ".join(dict.fromkeys(files)) or "(none)"),
            "git status delta: " + ("unknown" if changed is None else ", ".join(changed) or "(none)"),
            "last response:",
            response or "(none)",
        ]))
        sys.exit(4)
    sys.exit(0 if rc == 0 and result.get("status") == "SUCCESS" else 1)


if __name__ == "__main__":
    main()
