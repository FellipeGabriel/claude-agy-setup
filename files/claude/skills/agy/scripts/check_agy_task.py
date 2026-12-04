"""Behaviour checks for agy_task: Gemini-only models (agy default included), pool limits for one or more models,
HANDOFF fallback, is_quota_error, recovery merge."""
import importlib.util
import os
import subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location("agy_task", Path(__file__).with_name("agy_task.py"))
agy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agy)

GEMINI, GEMINI_MED = "gemini-4-neon-high", "gemini-4-neon-medium"


def groups(claude_used, gemini_used):
    def g(name, used):
        frac = 1 - used / 100
        return {"name": name, "buckets": [{"window": "5h", "remaining_fraction": frac},
                                          {"window": "weekly", "remaining_fraction": frac}]}
    return [g("Claude and GPT models", claude_used), g("Gemini Pro", gemini_used)]


limits = agy.POOL_LIMITS
assert limits == {"gemini": 90.0}, limits
assert agy.pick_model([GEMINI, GEMINI_MED], groups(0, 89), limits)[0] == GEMINI, "gemini 89% must stay under 90"
chosen, skipped = agy.pick_model([GEMINI, GEMINI_MED], groups(0, 92), limits)
assert chosen is None, chosen
assert len(skipped) == 2 and "gemini limit 90%" in skipped[0], skipped

assert agy.disallowed_models("claude-opus-5-5-medium") == ["claude-opus-5-5-medium"]
assert agy.disallowed_models("gemini-4-neon-high, Claude-Sonnet-5-5,gpt-6") == ["Claude-Sonnet-5-5", "gpt-6"]
assert agy.disallowed_models("gemini-4-neon-high,gemini-4-neon-medium") == []
assert agy.disallowed_models(None) == []

# a single model (every --review call) is held to the pool limit too
chosen, skipped = agy.pick_model([GEMINI], groups(0, 95), limits)
assert chosen is None and len(skipped) == 1 and "gemini limit 90%" in skipped[0], (chosen, skipped)
assert agy.pick_model([GEMINI], groups(99, 50), limits)[0] == GEMINI, "Claude pool use must not block Gemini"
assert agy.pick_model([GEMINI], [], limits)[0] == GEMINI, "unknown usage must not block"

# --model omitted: agy's own default (slug or display name) is refused when it is Claude/GPT
assert agy.disallowed_models(None, "claude-opus-5-5-medium") == ["claude-opus-5-5-medium"]
assert agy.disallowed_models(None, "Claude Opus 5.5 (Medium)") == ["Claude Opus 5.5 (Medium)"]
assert agy.disallowed_models("", "GPT-6 (High)") == ["GPT-6 (High)"]
assert agy.disallowed_models(None, "Gemini 4 Neon (Medium)") == []
assert agy.disallowed_models(None, None) == []
assert agy.disallowed_models(GEMINI, "claude-opus-5-5-medium") == [], "an explicit --model overrides the default"
assert agy.model_slug("Gemini 4 Neon (Medium)") == GEMINI_MED
assert agy.model_slug(GEMINI) == GEMINI

assert agy.REVIEW_MODEL == GEMINI_MED, agy.REVIEW_MODEL
assert agy.native_fallback(True) == "opus medium" and agy.native_fallback(False) == "sonnet medium"

if os.name == "nt":
    assert agy.NO_WINDOW == subprocess.CREATE_NO_WINDOW != 0, agy.NO_WINDOW
else:
    assert agy.NO_WINDOW == 0

for text in ("429 RESOURCE_EXHAUSTED", "Quota exceeded", "rate limit hit"):
    assert agy.is_quota_error(text), text
assert not agy.is_quota_error("syntax error")

def run(result, tools=(), files=(), texts=(), stderr="", rc=0, conv="c1"):
    return {"conv_id": conv, "result": result, "tools": list(tools), "texts": list(texts),
            "files": list(files), "stderr": stderr, "rc": rc}


denied = [{"action": "command", "display_name": "rm x"}]
first = run({"status": "SUCCESS", "denied_actions": denied, "usage": {"input_tokens": 10, "output_tokens": 2}},
            tools=["run_command rm x"], files=["a.py"], stderr="warn1", rc=1)
assert agy.needs_recovery(first)
assert not agy.needs_recovery(run({"denied_actions": denied, "response": "done"}))
assert not agy.needs_recovery(run({"denied_actions": []}))
assert not agy.needs_recovery(run({"denied_actions": denied}, texts=["streamed answer"]))

second = run({"status": "SUCCESS", "response": "final", "usage": {"input_tokens": 5, "output_tokens": 3}},
             tools=["view_file b.py"], files=["b.py"], conv=None)
m = agy.merge_runs(first, second)
assert m["conv_id"] == "c1" and m["rc"] == 0 and m["result"]["status"] == "SUCCESS"
assert m["tools"] == ["run_command rm x", "view_file b.py"] and m["files"] == ["a.py", "b.py"]
assert m["result"]["denied_actions"] == denied
assert m["result"]["usage"] == {"input_tokens": 15, "output_tokens": 5}
assert agy.response_text(m) == "final" and m["stderr"] == "warn1"

print("ALL CHECKS PASS")
