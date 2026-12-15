"""Behaviour checks for codex_task: model/effort guards, argv building, JSONL parsing, prompt composition, quota detection."""
import argparse
import importlib.util
import json
import os
import subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location("codex_task", Path(__file__).with_name("codex_task.py"))
codex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codex)

assert codex.DEFAULT_MODEL == "gpt-6.3-astra", codex.DEFAULT_MODEL
assert codex.DEFAULT_EFFORT == "medium", codex.DEFAULT_EFFORT

# model guards: GPT/Codex/o-series allowed, Claude/Gemini/arbitrary refused
assert codex.disallowed_model("gpt-6.3-astra") is None
assert codex.disallowed_model("codex-auto-review") is None
assert codex.disallowed_model("o3-mini") is None
assert codex.disallowed_model("claude-opus-5-5") == "claude-opus-5-5"
assert codex.disallowed_model("gemini-4-neon-medium") == "gemini-4-neon-medium"
assert codex.disallowed_model("other-model") == "other-model"
assert codex.disallowed_model("unknown-model") == "unknown-model"

# effort guards: low/medium/high allowed; xhigh/max/ultra/persistent refused
for eff in ("low", "medium", "high", "MEDIUM"):
    assert codex.disallowed_effort(eff) is None, eff
for eff in ("xhigh", "max", "ultra", "persistent"):
    assert codex.disallowed_effort(eff) == eff, eff

# fallback hints
assert "agy --review" in codex.fallback_hint(True, False)
assert "agy --mode plan" in codex.fallback_hint(False, True)
assert "sonnet medium" in codex.fallback_hint(False, False)

# Windows no-console flag
if os.name == "nt":
    assert codex.NO_WINDOW == subprocess.CREATE_NO_WINDOW != 0, codex.NO_WINDOW
else:
    assert codex.NO_WINDOW == 0

# quota detection
for msg in ("429 Too Many Requests", "Rate limit reached", "insufficient_quota", "usage limit exhausted"):
    assert codex.is_quota_error(msg), msg
assert not codex.is_quota_error("syntax error in file.py")

# command building: new thread vs resume
ns = argparse.Namespace(
    model="gpt-6.3-astra", effort="medium", sandbox="read-only",
    add_dir=["C:/extra"], resume=None, ephemeral=False,
)
cmd = codex.build_cmd(ns, "C:/repo")
assert cmd[1] == "exec" and cmd[-1] == "-", cmd
assert "-m" in cmd and "gpt-6.3-astra" in cmd
assert 'model_reasoning_effort="medium"' in cmd
assert 'approval_policy="never"' in cmd
assert "-s" in cmd and "read-only" in cmd
assert "-C" in cmd and "C:/repo" in cmd
assert "--add-dir" in cmd and "C:/extra" in cmd

ns_resume = argparse.Namespace(**vars(ns))
ns_resume.resume = "01a2-thread"
rcmd = codex.build_cmd(ns_resume, "C:/repo")
assert rcmd[1:4] == ["exec", "resume", "01a2-thread"], rcmd
assert 'sandbox_mode="read-only"' in rcmd, rcmd
assert "-s" not in rcmd and "-C" not in rcmd and rcmd[-1] == "-", rcmd

# JSONL parsing
events = [
    json.dumps({"type": "thread.started", "thread_id": "t-123"}),
    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "rg foo", "exit_code": 0}}),
    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "false", "exit_code": 1}}),
    json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "thinking...", "phase": "commentary"}}),
    json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "VERDICT: PASS", "phase": "final_answer"}}),
    json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 20, "reasoning_output_tokens": 5}}),
]
parsed = codex.parse_jsonl_events(events)
assert parsed["thread_id"] == "t-123"
assert parsed["answer"] == "VERDICT: PASS"
assert parsed["tools"] == ["cmd rg foo", "cmd false  [EXIT 1]"], parsed["tools"]
assert parsed["usage"]["cached_input_tokens"] == 800
assert parsed["error"] == ""

# prompt composition
p_rev = codex.compose_prompt("diff here", review=True, investigate=False, resuming=False, no_pstack=False, worker_rules="W")
assert "<operator_rules" in p_rev and "<review_gate>" in p_rev and "diff here" in p_rev
p_inv = codex.compose_prompt("bug here", review=False, investigate=True, resuming=False, no_pstack=True)
assert "<operator_rules" not in p_inv and "<investigate_mode>" in p_inv and "bug here" in p_inv
p_res = codex.compose_prompt("follow up", review=True, investigate=False, resuming=True, no_pstack=False, worker_rules="W")
assert "<operator_rules" not in p_res and "<review_gate>" in p_res and "follow up" in p_res

# verdict validation and tail-preserving truncation
assert codex.has_valid_verdict("looks good\nVERDICT: PASS")
assert codex.has_valid_verdict("1. bug\n**VERDICT: FAIL**")
assert not codex.has_valid_verdict("looks good without verdict")
assert not codex.has_valid_verdict("VERDICT: PASS\nextra trailing chatter")
assert not codex.has_valid_verdict("VERDICT: PASS/FAIL")
assert not codex.has_valid_verdict("VERDICT: PASS pending tests")
long_rev = ("x" * 9000) + "\nVERDICT: FAIL"
trunc = codex.truncate_response(long_rev, 8000, Path("log.ndjson"))
assert len(trunc) < len(long_rev) and trunc.endswith("VERDICT: FAIL"), trunc

print("ALL CHECKS PASS")
