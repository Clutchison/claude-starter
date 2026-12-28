# User layer

What every project on this machine gets, outside any repo: `CLAUDE.md` (→ `~/.claude/CLAUDE.md`), user skills (→ `~/.claude/skills/`), user hooks (each file of `hooks/` → `~/.claude/hooks/<name>`, beside the user's own hooks there) and the status line (below). `./install` symlinks them, so edits here are live everywhere.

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

## The status line

`statusline/` holds the wrapper Claude Code runs (`statusline-tee.sh` → `~/.claude/bin/`), the script behind the coloured gauges (`statusline-segment` → `~/.claude/bin/`) and the layout (`ccstatusline.json` → `~/.config/ccstatusline/settings.json`). The wrapper also writes the file the usage gate reads. What each does, and how it behaves when something fails, is in its header.

- **Register it**: in `~/.claude/settings.json`, `"statusLine": { "type": "command", "command": "$HOME/.claude/bin/statusline-tee.sh", "refreshInterval": 60 }`. The timer keeps idle sessions current; a shorter one makes each idle session look up its PR and CI more often.
- **Change a warning level**: the constants at the top of `statusline-segment`.
- **Change the layout**: edit `ccstatusline.json`, or run `~/.local/share/ccstatusline/node_modules/.bin/ccstatusline` for its editor, which saves through the symlink.
- **Upgrade ccstatusline**: change the version in `install` and run it.
