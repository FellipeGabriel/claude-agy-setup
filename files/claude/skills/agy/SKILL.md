---
name: agy
description: Delegates well-scoped coding, review or research tasks to Google Antigravity CLI (agy) running headless as a subagent that can read, edit files and run allowed commands, billed to Antigravity quota (Gemini or Claude models inside agy) instead of the user's Claude plan. Use when the user asks for agy/Antigravity/Gemini, wants a second opinion, wants parallel workers, or Claude quota is tight (see status line).
argument-hint: "[task for agy]"
---

# agy as a subagent

Run agy only through the wrapper. It calls the unmodified official binary in headless mode, which Antigravity's terms (cl. 6) allow.
Never touch agy credentials in `~/.gemini`, call Antigravity endpoints, patch agy, or use it as a turn-by-turn model proxy.

```bash
python "__HOME__/.claude/skills/agy/scripts/agy_task.py" --cwd <project root> [options] --prompt-file <brief.md>
```

| option | use |
|---|---|
| `--mode plan` | read-only analysis, review, research |
| `--mode accept-edits` (default) | edits files; shell only via `--allow-cmd "pytest"` (repeatable) or `--allow-rule` |
| `--model` / `--effort` | see the model table below; omit to use the user's default |
| `--resume ID` | follow-up in the same agy conversation (keeps its context and cache) |
| `--resume ID --compact` | compact a big agy conversation, then do the follow-up |
| `--yolo` | approves everything; only when the user asks |
| `--full` | don't truncate the answer (default cap is 8k characters) |

**pstack:** each new agy conversation starts with pstack's `worker.md` operator rules, so agy works as a poteto-mode delegate. pstack is also installed inside agy (59 skills, global rule `~/.gemini/config/rules/pstack.md`). `--no-pstack` turns this off.
Inside pstack playbooks, the `agy <slug>` roles in `~/.claude/rules/pstack-models.md` run through this wrapper. Those roles are the Gemini panel seats, the cross-vendor judge and the swarm workers.

The output gives status, `conversation_id`, tools, files written, git delta, DENIED actions, tokens with cache %, and agy's answer.
Exit 1 means it failed or didn't finish. Don't open the raw log unless you're debugging.

## When to delegate (token economy)

Every agy run starts with roughly 9–12k tokens of agy's own system prompt and tools, and the user's Claude session pays for the brief and the report.
- **Delegate:** self-contained chunks worth more than that overhead, such as a module, a test suite, a refactor across files, a long investigation, or a review. Also delegate when the user asks.
- **Don't delegate:** one-line edits, quick lookups, or anything you'd finish in a couple of tool calls. Doing those yourself is cheaper.
- **Batch:** one brief with three related subtasks beats three runs.
- **Never use `--agent`** unless asked. Custom agy agents use about 4x more Gemini quota.

## Model choice

Each model has its own role. A comma list picks the first model whose pool has room. Limits are Claude/GPT 98% and Gemini 90%, both windows. `--pool-limit` overrides both.

| role | how |
|---|---|
| workhorse: code, bugs, refactors, swarms, any heavy work | `--model claude-opus-5-5-medium`. Always Opus, never Sonnet in agy. |
| hard problem, or a medium run that failed its check | `--model claude-opus-5-5-high` |
| quality gate: review every delegated change before accepting it | `--review` (Gemini Neon high, plan mode). The brief carries the goal, success criteria, the diff and the evidence you ran yourself. It ends with `VERDICT: PASS/FAIL`. On FAIL, send the findings to the implementer with `--resume` and review again, up to 3 rounds. |
| cross-vendor judge / second opinion | `--model gemini-4-neon-high --mode plan` |

Never give Gemini grunt work, and never go below medium.

**Exit codes:**
- **3** means the listed pools were exhausted before starting. Do the work with a native Agent: Opus medium, or Sonnet medium only as a last resort.
- **4** means `HANDOFF`: the pool ran out mid-task. Spawn a native Opus medium Agent with the original brief plus the HANDOFF block (conversation id, files written, git delta, last answer) so it finishes the job.

**Denied tool calls:** a run that ended empty after a denied tool call is retried once automatically (`auto-recovered`).

Keep the model and effort fixed within one conversation. Changing them invalidates the cache.

## Writing the brief

agy sees none of this conversation. Write the brief to a scratchpad file using this layout. Context goes first and the instruction last (Google's prompting guidance for Gemini), and the stable part stays at the top so follow-ups reuse the cached prefix.

```markdown
<context>
Project: … (stack, key paths). Conventions: … Relevant files: path/a.py, path/b.py
</context>
<constraints>
Only touch: … Don't: … Done when: `pytest tests/x -q` passes.
</constraints>
<task>
The concrete instruction. End with: "Reply with: changed files, verification output, open questions. No code dumps."
</task>
```

- **Give a verification command** (tests, build, lint) and allow it with `--allow-cmd`. agy self-checks against it.
- **Use project rules for repeated standards:** if the same standards repeat across briefs, suggest that the user put them in `AGENTS.md` / `GEMINI.md` at the repo root, which agy loads itself. Don't paste them every time.
- **Ask for a short report.** You can read the diff yourself, so the report should not repeat it.

## Working loop

1. Small first brief, `--mode plan` if the approach is unclear. Then execute with `--resume <id>` in the same conversation.
2. **Follow-ups:** `--resume <id>` soon after the previous run. Gemini's implicit cache is best-effort and favours requests close together in time. Watch the cache % in the output.
3. If the report shows `agy context now` above about 120k, use `--compact` on the next follow-up, or start a fresh conversation with a new brief.
4. **Long runs:** use Bash `run_in_background: true` and wait for the notification instead of polling. In parallel, give each run disjoint files (or a git worktree).
5. **Verify yourself:** `git diff`, run the tests. You own the result.
6. **DENIED:** resume with the missing `--allow-cmd`. `authentication required`: ask the user to run `! agy` once.
