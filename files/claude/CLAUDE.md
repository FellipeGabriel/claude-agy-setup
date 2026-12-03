# Global workflow

Reply in the user's language (Brazilian Portuguese unless they switch).

## pstack is the default engineering mode
- Any non-trivial engineering task (writing or changing code, debugging, review, investigation, refactor, design, PRs, writing skills) runs in pstack's poteto-mode, even when the user doesn't type `/pstack:poteto-mode`. At the start of such a task, once per session: read `skills/poteto-mode/SKILL.md` and `docs/harness/claude-code.md` from the newest version folder under `~/.claude/plugins/cache/cursor-plugins/pstack/`, then follow them. Pure chat or a one-line answer skips it.
- Model per role: `~/.claude/rules/pstack-models.md` (read it if its lines aren't in context). Fable is not on this plan. Opus at medium; high only for hard calls.
- Team roles (details in the rules file):
  - This session (native Claude) orchestrates.
  - Native Opus medium subagents do the heavy work. Native Sonnet is the last resort.
  - agy runs Gemini only. Gemini Neon high is the quality gate (`--review`) and the judge. It distrusts claims and demands proof. Never give it grunt work.
  - Every `agy …` role runs via the agy skill and is never silently dropped.
- Use agy without being asked, once per need:
  - Review gate before finishing any task that changed code, rules, configs, verification, hooks or skills. A Stop hook enforces it.
  - Second opinion (`--mode plan`, Gemini Neon high) on a design fork or an unproven root cause.
  - Example of the failure to avoid: editing three files, running the tests yourself, and replying "done" without the gate.
- Every subagent kickoff starts with `Read <poteto-mode folder>/worker.md before anything else.` For agy runs, the agy wrapper inlines worker.md automatically.

## Token economy
- Keep summaries in the main thread, bulk work in subagents or agy. Don't delegate what takes a couple of tool calls.
- Long agy or subagent runs go to the background; wait for the notification instead of polling.
