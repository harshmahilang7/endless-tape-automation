# finds node, ffmpeg, python and a browser, also right after an install when PATH is not refreshed yet
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
SK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
u() { [ -n "$1" ] && { command -v cygpath >/dev/null 2>&1 && cygpath -u "$1" || echo "$1"; }; }
LA="$(u "$LOCALAPPDATA")"; PF="$(u "$PROGRAMFILES")"
for d in "$PF/nodejs" "$LA/Programs/nodejs" "$LA/Microsoft/WinGet/Links" "$LA"/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg*/bin "$LA"/Microsoft/WinGet/Packages/OpenJS.NodeJS*/node* /opt/homebrew/bin /usr/local/bin; do case ":$PATH:" in *":$d:"*) ;; *) [ -d "$d" ] && PATH="$PATH:$d";; esac; done; export PATH
PY=""; for c in python python3 "$LA"/Programs/Python/Python3*/python.exe "$PF"/Python3*/python.exe; do x="$("$c" -c 'import sys;print(sys.executable if sys.version_info>=(3,9) else "")' 2>/dev/null | tr -d '\r')"; [ -n "$x" ] && { PY="$(u "$x")"; "$PY" -c 'import numpy,scipy,PIL' >/dev/null 2>&1 && break; }; done
python() { "$PY" "$@"; }; export PY; export -f python
CHROME_OK=""; for p in "$CHROME" "$PF/Google/Chrome/Application/chrome.exe" "$PF (x86)/Google/Chrome/Application/chrome.exe" "$LA/Google/Chrome/Application/chrome.exe" "$PF (x86)/Microsoft/Edge/Application/msedge.exe" "$PF/Microsoft/Edge/Application/msedge.exe" "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser; do [ -n "$p" ] && [ -f "$p" ] && { CHROME_OK="$p"; break; }; done
[ -n "$CHROME_OK" ] && { command -v cygpath >/dev/null 2>&1 && CHROME="$(cygpath -m "$CHROME_OK")" || CHROME="$CHROME_OK"; export CHROME; }
# a small PC renders with one browser
[ -z "$WORKERS" ] && { n="$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)"; [ "$n" -le 4 ] && WORKERS=1 || WORKERS=2; export WORKERS; }
true
