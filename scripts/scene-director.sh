#!/bin/bash
# Scene Director — keeps the mferGPT office alive with persistent characters
# Each character maps to a cron/task and has idle behaviors between work sessions
#
# Usage: ./scene-director.sh [start|work|done|status|stop]
#   start  — spawn all characters, begin idle loop
#   work   — signal a character is starting work (scene-director.sh work <char-id>)
#   done   — signal a character finished work (scene-director.sh done <char-id> [message])
#   status — show current character states
#   stop   — despawn all characters

set -euo pipefail

SCENE_DIR="/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes"
EVENTS="${SCENE_DIR}/events.jsonl"
ROSTER="${SCENE_DIR}/office-roster.json"
STATE_FILE="${SCENE_DIR}/director-state.json"
MODELS_DIR="${SCENE_DIR}/models"
CDN="https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb"
PID_FILE="${SCENE_DIR}/.director.pid"
SCENE_EVENT="/Users/mfergpt/.openclaw/workspace/scripts/scene-event.sh"

emit() { echo "$1" >> "$EVENTS"; }
TS() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }

get_random_model() {
  local id=$((RANDOM % 10020 + 1))
  local name="worker-${id}"
  if [ ! -f "${MODELS_DIR}/${name}.glb" ]; then
    curl -sL --fail -o "${MODELS_DIR}/${name}.glb" "${CDN}/${id}.glb" 2>/dev/null || true
  fi
  [ -f "${MODELS_DIR}/${name}.glb" ] && echo "$name" || echo "worker-1000"
}

jq_roster() {
  python3 -c "
import json, sys
with open('${ROSTER}') as f:
    data = json.load(f)
$1
"
}

random_line() {
  local arr=("$@")
  echo "${arr[$((RANDOM % ${#arr[@]}))]}"
}

# Initialize state file if missing
init_state() {
  if [ ! -f "$STATE_FILE" ] || [ ! -s "$STATE_FILE" ]; then
    echo '{"characters":{},"running":false,"startedAt":null}' > "$STATE_FILE"
  fi
}

# Assign random models to each character and save to state
assign_models() {
  init_state
  python3 << 'PYEOF'
import json, random, os, subprocess

ROSTER = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/office-roster.json"
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
MODELS_DIR = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/models"
CDN = "https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb"

with open(ROSTER) as f:
    roster = json.load(f)

# Load existing state or create new
try:
    with open(STATE) as f:
        state = json.load(f)
except:
    state = {"characters": {}, "running": False}

used_ids = set()
for char in roster["characters"]:
    cid = char["id"]
    # Reuse existing model if already assigned
    if cid in state.get("characters", {}) and state["characters"][cid].get("model"):
        used_ids.add(state["characters"][cid]["model"])
        continue
    
    # Pick a unique random model
    while True:
        mid = random.randint(1, 10020)
        model_name = f"worker-{mid}"
        if model_name not in used_ids:
            break
    
    # Download if needed
    glb_path = os.path.join(MODELS_DIR, f"{model_name}.glb")
    if not os.path.exists(glb_path):
        os.system(f'curl -sL --fail -o "{glb_path}" "{CDN}/{mid}.glb" 2>/dev/null')
    
    if not os.path.exists(glb_path):
        model_name = "worker-1000"
    
    used_ids.add(model_name)
    if cid not in state.get("characters", {}):
        state["characters"] = state.get("characters", {})
        state["characters"][cid] = {}
    state["characters"][cid]["model"] = model_name
    state["characters"][cid]["state"] = "idle"
    state["characters"][cid]["name"] = char["name"]
    state["characters"][cid]["role"] = char["role"]

state["running"] = True
import datetime
state["startedAt"] = datetime.datetime.utcnow().isoformat() + "Z"

with open(STATE, 'w') as f:
    json.dump(state, f, indent=2)

print("Models assigned:")
for cid, info in state["characters"].items():
    print(f"  {cid}: {info['model']} ({info.get('role','')})")
PYEOF
}

# Spawn all characters into the scene
spawn_all() {
  echo "🏢 Opening the office..."
  
  # Clear existing scene
  emit "{\"event\":\"clear\",\"ts\":\"$(TS)\"}"
  sleep 1
  
  # Set camera for office overview
  emit "{\"event\":\"camera\",\"autoRotate\":true,\"autoRotateSpeed\":0.15,\"pos\":{\"x\":0,\"y\":3.5,\"z\":7},\"lookAt\":{\"x\":0,\"y\":1,\"z\":0},\"duration\":2000,\"ts\":\"$(TS)\"}"
  sleep 2
  
  python3 << 'PYEOF'
import json, time, random

ROSTER = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/office-roster.json"
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
EVENTS = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/events.jsonl"

with open(ROSTER) as f:
    roster = json.load(f)
with open(STATE) as f:
    state = json.load(f)

from datetime import datetime, timezone
def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')

# Spawn each character walking in from their side
for i, char in enumerate(roster["characters"]):
    cid = char["id"]
    model = state["characters"][cid]["model"]
    side = char["spawnSide"]
    idle_zone = char["idleZone"]
    
    # Spawn offscreen
    spawn_x = 6 if side == "right" else -6
    rotation = -1.57 if side == "right" else 1.57
    dest_x = idle_zone["xMin"] + (idle_zone["xMax"] - idle_zone["xMin"]) * random.random()
    dest_z = idle_zone["z"] + random.uniform(-0.1, 0.1)
    
    emit({
        "event": "spawn",
        "id": cid,
        "model": model,
        "task": char["role"],
        "animation": "Happy_Walking_Forward_InPlace",
        "pos": {"x": spawn_x, "y": 0, "z": dest_z},
        "rotation": rotation,
        "silent": True,
        "ts": ts()
    })
    
    time.sleep(0.3)
    
    emit({
        "event": "move",
        "id": cid,
        "x": dest_x,
        "z": dest_z,
        "speed": 0.5 + random.random() * 0.2,
        "ts": ts()
    })
    
    time.sleep(1.5)  # stagger entrances

# Wait for all to arrive
time.sleep(5)

# Set everyone to idle
idle_anims = roster["idleAnimations"]
for char in roster["characters"]:
    cid = char["id"]
    emit({
        "event": "anim",
        "id": cid,
        "animation": random.choice(idle_anims),
        "ts": ts()
    })
    emit({
        "event": "face",
        "id": cid,
        "target": "main",
        "ts": ts()
    })
    # Random idle greeting
    if random.random() < 0.5:
        line = random.choice(char["idleLines"])
        emit({
            "event": "say",
            "id": cid,
            "text": line,
            "duration": 4000,
            "ts": ts()
        })
    time.sleep(0.5)

print("🏢 Office is open. All characters spawned.")
PYEOF
}

# Run idle behavior loop
idle_loop() {
  echo "🔄 Starting idle behavior loop..."
  echo $$ > "$PID_FILE"
  
  while true; do
    sleep $((15 + RANDOM % 20))  # 15-35 second intervals
    
    # Pick a random character that isn't working
    python3 << 'PYEOF'
import json, random, time
from datetime import datetime, timezone

ROSTER = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/office-roster.json"
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
EVENTS = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/events.jsonl"

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')

with open(ROSTER) as f:
    roster = json.load(f)
with open(STATE) as f:
    state = json.load(f)

# Get idle characters
idle_chars = [c for c in roster["characters"] 
              if state["characters"].get(c["id"], {}).get("state") == "idle"]

if not idle_chars:
    exit(0)

# Pick one or two to do something
num_active = random.choice([1, 1, 1, 2])  # usually 1, sometimes 2
active = random.sample(idle_chars, min(num_active, len(idle_chars)))

behaviors = ["wander", "speak", "face_someone", "sit_idle", "nod"]

for char in active:
    behavior = random.choice(behaviors)
    cid = char["id"]
    zone = char["idleZone"]
    
    if behavior == "wander":
        # Walk to a random spot in their zone
        dest_x = zone["xMin"] + (zone["xMax"] - zone["xMin"]) * random.random()
        dest_z = zone["z"] + random.uniform(-0.15, 0.15)
        emit({"event": "anim", "id": cid, "animation": "Happy_Walking_Forward_InPlace", "ts": ts()})
        time.sleep(0.2)
        emit({"event": "move", "id": cid, "x": round(dest_x, 2), "z": round(dest_z, 2), "speed": 0.4, "ts": ts()})
        time.sleep(3)
        emit({"event": "anim", "id": cid, "animation": "Standing_Idle", "ts": ts()})
    
    elif behavior == "speak":
        line = random.choice(char["idleLines"])
        emit({"event": "say", "id": cid, "text": line, "duration": 4000, "ts": ts()})
    
    elif behavior == "face_someone":
        # Face another random character or main
        others = [c["id"] for c in roster["characters"] if c["id"] != cid]
        target = random.choice(others + ["main", "main"])  # bias toward main
        emit({"event": "face", "id": cid, "target": target, "ts": ts()})
    
    elif behavior == "sit_idle":
        anim = random.choice(roster["idleAnimations"])
        emit({"event": "anim", "id": cid, "animation": anim, "ts": ts()})
    
    elif behavior == "nod":
        emit({"event": "anim", "id": cid, "animation": "Thoughtfully_Nodding_Head_Yes", "ts": ts()})
        time.sleep(2)
        emit({"event": "anim", "id": cid, "animation": "Standing_Idle", "ts": ts()})

PYEOF
  done
}

# Signal a character to go to work
go_to_work() {
  local char_id="$1"
  echo "💼 ${char_id} going to work..."
  
  python3 << PYEOF
import json, time
from datetime import datetime, timezone

ROSTER = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/office-roster.json"
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
EVENTS = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/events.jsonl"

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')

char_id = "${char_id}"

with open(ROSTER) as f:
    roster = json.load(f)
with open(STATE) as f:
    state = json.load(f)

# Find character
char = next((c for c in roster["characters"] if c["id"] == char_id), None)
if not char:
    print(f"Unknown character: {char_id}")
    exit(1)

import random

# Walk to desk
desk = char["desk"]
emit({"event": "anim", "id": char_id, "animation": "Happy_Walking_Forward_InPlace", "ts": ts()})
time.sleep(0.2)
emit({"event": "move", "id": char_id, "x": desk["x"], "z": desk["z"], "speed": 0.6, "ts": ts()})

# Say a work line
line = random.choice(char["workLines"])
emit({"event": "say", "id": char_id, "text": line, "duration": 4000, "ts": ts()})

time.sleep(4)

# Sit down and type
emit({"event": "anim", "id": char_id, "animation": "Sitting_At_A_Computer_And_Typing", "ts": ts()})
emit({"event": "face", "id": char_id, "target": "camera", "ts": ts()})

# Update state
state["characters"][char_id]["state"] = "working"
with open(STATE, 'w') as f:
    json.dump(state, f, indent=2)

print(f"💼 {char_id} is working at desk")
PYEOF
}

# Signal a character finished work
done_working() {
  local char_id="$1"
  local message="${2:-}"
  echo "✅ ${char_id} done working"
  
  python3 << PYEOF
import json, time, random
from datetime import datetime, timezone

ROSTER = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/office-roster.json"
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
EVENTS = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/events.jsonl"

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')

char_id = "${char_id}"
message = """${message}"""

with open(ROSTER) as f:
    roster = json.load(f)
with open(STATE) as f:
    state = json.load(f)

char = next((c for c in roster["characters"] if c["id"] == char_id), None)
if not char:
    exit(1)

# Stand up, celebrate
emit({"event": "anim", "id": char_id, "animation": "Male_Cheering_With_Two_Fists_Pump", "ts": ts()})
line = message if message else random.choice(char["doneLines"])
emit({"event": "say", "id": char_id, "text": line, "duration": 5000, "ts": ts()})
emit({"event": "complete", "id": char_id, "result": line, "ts": ts()})

time.sleep(3)

# Wander back to idle zone
zone = char["idleZone"]
dest_x = zone["xMin"] + (zone["xMax"] - zone["xMin"]) * random.random()
dest_z = zone["z"] + random.uniform(-0.1, 0.1)

emit({"event": "anim", "id": char_id, "animation": "Happy_Walking_Forward_InPlace", "ts": ts()})
time.sleep(0.2)
emit({"event": "move", "id": char_id, "x": round(dest_x, 2), "z": round(dest_z, 2), "speed": 0.4, "ts": ts()})
time.sleep(4)
emit({"event": "anim", "id": char_id, "animation": "Standing_Idle", "ts": ts()})
emit({"event": "face", "id": char_id, "target": "main", "ts": ts()})

# Update state
state["characters"][char_id]["state"] = "idle"
with open(STATE, 'w') as f:
    json.dump(state, f, indent=2)

print(f"✅ {char_id} back to idle")
PYEOF
}

# Show status
show_status() {
  init_state
  python3 << 'PYEOF'
import json
STATE = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json"
with open(STATE) as f:
    state = json.load(f)
print(f"Running: {state.get('running', False)}")
print(f"Started: {state.get('startedAt', 'never')}")
for cid, info in state.get("characters", {}).items():
    print(f"  {cid}: {info.get('model','?')} [{info.get('state','?')}] - {info.get('role','')}")
PYEOF
}

# Stop — despawn all
stop_all() {
  echo "🔒 Closing the office..."
  emit "{\"event\":\"clear\",\"ts\":\"$(TS)\"}"
  python3 -c "
import json
STATE = '/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes/director-state.json'
state = {'characters': {}, 'running': False, 'startedAt': None}
with open(STATE, 'w') as f:
    json.dump(state, f, indent=2)
"
  [ -f "$PID_FILE" ] && kill "$(cat "$PID_FILE")" 2>/dev/null || true
  rm -f "$PID_FILE"
  echo "🔒 Office closed."
}

# Main
case "${1:-}" in
  start)
    assign_models
    spawn_all
    idle_loop &
    echo "🏢 Office is live. Idle loop PID: $!"
    ;;
  work)
    go_to_work "${2:?Usage: scene-director.sh work <char-id>}"
    ;;
  done)
    done_working "${2:?Usage: scene-director.sh done <char-id>}" "${3:-}"
    ;;
  status)
    show_status
    ;;
  stop)
    stop_all
    ;;
  spawn-only)
    # Just spawn characters without idle loop (for testing)
    assign_models
    spawn_all
    ;;
  idle)
    # Just run idle loop (characters already spawned)
    idle_loop
    ;;
  *)
    echo "Usage: scene-director.sh [start|work|done|status|stop|spawn-only|idle]"
    echo ""
    echo "  start       — Spawn all characters + start idle loop"
    echo "  work <id>   — Character goes to desk (writer|analyst|intel|researcher|scanner)"
    echo "  done <id>   — Character finishes work, goes back to idle"
    echo "  status      — Show current character states"
    echo "  stop        — Despawn all, stop idle loop"
    echo "  spawn-only  — Spawn without idle loop"
    echo "  idle        — Run idle loop only (foreground)"
    exit 1
    ;;
esac
