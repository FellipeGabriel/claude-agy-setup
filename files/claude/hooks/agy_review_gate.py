"""Claude Code Stop hook: block the stop when this turn did a big or sensitive change after the last review gate.

The turn starts at the last real human prompt. Events come from the main transcript after it and from
every subagent transcript line stamped at or after it. WORK is a file edit or a shell command that writes
files (a subagent counts through its own transcript, not its spawn); a REVIEW (a shell segment that runs
agy_task.py --review or codex_task.py --review, not a mere mention in quotes, comments or heredocs) clears
the work before it.
The pending work blocks only when it reaches MIN_LINES changed lines, MIN_FILES files, or touches a
SENSITIVE path (hooks, settings, rules, skills, CLAUDE.md, CI workflows, migrations).
"""
import datetime
import collections
import json
import os
import re
import sys
import tempfile

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
MIN_LINES = 50
MIN_FILES = 3
UNSIZED_LINES = 25  # a shell write whose size the hook cannot see
SENSITIVE = re.compile(r"(?:^|/)\.claude/|(?:^|/)(?:hooks|rules|skills|migrations?)/|(?:^|/)\.github/workflows/"
                       r"|(?:^|/)(?:settings(?:\.local)?\.json|claude\.md)$", re.I)
NOT_PROMPT_PREFIXES = ("<task-notification>", "<system-reminder>", "<local-command-")
MAX_LISTED = 8
GATE = ('python "__HOME__/.claude/skills/agy/scripts/agy_task.py" --review --cwd <repo> '
        '--prompt-file <brief with goal, success criteria, the diff, and evidence you ran yourself>')
CODEX_GATE = ('python "__HOME__/.claude/skills/codex/scripts/codex_task.py" --review --cwd <repo> '
              '--prompt-file <brief with goal, context/diff, constraints, and done_when>')
REVIEW_SCRIPTS = ("agy_task.py", "codex_task.py")

# Shell write heuristics. REDIRECT runs on scan()'s masked text and its "t" group names the target; for
# the others every path-like token in the same segment (or heredoc body) is a possible target.
REDIRECT = re.compile(r"(?:^|[\s;|&(])\d?>>?\|?\s*(?!&)(?P<t>\"[^\"]*\"|'[^']*'|[^\s;|&)]+)")
WRITE_COMMANDS = re.compile(
    r"\bsed\b[^\n]*?\s-[a-zA-Z]*i|\bperl\b[^\n]*?\s-[a-zA-Z]*i"
    r"|(?:^|[\s(])(?:tee|cp|mv|rm|Copy-Item|Move-Item|Remove-Item)\s"
    r"|\b(?:Set-Content|Out-File|Add-Content)\b|\bNew-Item\b[^\n]*-ItemType\s+['\"]?File", re.I)
PYTHON_WRITES = re.compile(
    r"\.write_(?:text|bytes)\(|\bopen\([^)]*,\s*(?:mode\s*=\s*)?['\"][^'\"]*[wax]|(?<!stdout)(?<!stderr)\.write\(")
HEREDOC_HEAD = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1")
PYTHON_EXE = re.compile(r"(?:python[\d.]*|py)(?:\.exe)?", re.I)
ENV_ASSIGN = re.compile(r"[A-Za-z_]\w*=")
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;\n]|\|(?!\|)")
PATH_TOKEN = re.compile(r"[A-Za-z]:[\\/][^\s'\"<>|;,)]*|(?<![\w.])[~.]?/[^\s'\"<>|;,)]+")
NULL_TARGETS = {"/dev/null", "nul", "$null"}


def norm(path: str) -> str:
    return path.replace("\\", "/").lower()


SENSITIVE_TOKEN_SPLIT = re.compile(r"[\s;|&<>()=,]+")


def touches_sensitive(*texts) -> bool:
    return any(SENSITIVE.search(norm(tok.strip("\"'`"))) for text in texts
               for tok in SENSITIVE_TOKEN_SPLIT.split(text) if tok)


TEMP_ROOT = norm(tempfile.gettempdir()).rstrip("/") + "/"


def exempt(path: str) -> bool:
    p = norm(path.strip("\"'"))
    projects = p.find("/.claude/projects/")
    if projects >= 0 and "/memory/" in p[projects:]:
        return True
    return (p.startswith(TEMP_ROOT) or p.startswith("/tmp/") or "/temp/" in p or "/tmp/" in p
            or "scratchpad" in p)


SHELL_VAR_SET = re.compile(r"(?:^|[\s;&|(])\$?([A-Za-z_]\w*)\s*=\s*(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|)\"']+)")


def expand_vars(cmd: str) -> str:
    """Substitute $NAME and ${NAME} with the literal value the command assigns once in real shell syntax.

    Assignments inside quotes, comments or heredoc bodies don't count, and a name assigned more than once is
    left alone, so a later or embedded assignment can never redirect a write to an exempt path.
    """
    masked, plain, _ = scan(cmd)
    found = [(m.group(1), plain[m.start(2):m.end(2)].strip("\"'")) for m in SHELL_VAR_SET.finditer(masked)]
    counts = collections.Counter(name for name, _ in found)
    values = {name: value for name, value in found if counts[name] == 1}
    for name, value in values.items():
        cmd = re.sub(r"\$(?:\{" + name + r"\}|" + name + r"\b)", lambda _m: value, cmd)
    return cmd


def line_count(text) -> int:
    return text.count("\n") + 1 if isinstance(text, str) and text else 0


def scan(cmd: str):
    """Return (masked, plain, bodies); masked and plain are as long as cmd, so offsets map across.

    masked turns quoted text, comments and heredoc bodies into "_", leaving only real shell syntax.
    plain keeps quoted text but blanks comments and heredoc bodies; bodies lists the heredoc bodies.
    """
    n = len(cmd)
    masked, plain, bodies, pending = list(cmd), list(cmd), [], []

    def blank(a: int, b: int, keep_plain: bool = True) -> None:
        for k in range(a, b):
            masked[k] = "_"
            if not keep_plain:
                plain[k] = " "

    i = 0
    while i < n:
        c = cmd[i]
        if c == "\\":
            i += 2
        elif c == "'":
            j = cmd.find("'", i + 1)
            j = n if j < 0 else j
            blank(i + 1, j)
            i = j + 1
        elif c == '"':
            j = i + 1
            while j < n and cmd[j] != '"':
                j += 2 if cmd[j] == "\\" else 1
            j = min(j, n)
            blank(i + 1, j)
            i = j + 1
        elif c == "#" and (i == 0 or cmd[i - 1] in " \t\n;|&("):
            j = cmd.find("\n", i)
            j = n if j < 0 else j
            blank(i, j, keep_plain=False)
            i = j
        elif cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            m = HEREDOC_HEAD.match(cmd, i)
            if m:
                pending.append(m.group(2))
            i = m.end() if m else i + 2
        elif c == "\n" and pending:
            pos = end = i + 1
            for delim in pending:
                start = pos
                while pos < n:
                    e = cmd.find("\n", pos)
                    e = n if e < 0 else e
                    if cmd[pos:e].strip() == delim:
                        bodies.append(cmd[start:pos])
                        end, pos = e, e + 1
                        break
                    pos = e + 1
                else:
                    bodies.append(cmd[start:n])
                    end = pos = n
            blank(i + 1, end, keep_plain=False)
            pending, i = [], end
        else:
            i += 1
    return "".join(masked), "".join(plain), bodies


def segments(masked: str, plain: str):
    """Split on && || ; | and newlines outside quotes; yield the (masked, plain) slice of each segment."""
    pos = 0
    for m in list(SEGMENT_SPLIT.finditer(masked)) + [None]:
        end = m.start() if m else len(masked)
        yield masked[pos:end], plain[pos:end]
        pos = m.end() if m else end


def invokes_review(masked: str, plain: str) -> bool:
    """True when the segment runs agy_task.py or codex_task.py, directly or via python, with a standalone --review."""
    tokens = [plain[m.start():m.end()].replace('"', "").replace("'", "")
              for m in re.finditer(r"\S+", masked)]
    i = 0
    while i < len(tokens) and (tokens[i] in ("&", "{", "(") or ENV_ASSIGN.match(tokens[i])):
        i += 1
    if i < len(tokens) and PYTHON_EXE.fullmatch(tokens[i].replace("\\", "/").rsplit("/", 1)[-1]):
        i += 1
        while i < len(tokens) and tokens[i].startswith("-"):
            if tokens[i] in ("-c", "-m", "-h", "--help", "-V", "--version"):
                return False
            i += 2 if tokens[i] in ("-X", "-W") else 1
    if i >= len(tokens):
        return False
    base = tokens[i].replace("\\", "/").rsplit("/", 1)[-1].lower()
    if base not in REVIEW_SCRIPTS:
        return False
    rest = tokens[i + 1:]
    if "--" in rest:
        rest = rest[:rest.index("--")]
    if "-h" in rest or "--help" in rest:
        return False
    if base == "codex_task.py" and "--investigate" in rest:
        return False
    return "--review" in rest


def writes_files(masked: str, plain: str, bodies: list) -> bool:
    """True unless the command writes nothing, or every target it writes can be shown exempt."""
    targets, unknown = [], []
    for m_seg, p_seg in segments(masked, plain):
        for m in REDIRECT.finditer(m_seg):
            t = p_seg[m.start("t"):m.end("t")].strip("\"'")
            if norm(t) not in NULL_TARGETS:
                targets.append(t)
        if WRITE_COMMANDS.search(p_seg) or PYTHON_WRITES.search(p_seg):
            unknown.append(p_seg)
    unknown += [b for b in bodies if PYTHON_WRITES.search(b) or WRITE_COMMANDS.search(b)]
    for text in unknown:
        paths = PATH_TOKEN.findall(text)
        if not paths:
            return True
        targets += paths
    return any(not exempt(t) for t in targets)


def is_prompt(entry: dict) -> bool:
    if (entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain")
            or entry.get("isCompactSummary")):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content.strip()
        return bool(text) and not text.startswith(NOT_PROMPT_PREFIXES)
    if not isinstance(content, list):
        return False
    blocks = [b for b in content if isinstance(b, dict)]
    if any(b.get("type") == "tool_result" for b in blocks):
        return False
    return any(b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip()
               and not b["text"].strip().startswith(NOT_PROMPT_PREFIXES) for b in blocks)


def read_jsonl(path: str) -> list:
    entries = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


def classify(name, args: dict):
    """Return ("work", (label, lines, sensitive)), ("review", None) or None for one tool call."""
    if name in EDIT_TOOLS:
        path = args.get("file_path") or args.get("notebook_path")
        if isinstance(path, str) and path and not exempt(path):
            pieces = [args] + [e for e in args.get("edits") or () if isinstance(e, dict)]
            lines = sum(max(line_count(e.get(k)) for k in ("old_string", "new_string", "content", "new_source"))
                        for e in pieces)
            return "work", (path, lines, bool(SENSITIVE.search(norm(path))))
    elif name in SHELL_TOOLS:
        cmd = args.get("command")
        if isinstance(cmd, str):
            cmd = expand_vars(cmd)
            masked, plain, bodies = scan(cmd)
            if any(invokes_review(m, p) for m, p in segments(masked, plain)):
                return "review", None
            if writes_files(masked, plain, bodies):
                first = " ".join(cmd.split())
                label = f"{name.lower()}: {first}"
                label = label if len(label) <= 80 else label[:77] + "..."
                lines = max(UNSIZED_LINES, sum(line_count(b) for b in bodies))
                return "work", (label, lines, touches_sensitive(plain, *bodies))
    return None


def events_of(entries, default_ts: str):
    ts = default_ts
    for entry in entries:
        ts = entry.get("timestamp") if isinstance(entry.get("timestamp"), str) else ts
        if entry.get("type") != "assistant":
            continue
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                args = block.get("input")
                event = classify(block.get("name"), args if isinstance(args, dict) else {})
                if event:
                    yield ts, event


def epoch(ts: str):
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def subagent_entries(transcript_path: str, start_ts: str):
    folder = os.path.join(os.path.splitext(transcript_path)[0], "subagents")
    if not os.path.isdir(folder):
        return
    since = epoch(start_ts)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not name.endswith(".jsonl"):
            continue
        if since is not None and os.path.getmtime(path) < since - 2:
            continue
        yield [e for e in read_jsonl(path)
               if not start_ts or (isinstance(e.get("timestamp"), str) and e["timestamp"] >= start_ts)]


def pending_work(transcript_path: str) -> list:
    entries = read_jsonl(transcript_path)
    start = max((i for i, e in enumerate(entries) if is_prompt(e)), default=0)
    start_ts = entries[start].get("timestamp") if entries else None
    start_ts = start_ts if isinstance(start_ts, str) else ""
    events = list(events_of(entries[start:], start_ts))
    for sub in subagent_entries(transcript_path, start_ts):
        events += events_of(sub, start_ts)
    events.sort(key=lambda e: e[0])  # stable: main-transcript order wins ties
    work = {}
    for _, (kind, item) in events:
        if kind == "review":
            work = {}
        else:
            label, lines, sensitive = item
            old_lines, old_sensitive = work.get(label, (0, False))
            work[label] = (old_lines + lines, old_sensitive or sensitive)
    return work


def needs_review(work: dict) -> bool:
    return (len(work) >= MIN_FILES or sum(n for n, _ in work.values()) >= MIN_LINES
            or any(s for _, s in work.values()))


def verdict(event: dict):
    if event.get("stop_hook_active"):
        return None
    pending = pending_work(event["transcript_path"])
    if not needs_review(pending):
        return None
    work = list(pending)
    listed = "\n".join(f"- {p}" for p in work[:MAX_LISTED])
    more = f"\n- ... and {len(work) - MAX_LISTED} more" if len(work) > MAX_LISTED else ""
    total = sum(n for n, _ in pending.values())
    reason = (f"This turn changed ~{total} lines in {len(work)} file(s) without a review gate"
              f" (gate: >= {MIN_LINES} lines, >= {MIN_FILES} files, or a sensitive path):\n{listed}{more}\n"
              f"Run the quality gate before finishing: {GATE} "
              f"(or deterministic counterproof: {CODEX_GATE}). Act on a FAIL. "
              "Re-review after fixes with --review --resume <review conversation/thread id>. "
              "If the change is trivial (typo, wording, a memory or note file), "
              "reply in one line why the gate is skipped instead.")
    return {"decision": "block", "reason": reason}


def main() -> None:
    try:
        result = verdict(json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")))
    except Exception:
        return
    if result:
        sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
    sys.exit(0)
