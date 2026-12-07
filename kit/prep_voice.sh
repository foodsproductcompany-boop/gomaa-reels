#!/bin/bash
# Usage: kit/prep_voice.sh episodes/<slug>   (expects el/<scene_id>.mp3 inside, writes vo/<scene_id>.wav)
set -e
cd "$1"; mkdir -p vo
for f in el/*.mp3; do n=$(basename "$f" .mp3)
  ffmpeg -v error -y -i "$f" -af "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,atempo=1.06" -ar 44100 -ac 1 "vo/$n.wav"
done
echo "voice ready: $(ls vo | tr '\n' ' ')"
