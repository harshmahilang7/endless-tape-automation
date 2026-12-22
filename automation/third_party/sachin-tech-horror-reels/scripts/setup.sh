#!/bin/bash
# setup.sh             check only: prints READY, or what is missing
# setup.sh --install   installs what is missing (official sources), then tests itself by drawing and joining one real shot
. "$(dirname "$0")/env.sh"; MISS=()
check() { . "$SK/scripts/env.sh"; MISS=()
  [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 22 ] || MISS+=(node)
  ffmpeg -version >/dev/null 2>&1 && ffprobe -version >/dev/null 2>&1 || MISS+=(ffmpeg)
  if [ -z "$PY" ]; then MISS+=(python pylibs); else python -c 'import numpy,scipy,PIL' >/dev/null 2>&1 || MISS+=(pylibs); fi
  [ -n "$CHROME_OK" ] || MISS+=(chrome); }
check
if [ "$1" = "--install" ] && [ ${#MISS[@]} -gt 0 ]; then
  for m in "${MISS[@]}"; do echo "installing: $m"
    if command -v winget >/dev/null 2>&1; then W() { winget install -e --id "$1" --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | tail -2; }
      case $m in node) W OpenJS.NodeJS.LTS;; ffmpeg) W Gyan.FFmpeg;; python) W Python.Python.3.12;; chrome) W Google.Chrome;; esac
    elif command -v brew >/dev/null 2>&1; then case $m in node) brew install node;; ffmpeg) brew install ffmpeg;; python) brew install python;; chrome) brew install --cask google-chrome;; esac
    elif [ "$m" != pylibs ]; then echo "  no winget or Homebrew here: install $m by hand (nodejs.org, ffmpeg.org, python.org, google.com/chrome)"; fi
    if [ "$m" = pylibs ]; then . "$SK/scripts/env.sh"; [ -n "$PY" ] && { python -m pip install --user --quiet --disable-pip-version-check numpy scipy pillow || python -m pip install --user --break-system-packages --quiet numpy scipy pillow; }; fi
  done; check
fi
if [ ${#MISS[@]} -gt 0 ]; then echo "MISSING: ${MISS[*]}"; echo "node = Node.js 22+, pylibs = numpy scipy pillow. Run: setup.sh --install"; exit 1; fi
STAMP="$HOME/.sachin-tech-horror-reels-ready"; VER="$(cat "$SK/VERSION")"
if [ "$1" != "--install" ] && [ "$(cat "$STAMP" 2>/dev/null)" = "$VER" ]; then echo READY; exit 0; fi
echo "Sachin Tech Horror Reels"; echo "testing: drawing one shot with sound..."; D="$(mktemp -d)"; trap 'rm -rf "$D"' EXIT; cp -R "$SK/template/." "$D/"; cd "$D"; mkdir -p data review renders audio
fail() { echo "SELF-TEST FAILED at: $1"; tail -5 log.txt; exit 1; }
python - <<'PYEOF'
import json
s=json.load(open('script.json',encoding='utf-8'));s['lines']=s['lines'][:1];s['outro']=.5;s.pop('ghostvoice',None);json.dump(s,open('script.json','w',encoding='utf-8'),ensure_ascii=False)
open('test.mjs','w').write("import fs from 'fs';let s=fs.readFileSync('shots.js','utf8').split('\\n');const a=s.findIndex(l=>l.startsWith('export const shots'));const one=s.slice(a+1).find(l=>l.startsWith(\"{ name: 'mera chehra'\")).replace(/line: \\[[^\\]]*\\]/,'line: 0');fs.writeFileSync('shots.js',[...s.slice(0,a+1),one,'];'].join('\\n'))")
PYEOF
node test.mjs > log.txt 2>&1 || fail example; python engine/timeline.py >> log.txt 2>&1 || fail timing; node engine/capture.mjs video >> log.txt 2>&1 || fail picture; bash "$SK/scripts/finish.sh" >> log.txt 2>&1 || fail "sound and joining"
[ -s renders/final.mp4 ] || fail "final file"; cd "$HOME"; echo "$VER" > "$STAMP"; echo "READY (self-test passed)"
