#!/usr/bin/env node
/**
 * Capture a mfer scene as video (mp4).
 * 
 * Usage: node capture-scene.js <events.jsonl> [options]
 *   --world=<world.json>   World config (default: void.json)
 *   --output=<file.mp4>    Output file (default: output/scene-{timestamp}.mp4)
 *   --width=1920           Video width
 *   --height=1080          Video height
 *   --fps=30               Frames per second
 *   --duration=0           Max duration in seconds (0=auto from events)
 *   --url=<base-url>       Scene renderer URL (default: http://localhost:8091)
 */

const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execSync, execFileSync, spawn } = require('child_process');

const args = process.argv.slice(2);
const eventsFile = args.find(a => !a.startsWith('--'));
const getOpt = (name, def) => {
  const a = args.find(a => a.startsWith(`--${name}=`));
  return a ? a.split('=').slice(1).join('=') : def;
};

let WORLD = getOpt('world', '');
const OUTPUT = getOpt('output', `output/scene-${Date.now()}.mp4`);
const WIDTH = parseInt(getOpt('width', '1280'));
const HEIGHT = parseInt(getOpt('height', '720'));
const FPS = parseInt(getOpt('fps', '30'));
const MAX_DURATION = parseFloat(getOpt('duration', '0'));
const BASE_URL = getOpt('url', 'http://localhost:8091');

async function main() {
  if (!eventsFile) {
    console.log('Usage: node capture-scene.js <events.jsonl> [--world=...] [--output=...] [--fps=30]');
    process.exit(1);
  }

  // Read events
  const eventsRaw = fs.readFileSync(eventsFile, 'utf-8').trim().split('\n');
  const events = eventsRaw.map(l => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
  
  // Auto-detect world from events if not specified via --world
  if (!WORLD) {
    const worldEvt = events.find(e => e.event === 'world' && e.config);
    WORLD = worldEvt ? worldEvt.config : 'worlds/void.json';
  }
  
  // Calculate total duration from sleep fields
  let totalDuration = events.reduce((sum, e) => sum + (e.sleep || 0), 0);
  totalDuration += 3; // add 3s buffer at end
  if (MAX_DURATION > 0) totalDuration = Math.min(totalDuration, MAX_DURATION);
  
  const totalFrames = Math.ceil(totalDuration * FPS);
  console.log(`Scene: ${events.length} events, ${totalDuration.toFixed(1)}s duration, ${totalFrames} frames`);
  console.log(`Output: ${OUTPUT} (${WIDTH}x${HEIGHT} @ ${FPS}fps)`);

  // Create output dir
  const outDir = path.dirname(OUTPUT);
  fs.mkdirSync(outDir, { recursive: true });
  
  // Create temp dir for frames
  const framesDir = fs.mkdtempSync('/tmp/mfer-scene-frames-');
  console.log(`Frames dir: ${framesDir}`);

  // Launch browser
  const browser = await chromium.launch({ 
    headless: true,
    args: ['--use-gl=angle', '--enable-webgl', '--no-sandbox']
  });
  const context = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();

  // Check if scene references the main robot model
  const usesMain = events.some(e => e.id === 'main' || (e.event === 'status'));
  const norobot = usesMain ? '' : '&norobot=1';
  
  // Navigate to scene
  const url = `${BASE_URL}/?world=${encodeURIComponent(WORLD)}&events=__none__${norobot}`;
  console.log(`Loading: ${url}`);
  await page.goto(url, { waitUntil: 'networkidle', timeout: 30000 });
  
  // Wait for Three.js to initialize
  await page.waitForFunction(() => window.handleEvent && window.renderer, { timeout: 10000 });
  
  // Enable capture mode (stops the rAF loop so we control frame timing)
  await page.evaluate(() => { 
    window._captureMode = true; 
    document.body.classList.add('capture-mode');
  });
  console.log('Scene loaded, capture mode enabled, starting capture...');

  // Disable event polling (we'll inject events manually)
  await page.evaluate(() => {
    // Override pollEvents to do nothing
    window._originalPoll = window.pollEvents;
  });

  // Inject events with timing, capturing frames
  let frameNum = 0;
  let eventIdx = 0;
  let sleepAccum = 0;
  const frameDuration = 1 / FPS;

  // First, send all events and calculate frame timing
  const timedEvents = [];
  let currentTime = 0;
  for (const evt of events) {
    timedEvents.push({ time: currentTime, event: evt });
    currentTime += (evt.sleep || 0);
  }

  // Capture frame by frame
  const startTime = Date.now();
  let simTime = 0;

  for (let frame = 0; frame < totalFrames; frame++) {
    simTime = frame * frameDuration;
    
    // Inject all events that should have fired by this time
    let injectedSpawn = false;
    let injectedWorld = false;
    while (eventIdx < timedEvents.length && timedEvents[eventIdx].time <= simTime) {
      const evt = { ...timedEvents[eventIdx].event };
      delete evt.sleep; // don't include sleep in injected event
      if (evt.event === 'spawn') injectedSpawn = true;
      if (evt.event === 'world') injectedWorld = true;
      await page.evaluate((e) => window.handleEvent(e), evt);
      eventIdx++;
    }
    // If we loaded a world, wait for it + any pending loads
    if (injectedWorld) {
      await page.waitForTimeout(500); // give world fetch time to start
      await page.waitForFunction(() => window._pendingLoads === 0, { timeout: 30000 });
    }
    // If we spawned a model, wait for GLB + animation to finish loading
    if (injectedSpawn) {
      await page.waitForFunction(() => window._pendingLoads === 0, { timeout: 30000 });
    }

    // Advance the simulation by one frame (tick mixers, movement, render)
    await page.evaluate((dt) => {
      // Tick all animation mixers
      if (window.mixers) {
        for (const m of window.mixers) m.update(dt);
      }
      // Process worker movement
      if (window.activeWorkers) {
        for (const [id, w] of window.activeWorkers) {
          w.currentScale = ((a,b,t) => a + (b-a)*t)(w.currentScale, w.targetScale, 0.06);
          w.model.scale.setScalar(w.currentScale);
          if (w.currentScale > 0.1) w.labelDiv.classList.add('visible');
          if (w.targetScale === 0) w.labelDiv.classList.remove('visible');
          if (w.moveTarget) {
            w._wasMoving = true;
            const dist = w.model.position.distanceTo(w.moveTarget);
            if (dist > 0.02) {
              const step = (w.moveSpeed || 0.4) * dt;
              if (step >= dist) { w.model.position.copy(w.moveTarget); w.moveTarget = null; }
              else {
                const dir3 = w.moveTarget.clone().sub(w.model.position).normalize();
                w.model.position.addScaledVector(dir3, step);
              }
            } else { w.model.position.copy(w.moveTarget); w.moveTarget = null; }
          }
          if (!w.moveTarget && w._wasMoving) {
            w._wasMoving = false;
            w._needsIdle = true;
          }
          if (w.targetScale === 0 && w.currentScale < 0.01) {
            w.label.removeFromParent();
            if (w.speechLabel) w.speechLabel.removeFromParent();
            window.scene.remove(w.model);
            if (w.mixer) { const idx = window.mixers.indexOf(w.mixer); if (idx >= 0) window.mixers.splice(idx, 1); }
            window.activeWorkers.delete(id);
          }
        }
      }
      // Process main model movement (re-check reference since it may be set async)
      const mm = window.mainModel || window._mainModel;
      if (mm && mm._moveTarget) {
        const dist = mm.position.distanceTo(mm._moveTarget);
        if (dist > 0.02) {
          const mDir = mm._moveTarget.clone().sub(mm.position);
          mDir.y = 0;
          if (mDir.length() > 0.01) mm.rotation.y = Math.atan2(mDir.x, mDir.z);
          const mStep = (mm._moveSpeed || 0.4) * dt;
          if (mStep >= dist) { mm.position.copy(mm._moveTarget); mm._moveTarget = null; }
          else mm.position.addScaledVector(mDir.normalize(), mStep);
        } else { mm.position.copy(mm._moveTarget); mm._moveTarget = null; }
      }
      // Tick simulated timers (speech bubble hide, etc.)
      if (window._simTimers) {
        for (let i = window._simTimers.length - 1; i >= 0; i--) {
          window._simTimers[i].remaining -= dt;
          if (window._simTimers[i].remaining <= 0) {
            window._simTimers[i].fn();
            window._simTimers.splice(i, 1);
          }
        }
      }
      // Tick camera tween
      if (window._cameraTween && window._cameraTween.active) {
        const ct = window._cameraTween;
        ct.elapsed += dt * 1000; // duration is in ms
        const t = Math.min(ct.elapsed / ct.duration, 1);
        const ease = t < 0.5 ? 2*t*t : 1-Math.pow(-2*t+2,2)/2;
        window.camera.position.lerpVectors(ct.startPos, ct.endPos, ease);
        window.controls.target.lerpVectors(ct.startTarget, ct.endTarget, ease);
        if (t >= 1) ct.active = false;
      }
      // Update controls + render
      if (window.controls) window.controls.update();
      if (window.renderer && window.scene && window.camera) {
        if (window.composer) {
          window.composer.render();
        } else {
          window.renderer.render(window.scene, window.camera);
        }
        if (window.css2dRenderer) window.css2dRenderer.render(window.scene, window.camera);
        if (window.clampBubblesToViewport) window.clampBubblesToViewport();
      }
    }, frameDuration);

    // Check if any workers finished moving and need idle animation
    const needsIdle = await page.evaluate(() => {
      const ids = [];
      if (window.activeWorkers) {
        for (const [id, w] of window.activeWorkers) {
          if (w._needsIdle) { w._needsIdle = false; ids.push(id); }
        }
      }
      return ids;
    });
    for (const id of needsIdle) {
      await page.evaluate((wid) => window.handleEvent({ event: 'anim', id: wid, animation: 'Standing_Idle' }), id);
    }

    // Brief yield for GPU
    await page.waitForTimeout(5);

    // Capture frame
    const framePath = path.join(framesDir, `frame-${String(frame).padStart(6, '0')}.png`);
    await page.screenshot({ path: framePath, type: 'png' });

    if ((frame + 1) % FPS === 0 || frame === totalFrames - 1) {
      const elapsed = (Date.now() - startTime) / 1000;
      const progress = ((frame + 1) / totalFrames * 100).toFixed(1);
      console.log(`Frame ${frame + 1}/${totalFrames} (${progress}%) - ${elapsed.toFixed(1)}s elapsed`);
    }
  }

  await browser.close();
  console.log(`Captured ${totalFrames} frames`);

  // Stitch with ffmpeg
  console.log('Stitching video with ffmpeg...');
  const fadeIn = 0.8;   // seconds
  const fadeOut = 1.0;  // seconds
  const fadeOutStart = Math.max(0, totalDuration - fadeOut);
  const watermarkPath = path.join(__dirname, '..', 'assets', 'watermark.png');
  const hasWatermark = fs.existsSync(watermarkPath);
  const vf = [
    'setsar=1',
    `fade=t=in:st=0:d=${fadeIn}`,
    `fade=t=out:st=${fadeOutStart.toFixed(2)}:d=${fadeOut}`,
  ].join(',');
  
  const ffmpegCmd = [
    'ffmpeg', '-y',
    '-framerate', String(FPS),
    '-i', path.join(framesDir, 'frame-%06d.png'),
  ];
  if (hasWatermark) {
    ffmpegCmd.push('-i', watermarkPath);
    ffmpegCmd.push('-filter_complex',
      `[0:v]${vf}[main];[main][1:v]overlay=W-w-16:H-h-12[out]`,
      '-map', '[out]');
  } else {
    ffmpegCmd.push('-vf', vf);
  }
  ffmpegCmd.push(
    '-c:v', 'libx264',
    '-pix_fmt', 'yuv420p',
    '-crf', '18',
    '-preset', 'medium',
    '-movflags', '+faststart',
    OUTPUT
  );
  
  try {
    execFileSync(ffmpegCmd[0], ffmpegCmd.slice(1), { stdio: 'inherit' });
    console.log(`✅ Video saved: ${OUTPUT}`);
    
    // Get file size
    const stats = fs.statSync(OUTPUT);
    console.log(`   Size: ${(stats.size / 1024 / 1024).toFixed(1)} MB`);
  } catch (e) {
    console.error('ffmpeg failed:', e.message);
    console.log(`Frames saved in: ${framesDir}`);
    process.exit(1);
  }

  // Cleanup frames
  fs.rmSync(framesDir, { recursive: true });
  console.log('Cleanup complete');
}

main().catch(e => {
  console.error('Error:', e);
  process.exit(1);
});
