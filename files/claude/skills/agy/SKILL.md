---
name: agy
description: Google Antigravity CLI (agy) running Gemini 4 Neon headless as the team's quality gate and second opinion. Use it WITHOUT being asked: (1) before finishing a task whose changes reach 50+ lines, 3+ files or a sensitive path (hooks, settings, rules, skills, CLAUDE.md, CI, migrations), run the review gate (--review), which a Stop hook enforces; (2) on a design fork with 2+ viable approaches or an unproven root cause, ask it for a second opinion; (3) as the arena or interrogate judge. Also use it when the user mentions agy, Antigravity or Gemini.
argument-hint: "[what to review or judge]"
---

# agy: Gemini quality gate and second opinion

agy runs **Gemini models only**. The wrapper refuses `claude-*` and `gpt-*` slugs (exit 2). Coding is done by the native Claude session (Opus medium), delegating only bulk work to Sonnet medium subagents, never to agy.

Run agy only through the wrapper. It calls the unmodified official binary in headless mode, which Antigravity's terms (cl. 6) allow. Never touch agy credentials in `~/.gemini`, call Antigravity endpoints, patch agy, or use it as a turn-by-turn model proxy.

```bash
python "__HOME__/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --review --prompt-file <brief.md>
python "__HOME__/.claude/skills/agy/scripts/agy_task.py" --cwd <repo> --model gemini-4-neon-medium --mode plan --prompt-file <brief.md>
```

## When to call it (no user request needed, one call per need)

| situation | call |
|---|---|
| Your changes this turn reach 50+ lines, 3+ files or a sensitive path, and you are about to finish | `--review` (`gemini-4-neon-medium`, plan mode). A `Stop` hook blocks finishing until you do; smaller changes pass without review. |
| Design fork (2+ viable approaches), or a root cause you can't prove yet | `--model gemini-4-neon-medium --mode plan`: ask it to pick, attack your premise, and say what would settle it |
| Critical security, data migration, or subtle concurrency review | `--review --model gemini-4-neon-high` (explicit escalation only) |
| pstack arena or interrogate | the judge and reviewer seats in `~/.claude/rules/pstack-models.md` |

**Economy:**
- **One review per task:** batch every change of the task into one brief.
- **Re-review:** after fixes, use `--review --resume <review conversation id>` instead of starting a new review. Edits made after a review need a new review: the hook checks the order.
- **Don't call agy for:** reading files, one-line answers, or anything you can settle yourself in a couple of tool calls.

## The review brief

The reviewer sees none of this conversation. Its rules are in `review_gate.md`, which the wrapper inlines. Give it:

```markdown
<context>Goal, success criteria, repo paths of the changed files.</context>
<evidence>Commands YOU ran just now, with verbatim output and exit codes (tests, build, lint, a real run).</evidence>
<diff>git diff (or diff -u against a backup when the files aren't in git)</diff>
<task>Review this change. Also judge these open questions: …</task>
```

It answers with blocking findings (`file:line`, failure scenario, smallest fix) and `VERDICT: PASS` or `VERDICT: FAIL` plus the proofs it requires. On `FAIL`, apply small/localized fixes directly in the main session or batch all findings into ONE `sonnet medium` subagent, verify again yourself, then re-review with `--review --resume <id>`. Max **2 rounds** (initial review + at most 1 re-review); after that you decide and say why.

## Flags

| flag | use |
|---|---|
| `--review` | review gate: inlines `review_gate.md`, defaults to `gemini-4-neon-medium` and plan mode |
| `--model` | a Gemini slug (`gemini-4-neon-medium` default; `gemini-4-neon-high` only for critical escalation). A comma list picks the first with room in its pool (limit 90%, 5h and weekly) |
| `--mode plan` / `accept-edits` | read-only (reviews, opinions) / may edit (rare; agy isn't the workhorse) |
| `--resume ID` | continue a conversation (keeps context and cache) |
| `--compact` | with `--resume`, compact a large conversation first |
| `--full` | don't truncate the answer (default cap 8k characters) |

**pstack:** each new conversation starts with pstack's `worker.md` operator rules. pstack is also installed inside agy.

**Long prompts:** above 8k characters, the prompt goes through stdin (stream-json). Large diffs are fine.

**Exit codes:**
- `0` ok;
- `1` failed;
- `2` model not allowed;
- `3` Gemini pool exhausted before starting: fall back to `codex_task.py --review` (cross-vendor GPT-6.3 Astra medium) first, or run the seat natively (`opus medium` for reviews, `sonnet medium` otherwise) and say so;
- `4` `HANDOFF`, the pool ran out mid-run: same fallback, and pass along the HANDOFF block.

**Denied tool calls:** a run that ended empty after a denied tool call is retried once automatically (`auto-recovered`).

**Long reviews:** run them with Bash `run_in_background: true` and wait for the notification.
