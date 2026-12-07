#!/bin/bash
# Usage: kit/run.sh episodes/<slug>   -> videos/<slug>.mp4
# Needs: episodes/<slug>/script.py and vo/<scene_id>.wav for every scene (comments.wav may be copied from 001).
set -e
REPO=$(cd "$(dirname "$0")/.." && pwd); EP=$(cd "$1" && pwd); SLUG=$(basename "$EP")
pip install --break-system-packages -q numpy pillow >/dev/null 2>&1 || true
cd "$EP" && python3 "$REPO/kit/export3d.py" && python3 "$REPO/kit/audio.py"
cd "$REPO/r3d"
[ -d node_modules ] || npm install --silent
npx remotion browser ensure >/dev/null
TOTAL=$(python3 -c "import json;print(json.load(open('src/timeline.json'))['total'])")
HALF=$((TOTAL/2)); mkdir -p out
npx remotion render src/index.tsx Ful3D out/p1.mp4 --frames=0-$((HALF-1)) --gl=swangle --concurrency=2 --muted --crf=18 --log=error
npx remotion render src/index.tsx Ful3D out/p2.mp4 --frames=$HALF-$((TOTAL-1)) --gl=swangle --concurrency=2 --muted --crf=18 --log=error
printf "file 'p1.mp4'\nfile 'p2.mp4'\n" > out/l.txt
ffmpeg -v error -y -f concat -safe 0 -i out/l.txt -c copy out/v.mp4
ffmpeg -v error -y -i out/v.mp4 -i public/mix.wav -map 0:v -map 1:a -c:v copy -af "loudnorm=I=-14:TP=-1.5:LRA=11" -ar 44100 -c:a aac -b:a 192k -shortest -movflags +faststart "$REPO/videos/$SLUG.mp4"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$REPO/videos/$SLUG.mp4"
echo "DONE videos/$SLUG.mp4"
