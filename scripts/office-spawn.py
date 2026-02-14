#!/usr/bin/env python3
"""Spawn all office characters with walk-in entrances. Spread across the office."""

import json, time, random, os
from datetime import datetime, timezone

SCENE_DIR = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes"
EVENTS = os.path.join(SCENE_DIR, "events.jsonl")
ROSTER = os.path.join(SCENE_DIR, "office-roster.json")
STATE = os.path.join(SCENE_DIR, "director-state.json")
MODELS_DIR = os.path.join(SCENE_DIR, "models")
CDN = "https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb"

with open(ROSTER) as f:
    roster = json.load(f)

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')

def ensure_model(model_name):
    glb = os.path.join(MODELS_DIR, f"{model_name}.glb")
    if not os.path.exists(glb):
        mid = model_name.replace("worker-", "")
        os.system(f'curl -sL --fail -o "{glb}" "{CDN}/{mid}.glb" 2>/dev/null')
    return os.path.exists(glb)

# Load or create state
try:
    with open(STATE) as f:
        state = json.load(f)
except:
    state = {"characters": {}, "running": False}

# Assign models
used = set()
for char in roster["characters"]:
    cid = char["id"]
    if cid in state.get("characters", {}) and state["characters"][cid].get("model"):
        m = state["characters"][cid]["model"]
        if ensure_model(m):
            used.add(m)
            continue
    
    while True:
        mid = random.randint(1, 10020)
        name = f"worker-{mid}"
        if name not in used:
            break
    
    ensure_model(name)
    if not os.path.exists(os.path.join(MODELS_DIR, f"{name}.glb")):
        name = "worker-1000"
    
    used.add(name)
    state.setdefault("characters", {})[cid] = {
        "model": name, "state": "idle", "name": char["name"], "role": char["role"]
    }

state["running"] = True
state["startedAt"] = datetime.now(timezone.utc).isoformat()
with open(STATE, 'w') as f:
    json.dump(state, f, indent=2)

# Clear scene
emit({"event": "clear", "ts": ts()})
time.sleep(0.5)

# Set up camera
emit({"event": "camera", "autoRotate": True, "autoRotateSpeed": 0.15,
      "pos": {"x": 0, "y": 3.5, "z": 7}, "lookAt": {"x": 0, "y": 1, "z": 0},
      "duration": 2000, "ts": ts()})
time.sleep(1)

# Spawn each character walking in from their side to their home position
for i, char in enumerate(roster["characters"]):
    cid = char["id"]
    model = state["characters"][cid]["model"]
    home = char["homePos"]
    side = char["spawnSide"]
    
    spawn_x = 5.5 if side == "right" else -5.5
    spawn_z = home["z"] + random.uniform(-0.2, 0.2)
    rot = -1.57 if side == "right" else 1.57  # face inward
    
    # Spawn offscreen with walk animation
    emit({
        "event": "spawn", "id": cid, "model": model,
        "task": char["role"],
        "animation": roster["walkAnimation"],
        "pos": {"x": spawn_x, "y": 0, "z": spawn_z},
        "rotation": rot, "silent": True, "ts": ts()
    })
    time.sleep(0.3)
    
    # Walk to home position
    emit({
        "event": "move", "id": cid,
        "x": home["x"], "z": home["z"],
        "speed": 0.5 + random.random() * 0.15,
        "ts": ts()
    })
    
    # Stagger entrances
    time.sleep(2.0)

# Wait for everyone to arrive
time.sleep(6)

# Set all to idle at their home positions
for char in roster["characters"]:
    cid = char["id"]
    anim = random.choice(char["idleAnimations"])
    emit({"event": "anim", "id": cid, "animation": anim, "ts": ts()})
    
    # Face random direction or main
    target = random.choice(["main", "camera", "main"])
    emit({"event": "face", "id": cid, "target": target, "ts": ts()})
    time.sleep(0.3)

print(f"🏢 Office open — {len(roster['characters'])} mfers spread across the office")
for cid in state["characters"]:
    c = state["characters"][cid]
    print(f"  {cid}: {c['model']} ({c['role']})")
