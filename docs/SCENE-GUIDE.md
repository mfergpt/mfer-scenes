# 3D Scene System Guide

> How to make mferGPT's 3D scene look good. Hard-won knowledge from hours of debugging.

## Architecture

- **Event-driven**: Append JSON lines to `events.jsonl`, dashboard polls every 800ms
- **Event helper**: `scripts/scene-event.sh` for CLI emission (handles random model downloads)
- **Scene scripts**: Bash scripts in `scripts/` that emit timed events with `sleep`
- **Server**: Python HTTP on port 8090, LAN at `192.168.50.206`

## Animation System

### FBX → GLB Pipeline

Mixamo FBX animations applied to GLB character models. Three.js handles this with:

1. **FBXLoader** loads `.fbx` from `models/animations/`
2. **retargetClip()** remaps bone names from FBX to GLB format
3. **applyAnimation()** fixes coordinate system and strips root motion

### Z-up → Y-up Correction (critical)

Mixamo FBX uses Z-up. Three.js/GLB uses Y-up. `applyAnimation()` fixes this:

**Hips quaternion:** Premultiply by `Quaternion.setFromAxisAngle(Vector3(1,0,0), -Math.PI/2)`
- This is the CORRECT value. Do NOT change to +PI/2 (face-down) or 0 (face-down).
- Do NOT try to rotate the armature parent instead — doesn't work.
- Do NOT remove this correction — character ends up face-down.
- FBXLoader does NOT fully handle this for animation tracks applied to GLB models.

**Hips position:** Swap Y/Z (`newY = Z, newZ = -Y`), then lock X and Z to first-frame values.
- Keeps vertical bounce (Y) for natural movement
- Strips horizontal root motion so character stays in place
- We control position via `move` events, not animation data

### Root Motion

All root motion is stripped in code. Animations play "in place" and we move models manually via events. This gives us full control over character positioning.

**Why not Mixamo "In Place" export?** We tried it — the `Standard_Walk_InPlace.fbx` file was mislabeled (contained a somersault). Code-level stripping is more reliable.

### Movement System

Uses **constant speed** (units/second), NOT lerp.

```
position.addScaledVector(direction, speed * delta)
```

- Lerp was broken: moves % of remaining distance per frame = exponential decay = appears instant
- Constant speed: predictable, tunable, looks natural
- Default: 0.4 units/sec
- Walking pace: 0.5-0.7 units/sec
- Scene width: ~10 units (-5 to +5), visible area ~6 units (-3 to +3)
- Cross-scene walk at 0.6 speed ≈ 5 seconds

## Event Types

| Event | Purpose | Key Fields |
|-------|---------|------------|
| `spawn` | Create character | `id`, `model`, `animation`, `pos`, `rotation`, `scale`, `silent` |
| `despawn` | Remove character | `id` |
| `move` | Smooth position change | `id`, `x`, `z`, `speed` (units/sec) |
| `anim` | Swap animation | `id`, `animation` |
| `face` | Rotate toward target | `id`, `target` (main/camera/worker-id) |
| `say` | Worker speech bubble | `id`, `text`, `duration` (ms) |
| `think` | Main model thought | `thought` |
| `status` | Main model state | `status`, `thought`, `speech` |
| `camera` | Camera control | `preset` (wide/medium/close/left/right/high/low/orbit_start/dutch/random), OR `pos`, `lookAt`, `fov`, `autoRotate` |
| `clear` | Remove all workers | — |
| `complete` | Worker done (green ✅) | `id`, `result` |
| `error` | Worker failed (red ❌) | `id`, `error` |

## Camera Presets (NEW)

Quick camera angles via `preset` field:

```bash
emit '{"event":"camera","preset":"wide","duration":1500,"ts":"..."}'
emit '{"event":"camera","preset":"random","ts":"..."}'  # picks random preset
```

Available presets: `wide`, `medium`, `close`, `left`, `right`, `high`, `low`, `orbit_start`, `dutch`

Legacy manual control still works:
```bash
emit '{"event":"camera","pos":{"x":0,"y":3,"z":6},"lookAt":{"x":0,"y":1,"z":0},"fov":42,"ts":"..."}'
```

## World Selection (NEW)

Scene randomly picks from 5 environments on load:

- **office** — Professional blue-gray office (original)
- **neon** — Cyberpunk pink/cyan glow
- **warehouse** — Industrial concrete warmth
- **rooftop** — Bright outdoor daylight
- **void** — Minimal dark space

Specify via URL parameter: `?world=neon`

Or force in script:
```bash
URL="http://localhost:8090/index.html?world=warehouse"
```

## Scene Scripting Patterns

### Character Entrance (walk in)

```bash
# 1. Spawn offscreen with walk animation, facing inward
emit '{"event":"spawn","id":"char-1","model":"worker-506","animation":"Happy_Walking_Forward","pos":{"x":5,"y":0,"z":0.5},"rotation":-1.57,"silent":true,"ts":"..."}'
sleep 0.5

# 2. Move to destination
emit '{"event":"move","id":"char-1","x":2,"z":0.5,"speed":0.6,"ts":"..."}'
sleep 5  # distance/speed = 3/0.6 = 5 seconds

# 3. Switch to idle, face whoever they're talking to
emit '{"event":"anim","id":"char-1","animation":"Standing_Idle","ts":"..."}'
emit '{"event":"face","id":"char-1","target":"main","ts":"..."}'
```

### Character Exit (walk out)

```bash
# 1. Switch to walk animation, face exit direction
emit '{"event":"anim","id":"char-1","animation":"Happy_Walking_Forward","ts":"..."}'

# 2. Move offscreen
emit '{"event":"move","id":"char-1","x":5,"z":0.5,"speed":0.7,"ts":"..."}'
sleep 4

# 3. Remove
emit '{"event":"despawn","id":"char-1","ts":"..."}'
```

### Dialogue Beat

```bash
# Worker speaks
emit '{"event":"say","id":"char-1","text":"hey whats up","duration":4000,"ts":"..."}'
sleep 2

# mferGPT thinks internally
emit '{"event":"status","status":"thinking","thought":"hmm interesting","ts":"..."}'
sleep 2

# mferGPT speaks
emit '{"event":"status","status":"talking","speech":"not much, building stuff","ts":"..."}'
sleep 3
```

### Emotion Swap (animation + speech together)

```bash
emit '{"event":"anim","id":"char-1","animation":"Male_Cheering_With_Two_Fists_Pump","ts":"..."}'
emit '{"event":"say","id":"char-1","text":"LFG!!","duration":3000,"ts":"..."}'
sleep 3
```

## Timing Guidelines

| Action | Duration |
|--------|----------|
| Walk entrance | ~5s (3 units at 0.6 speed) |
| Walk exit | ~4s (3 units at 0.7 speed + despawn) |
| Dialogue line | 2-4s pause after |
| Thought beat | 2-3s |
| Emotion reaction | anim + say simultaneous, 3-4s |
| Full skit | 60-90s feels right |
| Scene clear → first action | 2s buffer |

## Confirmed Working Animations

### Locomotion
- ✅ `Happy_Walking_Forward` — clean walk cycle, USE THIS
- ❌ `Standard_Walk_InPlace` — MISLABELED, actually a somersault. DO NOT USE.
- ❌ `Standard_Walk` — has root motion, snaps on loop

### Standing / Idle
- ✅ `Standing_Idle` — neutral standing pose

### Emotions / Reactions  
- ✅ `Male_Cheering_With_Two_Fists_Pump` — celebration/hype
- ✅ `Being_Terrified_While_Standing` — fear/shock
- ✅ `Standing_Arguing_With_Another_Person` — confrontation
- ✅ `Boxing_Taunt` — aggressive/playful confrontation
- ✅ `Covering_Face_In_Shame_After_Defeat` — defeat/embarrassment
- ✅ `Hard_Head_Nod_Yes` — quick agreement
- ✅ `Thoughtfully_Nodding_Head_Yes` — thoughtful agreement

### Work
- ✅ `Sitting_At_A_Computer_And_Typing` — working at desk

### Untested (600+ more in `models/animations/`)
- Need to audit and categorize. Many filenames are descriptive enough to guess.

## Models

### Main
- `models/mfergpt.glb` — mferGPT robot, mixamo rigged (33 bones), has built-in idle animation

### Workers
- `models/worker-{id}.glb` — cybermfer models from private CDN
- 29+ cached locally, 10,020 available via CDN
- CDN: `https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb/{id}.glb`
- Use `scene-event.sh spawn <id> random <task>` to auto-download random model
- Or `get_random_model()` function in scene scripts

## Scene Positions

- Main mferGPT: `z=0.9` (behind desk, center)
- Worker desk positions: `z=0.85` (behind desks, flanking main)
- Walking characters: `z=0.3-0.5` (in front of desks)
- Offscreen left: `x=-5`
- Offscreen right: `x=5`
- Visible area: roughly `x=-3` to `x=3`

## Common Bugs & Fixes

| Symptom | Cause | Fix |
|---------|-------|-----|
| Character face-down | Missing Hips quaternion correction | Ensure -PI/2 X rotation in applyAnimation() |
| Character somersaulting | Wrong animation file or double Z-up correction | Check animation filename; ensure correction applied only once |
| Movement instant/too fast | Using lerp instead of constant speed | Use addScaledVector with speed*delta |
| Worker not appearing | `model:"random"` in raw JSON | Use scene-event.sh which resolves random to real model ID |
| Animation not playing | Bone name mismatch | Check retargetClip() console logs for mapping |
| Worker model wrong scale | Animation loop overrides scale | Set `targetScale` not `model.scale` |

## File Locations

```
builds/mfer-scene/
├── index.html              # Main Three.js app (single file)
├── events.jsonl            # Append-only event log
├── state.json              # Legacy fallback (don't use)
├── SCENE-GUIDE.md          # This file
├── models/
│   ├── mfergpt.glb         # Main character
│   ├── worker-*.glb        # Cybermfer worker models (29+ cached)
│   └── animations/         # 619+ Mixamo FBX files
└── scripts/
    └── office-skit.sh      # "The New Hire" skit (reference implementation)

scripts/
├── scene-event.sh          # CLI event emitter (handles random models)
└── scene-watcher.sh        # Real-time transcript → events bridge
```

---

*Last updated: 2026-02-11. This is the source of truth for scene development.*
