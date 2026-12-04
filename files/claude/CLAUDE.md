# Global workflow

Reply in the user's language (Brazilian Portuguese unless they switch).

## pstack is the default engineering mode
- Any non-trivial engineering task (writing or changing code, debugging, review, investigation, refactor, design, PRs, writing skills) runs in pstack's poteto-mode, even when the user doesn't type `/pstack:poteto-mode`. At the start of such a task, once per session: read `skills/poteto-mode/SKILL.md` and `docs/harness/claude-code.md` from the newest version folder under `~/.claude/plugins/cache/cursor-plugins/pstack/`, then follow them. Pure chat or a one-line answer skips it.
- Model per role: `~/.claude/rules/pstack-models.md` (read it if its lines aren't in context). Fable is not on this plan. Never use `xhigh`.
- Team roles (details in the rules file):
  - This session (native Opus medium) orchestrates: plans, designs data shapes, locates target files, handles small direct edits (<= ~30 lines or 1-2 files), integrates, and has the final say.
  - Native Sonnet medium subagents (`subagent_type: "pstack:poteto-agent"`, `model: "sonnet"`, `effort: "medium"`) do all heavy coding, refactoring, tests, and multi-file review fixes. Escalate to `opus medium` only if Sonnet fails the same check once or for genuinely subtle architecture/concurrency work.
  - Read-only exploration uses `Explore` (`model: "haiku"` or `"sonnet"`, `effort: "low"`), never `poteto-agent`.
  - agy runs Gemini only. Gemini Neon medium (`gemini-4-neon-medium`) is the quality gate (`--review`) and the judge. It distrusts claims and demands proof. Never give it grunt work. Escalate to `gemini-4-neon-high` only for critical security/migration/concurrency calls.
  - Every `agy …` role runs via the agy skill and is never silently dropped.
- Use agy without being asked, once per need:
  - Review gate before finishing any task that changed code, rules, configs, verification, hooks or skills. A Stop hook enforces it. Max 2 rounds (initial review + at most 1 re-review).
  - Second opinion (`--mode plan`, `gemini-4-neon-medium`) on a design fork or an unproven root cause.
  - Example of the failure to avoid: editing three files, running the tests yourself, and replying "done" without the gate.
- Every subagent kickoff starts with `Read <poteto-mode folder>/worker.md before anything else.` For agy runs, the agy wrapper inlines worker.md automatically.

## Token economy & anti-loop guardrails
- **Always pass both `model` and `effort`** on every `Agent` call (e.g. `model: "sonnet", effort: "medium"`). Never omit `effort` on `pstack:poteto-agent`, or its Cursor `xhigh` frontmatter may leak.
- **Don't spawn subagents for small work:** edits of <= ~30 lines, 1-2 files, or localized review fixes go directly in the main session.
- **Tight briefs, no wandering:** find exact file paths first (main thread `rg`/Read or `Explore` on `haiku`), then hand the Sonnet worker the exact goal, target files, verification command, and a **stop rule**: *"If blocked or failing the same check twice, stop and report root cause instead of looping."*
- **No review-fix churn:** on a review `FAIL`, fix small findings directly or batch all findings into ONE `sonnet medium` subagent, verify, and re-review once with `--review --resume <id>`.
- Keep summaries in the main thread, bulk work in subagents or agy. Long agy or subagent runs go to the background; wait for the notification instead of polling.
