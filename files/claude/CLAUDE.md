# Global workflow

Reply in the user's language (Brazilian Portuguese unless they switch).

## pstack is the default engineering mode
- Any non-trivial engineering task (writing or changing code, debugging, review, investigation, refactor, design, PRs, writing skills) runs in pstack's poteto-mode, even when the user doesn't type `/pstack:poteto-mode`. At the start of such a task, once per session: read `skills/poteto-mode/SKILL.md` and `docs/harness/claude-code.md` from the newest version folder under `~/.claude/plugins/cache/cursor-plugins/pstack/`, then follow them. Pure chat or a one-line answer skips it.
- Model per role: `~/.claude/rules/pstack-models.md` (read it if its lines aren't in context). Fable is not on this plan. Opus at medium; high only for hard calls.
- Team roles (details in the rules file):
  - This session (native Claude) orchestrates.
  - agy Claude Opus 5.5 is the workhorse. It always runs Opus and drains its pool to 98%.
  - agy Gemini Neon high is the quality gate (`--review`). It distrusts claims and demands proof. Never give it grunt work.
  - When agy's Claude pool is spent, before a run (exit 3) or mid-run (exit 4 HANDOFF), the work moves to native Opus medium. Native Sonnet is the last resort.
  - Every `agy …` role runs via the agy skill and is never silently dropped.
- Every subagent kickoff starts with `Read <poteto-mode folder>/worker.md before anything else.` For agy runs, the agy wrapper inlines worker.md automatically.

## Token economy
- Keep summaries in the main thread, bulk work in subagents or agy. Don't delegate what takes a couple of tool calls.
- Long agy or subagent runs go to the background; wait for the notification instead of polling.
