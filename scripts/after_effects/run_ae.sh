#!/bin/bash
# Run an After Effects JSX via AppleScript.
# Usage: scripts/after_effects/run_ae.sh scripts/after_effects/build_animation_library.jsx [timeout_seconds]
set -euo pipefail
SCRIPT="$1"
TIMEOUT="${2:-1800}"
ABS="$(cd "$(dirname "$SCRIPT")" && pwd)/$(basename "$SCRIPT")"
if [[ ! -f "$ABS" ]]; then
  echo "missing $ABS" >&2
  exit 1
fi
osascript <<APPLESCRIPT
with timeout of ${TIMEOUT} seconds
  tell application "Adobe After Effects 2026"
    activate
    DoScriptFile POSIX file "$ABS" override true
  end tell
end timeout
APPLESCRIPT
