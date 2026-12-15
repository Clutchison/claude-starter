# User layer

What every project on this machine gets, outside any repo: `CLAUDE.md` (→ `~/.claude/CLAUDE.md`), user skills (→ `~/.claude/skills/`) and user hooks (each file of `hooks/` → `~/.claude/hooks/<name>`, beside the user's own hooks there). `./install` symlinks them, so edits here are live everywhere.

`~/.claude/settings.json` is not managed here: it holds machine state Claude Code itself rewrites. Changes to it are listed in `LESSONS.md` and made by hand.

## The usage-gate hook

`hooks/usage-gate` is a `PreToolUse` hook on the `Agent` tool: it denies a subagent at 90% or more of the five-hour usage window while that window is open. From 80% it adds a note telling the agent to report the projected cost to the user before its next batch; the note reaches the agent with the tool's result, after the subagent has started, so it is a reminder, not a gate. From 80% the control is the rule in `CLAUDE.md` › Waiting. Its docstring has the rest. It reads `~/.claude/statusline-input.json`, so the status line must be writing that file.

To install it:

1. Run `./install` from the main checkout, which links `~/.claude/hooks/usage-gate`.
2. Add this `PreToolUse` entry under `"hooks"` in `~/.claude/settings.json`, beside any events already there. The hook's docstring says why the matcher is `Agent|Task` and what it matches:

   ```json
   "PreToolUse": [
     {
       "matcher": "Agent|Task",
       "hooks": [
         { "type": "command", "command": "$HOME/.claude/hooks/usage-gate" }
       ]
     }
   ]
   ```

3. Confirm the file still parses: `python3 -m json.tool ~/.claude/settings.json >/dev/null && echo ok`.
