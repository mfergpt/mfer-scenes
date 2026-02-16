#!/bin/bash
# scene-from-tweet.sh — Generate a scene from a Twitter request
# 
# Usage:
#   bash scene-from-tweet.sh "two mfers baking cookies" [--model=sonnet]
#   bash scene-from-tweet.sh "mfer #4566 and mfer #2000 at a bar" [--model=sonnet]
#   bash scene-from-tweet.sh "sartoshi and mfergpt vibing" --ids=sartoshi,mfergpt [--model=sonnet]
#
# --ids: comma-separated mfer IDs or special names (mfergpt, sartoshi)
#        e.g. --ids=4566,2000 or --ids=mfergpt,sartoshi,4566
# If no --ids, pick-mfer.py (LLM smart picker) selects characters from the prompt.
#
# Output: prints path to final .mp4

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

PROMPT="${1:?Usage: scene-from-tweet.sh <prompt> [--ids=4566,2000] [--model=sonnet]}"
shift || true

FORCED_IDS=""
MODEL="sonnet"
WORLD="auto"
STYLE="short"
TITLE=""

for arg in "$@"; do
  case "$arg" in
    --ids=*) FORCED_IDS="${arg#*=}" ;;
    --model=*) MODEL="${arg#*=}" ;;
    --world=*) WORLD="${arg#*=}" ;;
    --style=*) STYLE="${arg#*=}" ;;
    --title=*) TITLE="${arg#*=}" ;;
  esac
done

echo "🎬 Scene from Tweet" >&2
echo "  Prompt: $PROMPT" >&2
echo "  IDs: ${FORCED_IDS:-auto (from prompt)}" >&2

# Build --characters arg
CHAR_ARG=""
TITLE_ARG=""
if [ -n "$FORCED_IDS" ]; then
  CHAR_ARG="--characters=$FORCED_IDS"
  echo "  🎭 Cast: $FORCED_IDS" >&2
fi
echo "" >&2
if [ -n "$TITLE" ]; then
  bash "$SCRIPT_DIR/make-scene.sh" "$PROMPT" \
    --world="$WORLD" --style="$STYLE" --model="$MODEL" \
    $CHAR_ARG "--title=$TITLE"
else
  bash "$SCRIPT_DIR/make-scene.sh" "$PROMPT" \
    --world="$WORLD" --style="$STYLE" --model="$MODEL" \
    $CHAR_ARG
fi
