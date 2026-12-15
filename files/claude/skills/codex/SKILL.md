---
name: codex
description: OpenAI Codex CLI running GPT-6.3 Astra (medium effort) headless as the team's deterministic investigative agent and cross-vendor counterproof reviewer. Use it WITHOUT being asked: (1) to investigate complex bugs, multi-file root causes, trace/runtime forensics, or migration impact before editing (--investigate); (2) as a deterministic review gate (--review) for complex logic, migrations, state machines, bug-fix verification, or as cross-vendor fallback when agy quota is exhausted; (3) as an arena cross-judge or interrogate reviewer. Also use it when the user mentions codex, OpenAI, or GPT-6.3 Astra.
argument-hint: "[what to investigate or review]"
---

# codex: GPT-6.3 Astra (medium) investigator and deterministic counterproof

Codex runs **GPT-6.3 Astra (`gpt-6.3-astra`) at `medium` reasoning effort** by default. OpenAI's benchmarks and guidance position `medium` effort as the efficiency sweet spot for multi-file debugging, code migration, and deterministic agentic verification. Coding is done by the native Claude session (Opus medium), delegating only bulk/parallel work to Sonnet medium subagents; Codex investigates and proves/disproves claims in a `read-only` sandbox.

The wrapper refuses `claude-*` / `gemini-*` models and blocks `xhigh`/`max`/`ultra`/`persistent` efforts (exit 2). It calls the unmodified official `codex exec` binary with `-c approval_policy="never"` and `-s read-only`.

```bash
python "__HOME__/.claude/skills/codex/scripts/codex_task.py" --cwd <repo> --investigate --prompt-file <brief.md>
python "__HOME__/.claude/skills/codex/scripts/codex_task.py" --cwd <repo> --review --prompt-file <brief.md>
```

## When to call it (no user request needed, one call per need)

| situation | call |
|---|---|
| Complex bug, unfamiliar multi-file demand, trace/runtime forensics, or migration impact analysis before editing | `--investigate` (`gpt-6.3-astra`, `medium`, `read-only`): trace real code paths, prove root cause with `file:line`, return smallest fix plan |
| Review gate on changes reaching 50+ lines, 3+ files, or a sensitive path involving complex logic, state machines, migrations, or bug-fix counterproof (satisfies the `Stop` hook) | `--review` (`gpt-6.3-astra`, `medium`, `read-only`): deterministic `VERDICT: PASS/FAIL` |
| `agy` Gemini pool exhausted (exit 3 / 4) on a review gate or second opinion | `--review` (cross-vendor fallback before dropping to native `opus medium`) |
| Critical security, data migration, or concurrency review | Run BOTH `agy --review` and `codex --review` (or escalate effort to `--effort high` with justification) |
| pstack `arena` or `interrogate` | cross-judge and reviewer seats in `~/.claude/rules/pstack-models.md` |

**Economy:**
- **Quick file discovery stays with `Explore` (`haiku`/`sonnet low`).** Use `codex --investigate` when you need deterministic reasoning over call chains, state, diffs, or logs, not simple grep.
- **One call per need:** batch related questions into a single brief; use `--resume <thread_id>` for follow-ups or re-reviews.
- **Never give Codex grunt work** (routine edits stay with native Sonnet medium subagents).

## Prompting GPT-6.3 Astra (OpenAI best practices)

OpenAI's `gpt-6.3-astra` guidance favors **subtractive, high-signal prompts** ("start by trimming"): do not pad the brief with generic coding style rules or formatting micromanagement. Structure every brief in 4 clean parts:

```markdown
<goal>Exact question to answer, bug to trace, or change to verify.</goal>
<context>Repo paths, stack traces, logs, commands run with verbatim output/exit codes, or git diff.</context>
<constraints>Architectural invariants, safety boundaries, and scope limits (read-only).</constraints>
<done_when>Concrete acceptance criteria: proven root cause with file:line, or VERDICT: PASS/FAIL with proofs.</done_when>
```

- Because Astra is highly persistent and tends to push forward if guardrails are loose, the wrapper always enforces `-s read-only` and `-c approval_policy="never"` for `--investigate` and `--review`.
- On a review `FAIL`, apply small/localized fixes directly or batch findings into ONE `sonnet medium` subagent, verify again yourself, then re-review with `--review --resume <thread_id>` (max **2 rounds** total).

## Flags

| flag | use |
|---|---|
| `--investigate` | read-only root-cause and impact investigation: prepends `investigate_prompt.md`, forces `-s read-only` |
| `--review` | deterministic review gate: prepends `review_gate.md`, forces `-s read-only`, satisfies the `Stop` hook |
| `--model` | OpenAI model slug (default `gpt-6.3-astra`; `claude-*` and `gemini-*` refused with exit 2) |
| `--effort` | `low`, `medium` (default), or `high` (critical escalation only; `xhigh`+ refused) |
| `--sandbox` | `read-only` (default) or `workspace-write` (only when edits are explicitly desired without `--review`/`--investigate`) |
| `--resume ID` | continue a previous Codex `thread_id` (keeps context and prompt cache) |
| `--ephemeral` | do not persist session files to disk (cannot be resumed later) |
| `--full` | do not truncate the response (default cap 8k characters) |
| `--no-pstack` | skip prepending pstack `worker.md` operator rules |

**pstack:** each new thread starts with pstack's `worker.md` operator rules as a cache-friendly prefix.

**Long prompts:** prompts are always passed via stdin (`codex exec ... -`), so large diffs never hit Windows command-line limits.

**Exit codes:**
- `0` ok;
- `1` failed;
- `2` model or effort not allowed;
- `4` `HANDOFF` (OpenAI rate limit / quota exhausted): fall back to `agy --review` (or native `opus medium` for reviews / `sonnet medium` otherwise) and say so.

**Long runs:** run them with Bash `run_in_background: true` and wait for the notification.
