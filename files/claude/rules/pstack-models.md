# pstack model configuration (Claude Code). One line per role. Delete a line to fall back to the skill default.
# Division of labour:
#   - Native Claude (this session): orchestrator. Plans, briefs, integrates, writes prose, has the final say.
#   - agy Claude Opus 5.5 (agy's "Claude and GPT" pool): the workhorse. All heavy/brute work goes here first and drains
#     the pool up to 98%. agy's Claude seat is ALWAYS Opus, never Sonnet.
#   - agy Gemini 4 Neon (agy's Gemini pool): the sharpest mind on the team, kept for judgment, not grunt work. It is the
#     quality gate (`--review`): distrusts claims, demands proof, a hard grader. Also the cross-vendor judge.
#   - Native Opus medium: fallback workhorse when agy's Claude pool is spent. Native Sonnet medium: last resort only.
#
# `agy A > B` (local extension): one seat run through the agy skill, never through the Agent tool, never dropped:
#   python "__HOME__/.claude/skills/agy/scripts/agy_task.py" --model A,B --cwd <repo> --prompt-file <brief>
#   Pools: Claude/GPT used up to 98%, Gemini up to 90% (5h and weekly). The wrapper inlines pstack's worker.md.
#   Exit 3 = every listed pool is exhausted before starting -> run the seat natively with the role's `native:` chain.
#   Exit 4 = HANDOFF: the pool ran out mid-task -> spawn a native Agent (first model of `native:`) with the original brief
#            plus the HANDOFF block (conversation id, files already written, git delta, last answer); it finishes the work.
# `review` (local extension role): every delegated code change passes the gate before you accept it:
#   agy_task.py --review --cwd <repo> --prompt-file <brief with goal, success criteria, diff, and evidence you ran yourself>
#   FAIL -> send the findings back to the implementer (--resume its conversation), then re-review. Max 3 rounds, then you decide.
# Commas separate seats in panel roles; `>` separates fallbacks inside one seat.
# Fable is not on this plan: never spawn it. Hard call or a failed medium run: escalate the workhorse to
# claude-opus-5-5-high in agy (native `opus high` only when agy is spent), and say which. Nothing above high.
# defaults: 3
# budget: medium (custom: agy Opus workhorse, Gemini Neon quality gate, native Claude orchestrates)
feature, refactoring: agy claude-opus-5-5-medium   (native: opus medium > sonnet medium)
bug-fix: agy claude-opus-5-5-medium   (native: opus medium > sonnet medium)
perf-issue: agy claude-opus-5-5-medium   (native: opus medium > sonnet medium)
hillclimb: agy claude-opus-5-5-medium   (native: opus medium > sonnet medium)
swarm workers: agy claude-opus-5-5-medium   (native: opus medium > sonnet medium)
judgment and prose: opus medium
review: agy gemini-4-neon-high   (native: opus high)
arena runners: agy claude-opus-5-5-medium, agy claude-opus-5-5-medium
arena cross-judge pool: agy gemini-4-neon-high
interrogate reviewers: agy gemini-4-neon-high, opus medium
