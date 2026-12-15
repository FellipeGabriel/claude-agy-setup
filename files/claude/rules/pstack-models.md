# pstack model configuration (Claude Code). One line per role. Delete a line to fall back to the skill default.
# Workflow rules (who does what, when to delegate, the review gate) live in ~/.claude/CLAUDE.md; this file only maps roles to models.
# The main session (Opus medium) does most work itself; the roles below apply when a pstack skill spawns them.
# `agy <slug>` runs through the agy skill (pool limit 90%); `codex <slug> <effort>` runs through the codex skill. Neither runs through the Agent tool and neither is dropped.
#   agy exit 3/4 (Gemini pool exhausted): fall back to `codex gpt-6.3-astra medium`, then `native:` if Codex also hits exit 4.
#   codex exit 4 (OpenAI rate limit): fall back to `agy gemini-4-neon-medium`, then `native:`.
# Escalation: sonnet medium -> opus medium -> opus high (rare, say why). Never xhigh. No Fable on this plan.
# defaults: 3
# budget: small (Opus medium works directly, Sonnet medium for delegated bulk work, Codex GPT-6.3 Astra medium investigates/counterproves, agy Gemini Neon medium judges)
feature, refactoring: sonnet medium > opus medium
bug-fix: sonnet medium > opus medium
perf-issue: sonnet medium > opus medium
hillclimb: sonnet medium > opus medium
swarm workers: sonnet medium
judgment and prose: opus medium
investigation: codex gpt-6.3-astra medium   (fallback: agy gemini-4-neon-medium, native: opus medium)
review: agy gemini-4-neon-medium | codex gpt-6.3-astra medium   (native: opus medium)
arena runners: sonnet medium, opus medium
arena cross-judge pool: agy gemini-4-neon-medium, codex gpt-6.3-astra medium
interrogate reviewers: agy gemini-4-neon-medium, codex gpt-6.3-astra medium, opus medium
