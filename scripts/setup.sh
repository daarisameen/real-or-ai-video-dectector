#!/usr/bin/env bash
# One-time setup: checks the tools, installs the Python packages and creates .env from the example.
set -euo pipefail
cd "$(dirname "$0")/.."

missing=0
for tool in uv ffmpeg ffprobe; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing: $tool"
    missing=1
  fi
done
if [ "$missing" = 1 ]; then
  echo
  echo "Install the missing tools first:"
  echo "  uv:     curl -LsSf https://astral.sh/uv/install.sh | sh   (or: brew install uv)"
  echo "  ffmpeg: brew install ffmpeg   (Ubuntu: sudo apt install ffmpeg)"
  exit 1
fi

uv sync --python 3.12

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example."
fi
if grep -q '^GOOGLE_API_KEY=.\+' .env; then
  echo "GOOGLE_API_KEY is set in .env."
else
  echo
  echo "Next: put your own Gemini API key in .env (GOOGLE_API_KEY=...)."
  echo "Get one at https://aistudio.google.com/apikey"
fi
echo
echo "Then run:  uv run realorai serve   and open http://127.0.0.1:8190"
