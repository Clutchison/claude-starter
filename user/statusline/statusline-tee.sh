#!/usr/bin/env bash
# The status line command: saves the usage figures for the usage gate, then renders ccstatusline.
#
# Stdin is Claude Code's status JSON. Each usage window (rate_limits.five_hour, seven_day) is
# taken from the input or from the saved file, whichever is newer: the later resets_at wins, and
# within one window (resets_at less than 10 minutes apart) the higher percentage, since usage only
# rises. So a new session, which has no figures yet, or an idle one, whose figures are old, never
# replaces newer figures. Input with no five-hour figure, when none is saved either, isn't saved.
#   Limit: after switching to another account, the old account's higher figure stays until its
#   window resets; deleting the saved file clears it.
# Saves are serialized by a lock, so sessions rendering at once don't corrupt the file; a save that
# can't get the lock within a second is skipped. The save comes before the render, so a broken
# render never costs the usage gate its figures.
#
# The render gets the merged figures, minus windows that have already reset. If ccstatusline fails,
# prints nothing or takes longer than RENDER_TIMEOUT, a plain line with context and usage is
# printed instead. It always exits 0.
#
# Settings, for tests: USAGE_GATE_STATUS_FILE (the saved file, as in the usage-gate hook),
# STATUSLINE_NODE and STATUSLINE_JS (what renders).
RENDER_TIMEOUT=5
here=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
saved=${USAGE_GATE_STATUS_FILE:-$HOME/.claude/statusline-input.json}
js=${STATUSLINE_JS:-$HOME/.local/share/ccstatusline/node_modules/ccstatusline/dist/ccstatusline.js}
# fnm's default alias, not the per-shell path on PATH, which goes away with its shell.
node=${STATUSLINE_NODE:-$HOME/.local/share/fnm/aliases/default/bin/node}
[ -x "$node" ] || node=node

input=$(cat)

# shellcheck disable=SC2016  # $-names in it are jq's
merge='
def ok: type == "object" and (.used_percentage | type) == "number" and (.resets_at | type) == "number";
def newest($a; $b):
  if ($a | ok | not) then (if ($b | ok) then $b else null end)
  elif ($b | ok | not) then $a
  elif (($a.resets_at - $b.resets_at) | fabs) < 600
    then (if $b.used_percentage > $a.used_percentage then $b else $a end)
  elif $b.resets_at > $a.resets_at then $b else $a end;
(try ($old | fromjson | .rate_limits) catch null) as $o
| (if ($o | type) == "object" then $o else {} end) as $o
| .rate_limits = ((.rate_limits // {}) as $n
    | $n + ({five_hour: newest($n.five_hour; $o.five_hour),
             seven_day: newest($n.seven_day; $o.seven_day)} | with_entries(select(.value != null))))
'

save() {
  local merged
  exec 9>>"$saved.lock" || return
  flock -w 1 9 || return
  merged=$(jq -c --arg old "$(cat "$saved" 2>/dev/null)" "$merge" <<<"$input" 2>/dev/null) || return
  [ -n "$merged" ] || return
  if jq -e '.rate_limits.five_hour' <<<"$merged" >/dev/null; then
    # One temporary name is enough: only the lock's holder writes it.
    printf '%s' "$merged" >"$saved.tmp" && mv "$saved.tmp" "$saved"
  fi
  input=$(jq -c '.rate_limits |= with_entries(select((.value | type) != "object" or (.value.resets_at // infinite) > now))' <<<"$merged")
}
save 2>/dev/null
exec 9>&-

if out=$(timeout "$RENDER_TIMEOUT" "$node" "$js" <<<"$input" 2>/dev/null) && [ -n "$out" ]; then
  printf '%s\n' "$out"
else
  for part in ctx 5h 7d; do
    text=$("$here/statusline-segment" "$part" <<<"$input" 2>/dev/null)
    [ -n "$text" ] && printf '%s  ' "$text"
  done
  printf '(ccstatusline failed)\n'
fi
exit 0
