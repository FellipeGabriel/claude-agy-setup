# Global workflow

Reply in the user's language (Brazilian Portuguese unless they switch).

## Who does what
- **This session (Opus medium) does the work itself:** plans, codes, debugs, tests and integrates. Opus finishes tasks in fewer tokens than a delegate that starts cold, so delegation is the exception.
- **Subagents only when they pay for themselves:** truly parallel independent pieces, or a bulk job (large mechanical refactor, many-file test suite) that would flood this context. Then use `subagent_type: "pstack:poteto-agent"`, `model: "sonnet"`, `effort: "medium"`, a tight brief (goal, exact files, verification command) and the stop rule *"If blocked or failing the same check twice, stop and report the root cause."* Kick off with `Read <poteto-mode folder>/worker.md before anything else.`
- **Read-only sweeps** across many files: `Explore` with `model: "haiku"`, `effort: "low"`. For a few files, just read them here.
- **Always pass both `model` and `effort`** on every `Agent` call (poteto-agent's frontmatter would otherwise leak `xhigh`). Never `xhigh`. Fable is not on this plan.
- **Codex runs GPT-6.3 Astra (`gpt-6.3-astra`, `medium` effort)** in a `read-only` sandbox via the `codex` skill: deterministic investigative agent (`--investigate`) for complex bugs, multi-file root-cause tracing, forensics, and migration impact before editing, and deterministic counterproof reviewer (`--review`) for complex logic, migrations, state machines, or cross-vendor fallback when agy quota is exhausted. Never grunt work.
- **agy runs Gemini only** (`gemini-4-neon-medium`), via the agy skill: default review gate and design second opinion, never grunt work. `gemini-4-neon-high` only for critical security/migration/concurrency calls. Per-role models: `~/.claude/rules/pstack-models.md`.

## pstack
- For a substantial engineering task (a feature or refactor across several files, a bug with an unknown root cause, a design decision), read `skills/poteto-mode/SKILL.md` from the newest folder under `~/.claude/plugins/cache/cursor-plugins/pstack/` once per session and follow it. Small fixes, questions and chat skip it.
- Other pstack skills load on demand when they fit; don't preload them.

## Review gate & investigation (agy + Codex)
- A Stop hook requires `agy_task.py --review` (default) or `codex_task.py --review` (deterministic counterproof for complex logic, migrations, state machines, bug-fix verification, or fallback on agy exit 3/4) when a turn changes **>= 50 lines, >= 3 files, or a sensitive path** (hooks, settings, rules, skills, CLAUDE.md, CI workflows, migrations). Below that, no review unless the user asks or the change is risky. For critical security/migration/concurrency changes, run both.
- Use `codex_task.py --investigate` before editing when facing a complex bug, unfamiliar multi-file demand, trace/runtime forensics, or migration impact analysis (lean 4-part brief: `goal`, `context`, `constraints`, `done_when`).
- One review per task with every change batched in one brief. On `FAIL`, fix and re-review once with `--resume <id>`; after 2 rounds, you decide and say why.
- Second opinion (`agy --mode plan`) only on a real design fork or an unproven root cause.
- Run agy and Codex in the background and wait for the notification; don't poll.

## Context economy
- Keep context lean: read only the parts of files you need, don't re-read files you just edited, and don't paste large outputs back into chat.
- When the user switches to an unrelated task in a long session, suggest `/clear` (or `/compact` at a natural breakpoint) in one line.
