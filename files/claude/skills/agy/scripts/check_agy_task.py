"""Behaviour checks for agy_task.pick_model (per-pool limits) and is_quota_error."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("agy_task", Path(__file__).with_name("agy_task.py"))
agy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agy)

CLAUDE, GEMINI = "claude-opus-5-5-medium", "gemini-4-neon-high"


def groups(claude_used, gemini_used):
    def g(name, used):
        frac = 1 - used / 100
        return {"name": name, "buckets": [{"window": "5h", "remaining_fraction": frac},
                                          {"window": "weekly", "remaining_fraction": frac}]}
    return [g("Claude and GPT models", claude_used), g("Gemini Pro", gemini_used)]


limits = agy.POOL_LIMITS
assert agy.pick_model([CLAUDE, GEMINI], groups(95, 10), limits)[0] == CLAUDE, "claude 95% must stay under 98"
assert agy.pick_model([CLAUDE, GEMINI], groups(99, 10), limits)[0] == GEMINI, "claude 99% must fall to gemini"
chosen, skipped = agy.pick_model([CLAUDE, GEMINI], groups(99, 92), limits)
assert chosen is None, chosen
assert "claude limit 98%" in skipped[0] and "gemini limit 90%" in skipped[1], skipped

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
