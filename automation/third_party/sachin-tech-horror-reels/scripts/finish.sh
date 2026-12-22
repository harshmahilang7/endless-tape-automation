#!/bin/bash
# In a project folder, after 'capture.mjs video': sound mix + final MP4
. "$(dirname "$0")/env.sh"
set -e; [ -f renders/video.mp4 ] || { echo "render the video first: node engine/capture.mjs video" >&2; exit 2; }
node engine/capture.mjs cues; python engine/mix.py
O=renders/final.mp4; TMP=renders/final.part.mp4
enc() { ffmpeg -v error -y -i renders/video.mp4 -i data/mix.wav -map 0:v -map 1:a -vf "scale=in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,format=$1" "${@:2}" -maxrate 14M -bufsize 28M -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 192k -movflags +faststart -shortest $TMP; }
# Intel hardware encoder when there is one (fast), otherwise x264
enc nv12 -c:v h264_qsv -preset medium -global_quality 20 2>/dev/null || enc yuv420p -c:v libx264 -preset veryfast -crf 20
mv -f $TMP $O
ffprobe -v error -show_entries stream=codec_name,width,height,duration -of csv=p=0 $O
ffmpeg -v error -y -i $O -vf "fps=1/3,scale=216:-1,tile=10x4" -frames:v 1 review/final_sheet.jpg; echo "$O  (check review/final_sheet.jpg)"
