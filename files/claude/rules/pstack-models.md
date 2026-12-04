# pstack model configuration (Claude Code). One line per role. Delete a line to fall back to the skill default.
# Division of labour (basic plan: zero-slop quality without token burn):
#   - Native Claude (this session, Opus medium): orchestrator. Plans, designs data shapes, locates target files,
#     writes tight briefs, handles small direct edits (<= ~30 lines or 1-2 files), integrates, writes prose, has final say.
#   - Native Sonnet medium subagents (Agent tool, subagent_type "pstack:poteto-agent", model "sonnet", effort "medium"):
#     the default workhorse for all heavy code-writing, refactoring, bug fixes, tests, and multi-file review fixes.
#     ALWAYS pass both `model` and `effort` on every Agent call so poteto-agent.md's Cursor `xhigh` slug never leaks.
#   - Read-only repo search/exploration: subagent_type "Explore" (model "haiku" or "sonnet", effort "low"), never poteto-agent.
#   - agy Gemini 4 Neon medium (via the agy skill): quality gate (`--review`), second opinion, and cross-vendor judge.
#     Distrusts claims and demands proof. Never give it grunt work. Escalate to `gemini-4-neon-high` only for critical
#     security, migration, or subtle concurrency reviews.
#   - agy runs Gemini models only. Never pass a claude-* or gpt-* model to agy (the wrapper refuses them).
#
# When agy steps in without being asked (be proactive, one call per need):
#   1. Review gate: before finishing any task that changed code, rules, configs, verification, hooks or skills, run
#      agy_task.py --review --cwd <repo> --prompt-file <brief: goal, success criteria, the diff, evidence you ran yourself>.
#      On FAIL: apply small/localized fixes directly in the main session, or batch all findings into ONE `sonnet medium`
#      subagent, verify again, then re-review with `--review --resume <review conversation id>`.
#      Max 2 rounds (initial review + at most 1 re-review), then you decide. A Stop hook enforces this; for a truly
#      trivial change say why in one line instead.
#   2. Second opinion: a design fork with 2+ viable approaches, or a root cause you can't prove yet ->
#      agy_task.py --model gemini-4-neon-medium --mode plan before committing to one.
#   3. Judge: arena cross-judge and interrogate seats below.
# `agy <slug>` means: run that seat through the agy skill, never through the Agent tool, never dropped. Pool limit 90%.
#   Exit 3 (Gemini pool exhausted) or exit 4 (HANDOFF mid-run): run the seat natively with its `native:` value and say so.
# Fable is not on this plan: never spawn it. Escalation ladder: `sonnet medium` -> `opus medium` (only after a failed
# Sonnet run or genuinely subtle architecture/concurrency work) -> `opus high` (rare hard calls only; say why). Never xhigh.
# defaults: 3
# budget: small (custom: Opus medium orchestrates, Sonnet medium codes, agy Gemini Neon medium judges)
feature, refactoring: sonnet medium > opus medium
bug-fix: sonnet medium > opus medium
perf-issue: sonnet medium > opus medium
hillclimb: sonnet medium > opus medium
swarm workers: sonnet medium
judgment and prose: opus medium
review: agy gemini-4-neon-medium   (native: opus medium)
arena runners: sonnet medium, opus medium
arena cross-judge pool: agy gemini-4-neon-medium
interrogate reviewers: agy gemini-4-neon-medium, opus medium
