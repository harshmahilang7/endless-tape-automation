#!/bin/bash
# One door for every step. Run "new" in the user's own folder, everything else inside the project folder it prints.
#   hk.sh new <story>-part1 [from-project]   new project (from-project: copy people.js and cast.js of the previous part)
#   hk.sh length                 planned seconds of script.json
#   hk.sh cast                   draws cast.js   -> review/cast/board1.jpg
#   hk.sh board [3,7]            draws shots.js  -> review/board/board*.jpg (only these shots if listed)
#   hk.sh strip 1.6,2.4,5.7      moving frames at these seconds -> review/strip.jpg
#   hk.sh voice <file>           copies the user's recording in and matches it to the script
#   hk.sh video [3,7]            pictures (long: run in the background), only these shots if listed
#   hk.sh finish                 horror sound + final MP4 -> renders/final.mp4
#   hk.sh levels                 how far the voice stands above the effects, per line
. "$(dirname "$0")/env.sh"; set -e; c="$1"; shift || true
title() { python -c "import json;s=json.load(open('script.json',encoding='utf-8'));print(s['title'].upper()+' - PART '+str(s['part']))" | tr -d '\r'; }
[ "$c" = new ] || [ -f script.json ] || { echo "run this inside a project folder (the one with script.json)" >&2; exit 2; }
case "$c" in
 new) N="${1:?usage: hk.sh new <story>-part1}"; D="$(pwd)/projects/$N"; [ -e "$D" ] && { echo "$D already exists: choose another name" >&2; exit 2; }
   mkdir -p projects; cp -R "$SK/template" "$D"; mkdir -p "$D"/{audio,data,renders,review}; [ -n "$2" ] && cp "$2/people.js" "$2/cast.js" "$D/"
   echo "$D"; echo "script.json, people.js, cast.js and shots.js hold the EXAMPLE story: rewrite them (script.json too: tension, ghostvoice, endDelay)";;
 length) mkdir -p data; python engine/timeline.py;;
 cast) node --check people.js; mkdir -p review/cast; node engine/capture.mjs stills cast.js review/cast $1; python engine/board.py review/cast "$(title) - CAST";;
 board) node --check people.js; node --check shots.js; mkdir -p review/board; node engine/capture.mjs stills shots.js review/board $1; python engine/board.py review/board "$(title)";;
 strip) node engine/capture.mjs strip "$1" review/strip.jpg;;
 voice) [ -f "$1" ] || { echo "no such file: $1" >&2; exit 2; }; e="${1##*.}"; mkdir -p audio data; [ "$1" -ef "audio/voice.$e" ] || cp "$1" "audio/voice.$e"; python engine/timeline.py --voice "audio/voice.$e";;
 video) node --check shots.js; mkdir -p renders review; node engine/capture.mjs video $1;;
 finish) bash "$SK/scripts/finish.sh";;
 levels) python engine/levels.py;;
 *) sed -n 2,12p "$0"; exit 2;;
esac
