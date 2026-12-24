#!/usr/bin/env bash
# Downloads two public-domain videos from Wikimedia Commons and cuts a short clip from each into data/samples/:
#   ai-generated.mp4  20 s of "AI Bible Influencers" (made with Google Veo 3)
#   real-person.mp4   20 s of a U.S. Navy venipuncture training film (a real instructor)
#   sora-bodycam.mp4  all 10 s of a Sora-made "police body camera" clip (portrait, Sora watermark visible)
# See samples/README.md for the sources and licences.
set -euo pipefail
cd "$(dirname "$0")/.."
out=data/samples
mkdir -p "$out/downloads"
agent="real-or-ai-video sample script (personal project)"

fetch() {  # url file
  if [ ! -s "$out/downloads/$2" ]; then
    echo "Downloading $2 ..."
    curl -fL --progress-bar --retry 3 -A "$agent" -o "$out/downloads/$2.part" "$1"
    mv "$out/downloads/$2.part" "$out/downloads/$2"
  fi
}

fetch "https://commons.wikimedia.org/wiki/Special:FilePath/AI_Bible_Influencers.webm" ai-bible-influencers.webm
fetch "https://commons.wikimedia.org/wiki/Special:FilePath/Venipuncture_%26_Intravenous_Therapy_Demo.webm" venipuncture-demo.webm
fetch "https://commons.wikimedia.org/wiki/Special:FilePath/Example_of_Sora_AI-Generated_Police_Body_Camera_Footage.webm" sora-bodycam.webm

clip() {  # source start seconds output
  echo "Cutting $4 ..."
  ffmpeg -nostdin -loglevel error -y -ss "$2" -i "$out/downloads/$1" -t "$3" \
    -c:v libx264 -preset veryfast -crf 22 -pix_fmt yuv420p -c:a aac -b:a 128k -movflags +faststart "$out/$4"
}

clip ai-bible-influencers.webm 0 20 ai-generated.mp4
clip venipuncture-demo.webm 135 20 real-person.mp4
clip sora-bodycam.webm 0 10 sora-bodycam.mp4

echo
ls -lh "$out"/*.mp4
echo "Upload them in the web page, or run:  uv run realorai check $out/ai-generated.mp4"
