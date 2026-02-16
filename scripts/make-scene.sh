#!/bin/bash
# End-to-end scene generation: prompt → LLM script → render → mp4
# Usage: bash make-scene.sh "prompt" [--world=void] [--style=short] [--model=gemma3:12b]
set -euo pipefail

SCENES_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SCENES_DIR"

PROMPT="${1:?Usage: make-scene.sh <prompt> [--world=void] [--style=short] [--model=gemma3:12b]}"
shift || true

# Parse options
WORLD=""
STYLE="short"
LLM_MODEL="gemma3:12b"
CHARACTERS=""
TITLE_OVERRIDE=""
for arg in "$@"; do
  case "$arg" in
    --world=*) WORLD="${arg#*=}" ;;
    --style=*) STYLE="${arg#*=}" ;;
    --model=*) LLM_MODEL="${arg#*=}" ;;
    --characters=*) CHARACTERS="${arg#*=}" ;;
    --title=*) TITLE_OVERRIDE="${arg#*=}" ;;
  esac
done

# If no world specified, pick random
if [ -z "$WORLD" ]; then
  WORLDS=($(ls worlds/*.json | sed 's/.*\///g' | sed 's/\.json//g'))
  RANDOM_INDEX=$((RANDOM % ${#WORLDS[@]}))
  WORLD="${WORLDS[$RANDOM_INDEX]}"
  echo "🎲 Random world selected: $WORLD"
fi

# Resolve world file (skip check if "auto" — generate-scene.py handles it)
if [ "$WORLD" != "auto" ]; then
  WORLD_FILE="worlds/${WORLD}.json"
  if [ ! -f "$WORLD_FILE" ]; then
    echo "❌ World not found: $WORLD_FILE"
    echo "Available:"
    ls worlds/*.json | sed 's/.*\//  /' | sed 's/\.json//'
    exit 1
  fi
fi

SLUG=$(echo "$PROMPT" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | cut -c1-40 | sed 's/-*$//')
SCENE_FILE="output/scene-${SLUG}.jsonl"
VIDEO_FILE="output/${SLUG}.mp4"

echo "🎬 mfer Scene Generator"
echo "  Prompt: $PROMPT"
echo "  World: $WORLD | Style: $STYLE | LLM: $LLM_MODEL"
echo ""

# Step 1: Generate JSONL script
echo "📝 Generating script..."
CHAR_ARG=""
if [ -n "$CHARACTERS" ]; then
  CHAR_ARG="--characters=$CHARACTERS"
fi
SCENE_PATH=$(python3 scripts/generate-scene.py "$PROMPT" \
  --world="$WORLD" --style="$STYLE" --model="$LLM_MODEL" \
  $CHAR_ARG \
  -o "$SCENE_FILE")

if [ ! -f "$SCENE_FILE" ] || [ ! -s "$SCENE_FILE" ]; then
  echo "❌ Script generation failed"
  exit 1
fi

EVENTS=$(wc -l < "$SCENE_FILE" | tr -d ' ')
DURATION=$(python3 -c "import json; print(f'{sum(json.loads(l).get(\"sleep\",0) for l in open(\"$SCENE_FILE\") if l.strip()):.0f}s')" 2>/dev/null || echo "?")
echo "  ✅ $EVENTS events, ~$DURATION"

# Step 2: Start local server if needed
if ! curl -s -o /dev/null http://localhost:8091/ 2>/dev/null; then
  echo ""
  echo "🌐 Starting local server..."
  python3 -m http.server 8091 &>/dev/null &
  SERVER_PID=$!
  trap "kill $SERVER_PID 2>/dev/null" EXIT
  sleep 1
fi

# Step 3: Capture video
# If world was "auto", extract the world from the generated JSONL
if [ -z "${WORLD_FILE:-}" ]; then
  RESOLVED_WORLD=$(python3 -c "
import json
with open('$SCENE_FILE') as f:
    for line in f:
        evt = json.loads(line)
        if evt.get('type') == 'world':
            print(evt.get('name', 'void'))
            break
    else:
        print('void')
")
  WORLD_FILE="worlds/${RESOLVED_WORLD}.json"
  echo "🌍 Resolved world from script: $RESOLVED_WORLD"
fi

echo ""
echo "🎥 Capturing video..."
node scripts/capture-scene.js "$SCENE_FILE" \
  --world="$WORLD_FILE" \
  --output="$VIDEO_FILE" \
  --fps=30

# Step 4: Add TTS audio
# Route TTS engine based on LLM model: local model → piper ($0), remote → openai
echo ""
echo "🔊 Adding voice audio..."
TTS_ENGINE="piper"
case "$LLM_MODEL" in
  gemma*|qwen*|llama*|phi*|mistral*|gpt-oss*) TTS_ENGINE="piper" ;;
  *) TTS_ENGINE="openai" ;;
esac
echo "  TTS engine: $TTS_ENGINE (based on LLM: $LLM_MODEL)"

VIDEO_WITH_AUDIO="${VIDEO_FILE%.mp4}-audio.mp4"
if python3 scripts/add-audio.py "$SCENE_FILE" "$VIDEO_FILE" "$VIDEO_WITH_AUDIO" --tts="$TTS_ENGINE" 2>&1; then
  mv "$VIDEO_WITH_AUDIO" "$VIDEO_FILE"
  echo "  ✅ Audio added"
else
  echo "  ⚠️ Audio failed, continuing without audio"
fi

# Step 5: Title card overlay (first 1 second, Sartoshi script font)
echo ""
echo "🎬 Adding title card..."
if [ -n "$TITLE_OVERRIDE" ]; then
  TITLE_TEXT="$TITLE_OVERRIDE"
else
  TITLE_TEXT="$PROMPT"
fi
TITLED_FILE="${VIDEO_FILE%.mp4}-titled.mp4"
if python3 scripts/add-title.py "$VIDEO_FILE" "$TITLED_FILE" "$TITLE_TEXT" 2>&1; then
  mv "$TITLED_FILE" "$VIDEO_FILE"
else
  echo "  ⚠️ Title card failed, continuing without"
fi

# Step 6: Re-encode for social media compatibility
echo ""
echo "📦 Re-encoding for social media..."
ffmpeg -y -i "$VIDEO_FILE" -c:v libx264 -crf 18 -preset fast \
  -s 1280x720 -movflags +faststart "${VIDEO_FILE%.mp4}-social.mp4" 2>/dev/null
mv "${VIDEO_FILE%.mp4}-social.mp4" "$VIDEO_FILE"

SIZE=$(du -h "$VIDEO_FILE" | cut -f1)
echo ""
echo "✅ Done!"
echo "  📄 Script: $SCENE_FILE"
echo "  🎬 Video: $VIDEO_FILE ($SIZE)"
