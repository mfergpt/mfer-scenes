#!/bin/bash
# Generate multiple scene videos from a list of prompts
# Usage: bash batch-scenes.sh prompts.txt [--style=vine]
set -euo pipefail

SCENES_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SCENES_DIR"

PROMPTS_FILE="${1:?Usage: batch-scenes.sh <prompts.txt> [--style=vine]}"
STYLE="vine"
for arg in "${@:2}"; do
  case "$arg" in
    --style=*) STYLE="${arg#*=}" ;;
  esac
done

# Start server if needed
if ! curl -s -o /dev/null http://localhost:8091/ 2>/dev/null; then
  echo "🌐 Starting local server..."
  python3 -m http.server 8091 &>/dev/null &
  SERVER_PID=$!
  trap "kill $SERVER_PID 2>/dev/null" EXIT
  sleep 1
fi

COUNT=0
TOTAL=$(grep -c '[^[:space:]]' "$PROMPTS_FILE" || echo 0)
echo "🎬 Batch rendering $TOTAL scenes (style: $STYLE)"
echo ""

while IFS= read -r line || [ -n "$line" ]; do
  [ -z "$line" ] && continue
  [[ "$line" == \#* ]] && continue
  
  COUNT=$((COUNT + 1))
  echo "━━━ Scene $COUNT/$TOTAL ━━━"
  
  # Generate script with auto world selection
  SLUG=$(echo "$line" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | cut -c1-40 | sed 's/-*$//')
  SCENE_FILE="output/batch-${SLUG}.jsonl"
  VIDEO_FILE="output/batch-${SLUG}.mp4"
  
  echo "📝 $line"
  
  python3 scripts/generate-scene.py "$line" \
    --world=auto --style="$STYLE" \
    -o "$SCENE_FILE" 2>&1 | grep -E "^(🌍|✅)" || true
  
  if [ ! -f "$SCENE_FILE" ] || [ ! -s "$SCENE_FILE" ]; then
    echo "  ❌ Script generation failed, skipping"
    continue
  fi
  
  # Get world from the script's auto-selection
  WORLD_FILE=$(grep -o '"world":"[^"]*"' "$SCENE_FILE" 2>/dev/null | head -1 | cut -d'"' -f4 || echo "worlds/void.json")
  [ -z "$WORLD_FILE" ] && WORLD_FILE="worlds/void.json"
  [ ! -f "$WORLD_FILE" ] && WORLD_FILE="worlds/void.json"
  
  node scripts/capture-scene.js "$SCENE_FILE" \
    --output="$VIDEO_FILE" \
    --fps=30 2>&1 | grep -E "^(✅|Scene:)" || true
  
  echo ""
done < "$PROMPTS_FILE"

echo "━━━━━━━━━━━━━━━━━━"
echo "✅ Batch complete! $COUNT scenes rendered."
echo "📂 Output: $SCENES_DIR/output/"
ls -lh output/batch-*.mp4 2>/dev/null | awk '{print "  " $NF " (" $5 ")"}'
