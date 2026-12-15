# User layer

What every project on this machine gets, outside any repo: `CLAUDE.md` (→ `~/.claude/CLAUDE.md`), user skills (→ `~/.claude/skills/`) and user hooks (each file of `hooks/` → `~/.claude/hooks/<name>`, beside the user's own hooks there). `./install` symlinks them, so edits here are live everywhere.

`~/.claude/settings.json` is not managed here: it holds machine state Claude Code itself rewrites. Changes to it are listed in `LESSONS.md` and made by hand.

## The usage-gate hook

`hooks/usage-gate` is the Usage gate's `PreToolUse` hook on the `Agent` tool. Its docstring says what it denies, when it only adds a note, and which file it reads; the status line must be writing that file.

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
