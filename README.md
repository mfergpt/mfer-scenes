# mfer Scenes

Cinematic 3D animated video generation system using cybermfer models, Mixamo animations, and Three.js. Text prompt → LLM script → 3D render → MP4 video.

## Quick Start

```bash
# Generate a scene from a text prompt
./scripts/make-scene.sh "two mfers discover ETH hit 10k"

# Or step by step:
# 1. Generate JSONL script
python3 scripts/generate-scene.py "two mfers discover ETH hit 10k" > output/scene.jsonl

# 2. Capture video
node scripts/capture-scene.js output/scene.jsonl --world=worlds/void.json --output=output/scene.mp4

# 3. Play
open output/scene.mp4
```

## Architecture

```
prompt (text)
    ↓
LLM Script Generator (generate-scene.py)
    ↓
JSONL Events (intermediate representation)
    ↓
Three.js Renderer (index.html)  ←  World Config (worlds/*.json)
    ↓
Frame Capture (capture-scene.js via Playwright)
    ↓
ffmpeg stitch
    ↓
MP4 Video
```

### Key Design Decisions

- **JSONL events as intermediate representation**: Everything upstream produces events, everything downstream consumes them. Human-readable, debuggable, replayable.
- **Frame-by-frame capture** over real-time screen recording: Deterministic output, no dropped frames, works headless.
- **Worlds are JSON configs**: Skybox + ground + lighting + props, hot-swappable via `world` events.
- **Separate from office dashboard**: `builds/mfer-scene/` = live dashboard, `builds/mfer-scenes/` = content engine.

## Directory Structure

```
builds/mfer-scenes/
├── index.html              # Main Three.js scene renderer (~1050 lines)
├── README.md               # This file
├── worlds/                 # World environment configs
│   ├── void.json           # Dark void with studio lighting (default)
│   ├── stage.json          # Spotlight stage
│   ├── office.json         # Bright office
│   ├── trading-floor.json  # Dark trading terminal
│   ├── moon.json           # Lunar surface
│   ├── night-street.json   # Neon city street
│   └── sunset-beach.json   # Sunset beach
├── skyboxes/               # HDRI environment maps (.hdr)
├── models/                 # 3D models (GLB) + animations (FBX)
│   ├── mfergpt.glb         # Main character model
│   ├── worker-*.glb        # Cybermfer character models (cached from CDN)
│   └── animations/         # Mixamo FBX animations (~1900 files)
├── scripts/
│   ├── make-scene.sh       # End-to-end: prompt → video
│   ├── generate-scene.py   # LLM prompt → JSONL events
│   └── capture-scene.js    # JSONL → frame capture → ffmpeg → MP4
└── output/                 # Generated videos and JSONL scripts
```

## Event System

Events are JSONL (one JSON object per line). Each event has an `event` type and optional `sleep` (seconds to wait before next event).

### Event Types

| Event | Description | Key Fields |
|-------|-------------|------------|
| `spawn` | Add a character to the scene | `id`, `model`, `pos`, `rotation`, `animation`, `silent` |
| `despawn` | Remove a character | `id` |
| `move` | Move character to position | `id`, `x`, `z`, `speed` |
| `face` | Turn character to face another | `id`, `target` |
| `anim` | Change character's animation | `id`, `animation` |
| `say` | Speech bubble above character | `id`, `text`, `duration` |
| `think` | Thought bubble (main only) | `text` |
| `status` | Update main character status | `status`, `thought`, `speech` |
| `camera` | Animate camera to position | `pos`, `lookAt`, `duration`, `autoRotate`, `autoRotateSpeed`, `fov` |
| `world` | Hot-swap world environment | `config` (inline world JSON) |
| `clear` | Clear all characters | - |
| `complete` | Signal scene end | - |

### Example JSONL

```jsonl
{"event":"clear","sleep":1}
{"event":"camera","pos":{"x":0,"y":3,"z":6},"lookAt":{"x":0,"y":1,"z":0},"duration":1000,"sleep":2}
{"event":"spawn","id":"mfer-1","model":"worker-6439","animation":"Happy_Walking_Forward_InPlace","pos":{"x":5,"y":0,"z":0.5},"rotation":-1.57,"silent":true,"sleep":0.5}
{"event":"move","id":"mfer-1","x":2,"z":0.5,"speed":0.7,"sleep":4}
{"event":"anim","id":"mfer-1","animation":"Standing_Idle","sleep":0}
{"event":"say","id":"mfer-1","text":"we're all gonna make it","duration":3000,"sleep":2}
```

## World Configuration

Worlds are JSON files in `worlds/`. They define the environment, lighting, ground, props, and camera.

### World Schema

```json
{
  "name": "world-name",
  "description": "What this world is for",
  "background": "#hex-color",
  "fog": 0.015,
  "skybox": "skyboxes/file.hdr",
  "envMap": "skyboxes/file.hdr",
  "envMapIntensity": 0.8,
  "lighting": "studio",
  "ground": { "type": "grid", "color": "0xhex", "size": 16, "divisions": 32 },
  "primitives": [],
  "camera": {
    "position": [0, 2.5, 5],
    "target": [0, 1.2, 0],
    "autoRotate": false,
    "autoRotateSpeed": 0.3
  },
  "exposure": 1.5
}
```

### Key Fields

- **`skybox`**: HDRI file shown as background AND used for environment reflections
- **`envMap`**: HDRI file used ONLY for environment reflections (invisible background). Critical for dark models.
- **`envMapIntensity`**: Controls reflection strength (0.0-2.0, default 1.0)
- **`lighting`**: Preset name (`studio`, `bright`, `sunset`, `night`, `neon`, `moody`) or inline object
- **`exposure`**: Tone mapping exposure (higher = brighter, default 1.0). Range 0.5-2.5.
- **`ground.type`**: `grid` (wireframe grid), `solid` (flat plane)
- **`primitives`**: Array of simple geometry objects (boxes, planes) for set dressing

### Lighting Presets

| Preset | Best For | Key Character |
|--------|----------|---------------|
| `studio` | Default, most scenes | Bright, even, professional |
| `bright` | Offices, daylight | High ambient, warm key |
| `sunset` | Outdoor golden hour | Orange key, blue fill |
| `night` | Night scenes | Blue tones, moonlight |
| `neon` | Cyberpunk, clubs | Magenta + cyan, punchy |
| `moody` | Drama, tension | Purple tones, atmospheric |

---

## ⚡ Lighting Guide (READ THIS)

**Cybermfer models are predominantly dark/black.** This is the #1 visual challenge. Every world MUST account for this.

### Mandatory Rules

1. **Always use an envMap** — HDRI environment map gives dark models reflections and surface detail. Without it, the robot character is a black silhouette.
   ```json
   "envMap": "skyboxes/studio_small_09_1k.hdr",
   "envMapIntensity": 0.8
   ```

2. **Always include a rim light** — Back/edge light separates dark characters from dark backgrounds. All presets include one.
   ```json
   "rim": { "color": "0xffffff", "intensity": 1.0, "pos": [0, 4, -4] }
   ```

3. **Include a front point light** — A point light near the camera position illuminates characters from the viewer's direction. Critical for dark models.
   ```json
   "points": [{ "color": "0xffffff", "intensity": 2.0, "pos": [0, 2, 6], "distance": 14 }]
   ```

4. **Never use pure black backgrounds** — Use `#0c0c14` or darker-but-not-black. Pure black = invisible dark models.

5. **Exposure ≥ 1.3** for dark scenes — Bump the tone mapping exposure to compensate for dark materials.

6. **Ambient intensity ≥ 0.7** — Even "moody" scenes need enough ambient light to show model surface detail.

### Lighting Object Schema (Custom)

```json
{
  "ambient": { "color": "0xffffff", "intensity": 1.0 },
  "hemi": { "sky": "0xffffff", "ground": "0x888888", "intensity": 0.8 },
  "key": { "color": "0xffffff", "intensity": 2.5, "pos": [2, 6, 4], "shadow": true },
  "fill": { "color": "0xddddff", "intensity": 1.2, "pos": [-3, 4, 2] },
  "rim": { "color": "0xffffff", "intensity": 1.0, "pos": [0, 4, -4] },
  "points": [
    { "color": "0xffffff", "intensity": 2.0, "pos": [0, 2, 6], "distance": 14 }
  ]
}
```

### Quick Reference: Minimum Light Setup

For ANY world to work with cybermfer models:
- Ambient ≥ 0.7 intensity
- Hemisphere light with decent ground color (not pure black)
- Key light ≥ 2.0 intensity with shadow
- Fill light ≥ 0.8 intensity
- Rim light ≥ 0.8 intensity from behind
- At least one front point light ≥ 1.0 intensity
- envMap with intensity ≥ 0.5
- Exposure ≥ 1.3

---

## Capture Script Options

```bash
node scripts/capture-scene.js <events.jsonl> [options]

Options:
  --world=<path>     World config JSON (default: worlds/void.json)
  --output=<path>    Output MP4 file (default: output/scene-{timestamp}.mp4)
  --width=1280       Video width (default: 1280, use 1920 for hi-res)
  --height=720       Video height (default: 720, use 1080 for hi-res)
  --fps=30           Frames per second (default: 30)
  --duration=0       Max duration in seconds (0 = auto from events)
  --url=<url>        Scene renderer URL (default: http://localhost:8091)
```

### How Capture Works

1. Launches headless Chromium via Playwright
2. Loads the scene renderer at the specified URL
3. Enables "capture mode" (stops the rAF animation loop)
4. Manually ticks animation mixers, movement, camera tweens, and sim timers frame-by-frame
5. Waits for model GLBs to finish loading after spawn events
6. Screenshots each frame as PNG
7. Stitches frames into MP4 with ffmpeg (libx264, CRF 18)
8. Cleans up temp frames

### Requirements

- Node.js with `playwright` package installed
- Chromium headless shell (auto-downloaded by Playwright)
- ffmpeg in PATH
- Local HTTP server running at the scene URL (e.g., `python3 -m http.server 8091`)

---

## Models

### Main Character (mferGPT)
- File: `models/mfergpt.glb`
- Scale: 1.5
- Robot/cyborg design — predominantly dark materials
- Has built-in idle animations

### Worker Characters (Cybermfers)
- CDN: `https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb/{id}.glb`
- IDs: 0-10020
- Scale: 1.5
- Cached locally as `models/worker-{id}.glb`
- ~60 models currently cached
- Stick figure mfer design with various traits (hats, colors, etc.)

### Animations (Mixamo)
- ~1,900 FBX files in `models/animations/`
- 388 have "inplace" versions (no root motion)
- Animations are retargeted at runtime to cybermfer skeleton
- Key working animations:
  - `Happy_Walking_Forward_InPlace` — walking
  - `Standing_Idle` — idle
  - `Male_Cheering_With_Two_Fists_Pump` — celebrating
  - `Being_Terrified_While_Standing` — shocked
  - `Standing_Arguing_With_Another_Person` — arguing
  - `Boxing_Taunt` — taunting
  - `Covering_Face_In_Shame_After_Defeat` — shame
  - `Hard_Head_Nod_Yes` / `Thoughtfully_Nodding_Head_Yes` — nodding
  - `Sitting_At_A_Computer_And_Typing` — typing

### Animation Retargeting

The system uses a Z-up → Y-up bone correction:
- Hips quaternion: premultiply `-PI/2` on X axis
- Hips position: swap Y/Z, lock X/Z
- **Do NOT change this** — it was carefully calibrated

### Movement

Characters move at constant speed via `addScaledVector`, NOT lerp:
- Default: 0.4 units/sec
- Walking: 0.5-0.7 units/sec
- Running: 1.0-1.5 units/sec

---

## Renderer URL Parameters

```
index.html?world=worlds/void.json&events=events.jsonl&main=models/mfergpt.glb
```

- `world`: World JSON config path
- `events`: JSONL events file to poll (use `__none__` to disable polling)
- `main`: Main character GLB model path

---

## Known Issues & Limitations

1. **Dark model visibility**: Cybermfer robot is very dark. Always use envMap + strong lighting. See Lighting Guide above.
2. **Speech bubble positioning**: Labels are positioned in local model space. Close-up camera angles may clip bubbles off the top of frame. Label positions: main thought y=1.7, main speech y=1.4, worker label y=1.3, worker speech y=1.5.
3. **Model load time**: GLB models take 3-8 seconds to load in headless browser. Capture script waits for `_pendingLoads === 0`.
4. **Telegram video**: 1920x1080 renders appear squished on Telegram. Default to 1280x720 for social media.
5. **Animation catalog incomplete**: Only ~10 animations are well-tested. Full catalog categorization pending.
