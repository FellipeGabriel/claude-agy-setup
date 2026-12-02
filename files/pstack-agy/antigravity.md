# pstack in Antigravity CLI (agy)

pstack skills use Cursor names. In agy, read this file once per session and map them. `<pstack>` is the folder holding `skills/` and `docs/`. Ignore `docs/harness/claude-code.md`; it is for Claude Code.

## Tools

| Cursor | agy |
| --- | --- |
| `Task` (spawn a subagent) | `invoke_subagent`. Kick off with `Read <pstack>/skills/poteto-mode/worker.md before anything else.` |
| `subagent_type: poteto-agent` | the `poteto-agent` agent from this plugin (model `inherit`) |
| `readonly: true` | tell the subagent "do not edit files" |
| `AskQuestion` | in headless runs (`agy -p`) never ask: choose the reversible option and say why. Interactive: `ask_question`. |
| todolist | `manage_task` if available, otherwise keep the list in your reply |
| Run another pstack skill (`/name`) | `view_file` `<pstack>/skills/<name>/SKILL.md` and follow it |
| `Grep`, `Glob` | `grep_search`, `find_by_name` |
| edit / write files | `replace_file_content`, `multi_replace_file_content`, `write_to_file` |

## Models

Omit model choices: run subagents on `inherit`. Cursor or Claude slugs in skills (`claude-*`, `claude-fable-*`) do not apply here, and Fable does not exist. A "second vendor" panel seat has no separate model inside agy: do that review yourself and say so.

## Cursor-only features

Cursor Automations, Bugbot and Cursor cloud agents do not exist in agy. Put one line, `Skipped in agy: <step>. <reason>.`, and go on.
