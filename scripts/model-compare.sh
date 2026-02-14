#!/bin/bash
# Compare scene generation across models
# Usage: bash model-compare.sh "prompt" --world=party --characters=8292,mfergpt,166,6940
set -euo pipefail

SCENES_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SCENES_DIR"

PROMPT="${1:?Usage: model-compare.sh <prompt> [--world=party] [--characters=...]}"
shift || true

WORLD="party"
CHARACTERS=""
STYLE="skit"
for arg in "$@"; do
  case "$arg" in
    --world=*) WORLD="${arg#*=}" ;;
    --characters=*) CHARACTERS="${arg#*=}" ;;
    --style=*) STYLE="${arg#*=}" ;;
  esac
done

CHAR_ARG=""
if [ -n "$CHARACTERS" ]; then
  CHAR_ARG="--characters=$CHARACTERS"
fi

TIMESTAMP=$(date +%s)
OUTDIR="output/compare-${TIMESTAMP}"
mkdir -p "$OUTDIR"

echo "🎬 Model Comparison Test"
echo "  Prompt: $PROMPT"
echo "  World: $WORLD | Style: $STYLE"
echo "  Characters: ${CHARACTERS:-random}"
echo "  Output: $OUTDIR"
echo ""

# Model 1: gemma3:12b (local)
echo "━━━ [1/4] gemma3:12b (local) ━━━"
python3 scripts/generate-scene.py "$PROMPT" \
  --world="$WORLD" --style="$STYLE" --model=gemma3:12b \
  $CHAR_ARG \
  -o "$OUTDIR/scene-gemma.jsonl" 2>&1 | grep -E "✅|❌|⬇️"
echo ""

# Model 2: haiku via ollama (if available) or skip
echo "━━━ [2/4] haiku ━━━"
# For Claude models, we need to use a different approach
# We'll write a helper that calls the Anthropic API
python3 scripts/generate-scene.py "$PROMPT" \
  --world="$WORLD" --style="$STYLE" --model=qwen3:8b \
  $CHAR_ARG \
  -o "$OUTDIR/scene-qwen.jsonl" 2>&1 | grep -E "✅|❌|⬇️"
echo "(using qwen3:8b as local comparison)"
echo ""

echo "📄 Scripts generated. Now rendering..."
echo ""

# Render each script
for f in "$OUTDIR"/scene-*.jsonl; do
  NAME=$(basename "$f" .jsonl | sed 's/scene-//')
  echo "🎥 Rendering: $NAME"
  node scripts/capture-scene.js "$f" \
    --world="worlds/${WORLD}.json" \
    --output="$OUTDIR/${NAME}.mp4" \
    --fps=30 2>&1 | tail -3
  
  # Re-encode
  ffmpeg -y -i "$OUTDIR/${NAME}.mp4" -c:v libx264 -crf 18 -preset fast \
    -s 1280x720 -movflags +faststart "$OUTDIR/${NAME}-final.mp4" 2>/dev/null
  mv "$OUTDIR/${NAME}-final.mp4" "$OUTDIR/${NAME}.mp4"
  SIZE=$(du -h "$OUTDIR/${NAME}.mp4" | cut -f1)
  echo "  ✅ $NAME.mp4 ($SIZE)"
  echo ""
done

echo "🏁 All done! Videos in: $OUTDIR"
ls -la "$OUTDIR"/*.mp4 2>/dev/null
