# pstack model configuration (Claude Code). One line per role. Delete a line to fall back to the skill default.
# Division of labour:
#   - Native Claude (this session): orchestrator. Plans, briefs, integrates, writes prose, has the final say.
#   - Native Opus medium subagents (Agent tool, subagent_type "pstack:poteto-agent", model "opus"): the workhorse for all
#     code-writing and heavy work. Native Sonnet medium only as a last resort.
#   - agy Gemini 4 Neon (via the agy skill): the sharpest reviewer on the team, kept for judgment, never grunt work.
#     It is the quality gate (`--review`): distrusts claims, demands proof, a hard grader. Also the cross-vendor judge.
#   - agy runs Gemini models only. Never pass a claude-* or gpt-* model to agy (the wrapper refuses them).
#
# When agy steps in without being asked (be proactive, but one call per need):
#   1. Review gate: before finishing any task that changed code, rules, configs, verification, hooks or skills, run
#      agy_task.py --review --cwd <repo> --prompt-file <brief: goal, success criteria, the diff, evidence you ran yourself>.
#      FAIL -> fix through the implementer (fresh native subagent with the findings), then re-review with
#      --review --resume <review conversation id>. Max 3 rounds, then you decide. A Stop hook enforces this; for a truly trivial change say why
#      in one line instead.
#   2. Second opinion: a design fork with 2+ viable approaches, or a root cause you can't prove yet ->
#      agy_task.py --model gemini-4-neon-high --mode plan before committing to one.
#   3. Judge: arena cross-judge and interrogate seats below.
# `agy <slug>` means: run that seat through the agy skill, never through the Agent tool, never dropped. Pool limit 90%.
#   Exit 3 (Gemini pool exhausted) or exit 4 (HANDOFF mid-run): run the seat natively with its `native:` value and say so.
# Fable is not on this plan: never spawn it. Hard call or a failed medium run: escalate the workhorse to `opus high`,
# and say which. Nothing above high.
# defaults: 3
# budget: medium (custom: native Opus workhorse, agy Gemini Neon quality gate, native Claude orchestrates)
feature, refactoring: opus medium > sonnet medium
bug-fix: opus medium > sonnet medium
perf-issue: opus medium > sonnet medium
hillclimb: opus medium > sonnet medium
swarm workers: opus medium > sonnet medium
judgment and prose: opus medium
review: agy gemini-4-neon-high   (native: opus high)
arena runners: opus medium, opus medium
arena cross-judge pool: agy gemini-4-neon-high
interrogate reviewers: agy gemini-4-neon-high, opus medium
