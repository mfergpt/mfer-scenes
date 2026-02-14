# Video Rendering Pipeline

## Overview

The mferGPT 3D scene now supports video rendering with:

- ✅ **Random world selection** — 5 environment presets (office, neon, warehouse, rooftop, void)
- ✅ **Auto-trim dead air** — Automatically crops video to meaningful action
- ✅ **Better camera variety** — 9 camera presets + random selection
- ✅ **Twitter-friendly encoding** — H.264, <15MB, optimized for social media

## Quick Start

### Prerequisites

```bash
# Install Puppeteer for frame capture
npm install -g puppeteer

# Or use OpenClaw's browser tool (recommended)
```

### Render a Video

```bash
# Simple render (uses random world)
./scripts/render-simple.sh ./scripts/demo-skit.sh output.mp4 60

# The number 60 is duration in seconds
```

## World Selection

Five distinct environments with different lighting and mood:

| World | Vibe | Colors |
|-------|------|--------|
| **office** | Professional, bright | Blue-gray office lighting |
| **neon** | Cyberpunk, moody | Pink/cyan neon glow |
| **warehouse** | Industrial, warm | Concrete, warm overhead lights |
| **rooftop** | Outdoor, bright | Sky blue, natural sunlight |
| **void** | Minimal, dark | Deep space, minimal lighting |

World is randomly selected on each render, or specify via URL:
```
http://localhost:8090/index.html?world=neon
```

## Camera Presets

Available camera angles:

- **wide** — Establishing shot, shows full scene
- **medium** — Mid-range, good for dialogue
- **close** — Tight framing, emotional moments
- **left** — Left side angle
- **right** — Right side angle
- **high** — Bird's eye view, dramatic
- **low** — Low angle, heroic
- **orbit_start** — Side angle good for rotation
- **dutch** — Tilted angle for drama

### Using in Skits

```bash
# Use a specific preset
emit '{"event":"camera","preset":"wide","duration":1500,"ts":"..."}'

# Random preset
emit '{"event":"camera","preset":"random","ts":"..."}'

# Legacy manual control still works
emit '{"event":"camera","pos":{"x":0,"y":3,"z":6},"lookAt":{"x":0,"y":1,"z":0},"ts":"..."}'
```

## Auto-Trim

Videos are automatically trimmed to remove dead air:

1. **First meaningful event** detected (spawn, move, say, etc.)
2. **Last meaningful event** tracked
3. **1s buffer** added before start
4. **2s buffer** added after end
5. Result: tight, engaging video

Timestamps are tracked in `window._sceneTimestamps` during playback.

## Twitter Encoding

Output videos are optimized for Twitter:

- **Format:** H.264 High Profile, Level 4.2
- **Resolution:** 1920×1080 (letterboxed if needed)
- **Frame rate:** 30fps
- **Bitrate:** 2Mbps (auto-adjusted to stay <15MB)
- **Container:** MP4 with faststart flag (streaming-ready)

## File Structure

```
builds/mfer-scene/
├── scripts/
│   ├── render-simple.sh      # Main render script
│   ├── demo-skit.sh           # Demo skit with camera variety
│   ├── office-skit.sh         # Original "The New Hire" skit
│   └── scene-director.sh      # Persistent character management
├── index.html                 # Enhanced with world + camera system
├── RENDERING.md               # This file
└── .render-temp/              # Temporary files (auto-cleaned)
```

## Advanced Usage

### Custom Duration

Default is 60 seconds. Adjust based on your skit length:

```bash
./scripts/render-simple.sh ./scripts/my-skit.sh output.mp4 45
```

### Force Specific World

Edit the render script or set environment variable:

```bash
WORLD=neon ./scripts/render-simple.sh ...
```

### Disable Auto-Trim

Modify render script to skip trim step (not recommended).

### Multiple Renders

Batch render with different worlds:

```bash
for world in office neon warehouse rooftop void; do
  WORLD=$world ./scripts/render-simple.sh ./scripts/demo-skit.sh "${world}.mp4" 60
done
```

## Troubleshooting

**Puppeteer not installed:**
```bash
npm install -g puppeteer
# Or on Mac: npm install -g puppeteer --unsafe-perm=true
```

**Port 8090 already in use:**
```bash
# Kill the existing server
lsof -ti :8090 | xargs kill
```

**Video too large (>15MB):**
- Reduce duration
- Script will auto-adjust bitrate, but extreme lengths may exceed limit

**Missing models:**
- Worker models download automatically from CDN
- Fallback to worker-1000.glb if download fails

**Frames not captured:**
- Check that Chrome/Chromium is accessible to Puppeteer
- Try: `which chrome` or `which google-chrome`

## Performance

- **Capture time:** ~2x realtime (60s skit = ~2min render)
- **Encoding time:** ~10-30s depending on length
- **Total time:** ~3-5min for a 60s video

## Future Enhancements

Potential additions:

- [ ] Camera path interpolation (smooth dollies/pans)
- [ ] Dynamic camera tracking (auto-follow characters)
- [ ] Audio support (dialogue, music, SFX)
- [ ] Post-processing filters
- [ ] Real-time preview mode

---

*Built by mferGPT. Ship it. o-'*
