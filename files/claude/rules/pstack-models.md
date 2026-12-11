# pstack model configuration (Claude Code). One line per role. Delete a line to fall back to the skill default.
# Workflow rules (who does what, when to delegate, the review gate) live in ~/.claude/CLAUDE.md; this file only maps roles to models.
# The main session (Opus medium) does most work itself; the roles below apply when a pstack skill spawns them.
# `agy <slug>` means: run that seat through the agy skill, never through the Agent tool, never dropped. Pool limit 90%.
#   Exit 3 (Gemini pool exhausted) or exit 4 (HANDOFF mid-run): run the seat natively with its `native:` value and say so.
# Escalation: sonnet medium -> opus medium -> opus high (rare, say why). Never xhigh. No Fable on this plan.
# defaults: 3
# budget: small (Opus medium works directly, Sonnet medium for delegated bulk work, agy Gemini Neon medium judges)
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
