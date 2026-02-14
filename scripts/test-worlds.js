#!/usr/bin/env node
/**
 * Render a single test frame from each world for visual QA.
 * Spawns one character, captures one frame. Fast.
 */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE_URL = 'http://localhost:8091';
const WORLDS_DIR = path.join(__dirname, '..', 'worlds');
const OUT_DIR = path.join(__dirname, '..', 'output', 'world-tests');

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  
  const worlds = fs.readdirSync(WORLDS_DIR)
    .filter(f => f.endsWith('.json'))
    .map(f => f.replace('.json', ''))
    .sort();
  
  console.log(`Testing ${worlds.length} worlds...`);
  
  const browser = await chromium.launch({
    headless: true,
    args: ['--use-gl=angle', '--enable-webgl', '--no-sandbox']
  });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    deviceScaleFactor: 1,
  });
  
  for (const world of worlds) {
    const page = await context.newPage();
    const url = `${BASE_URL}/?world=worlds/${world}.json&events=__none__&norobot=1`;
    
    try {
      await page.goto(url, { waitUntil: 'networkidle', timeout: 15000 });
      await page.waitForFunction(() => window.handleEvent && window.renderer, { timeout: 10000 });
      
      // Spawn a test character
      await page.evaluate(() => {
        window._captureMode = true;
        window.handleEvent({ event: 'spawn', id: 'test', model: 'worker-3000', animation: 'Standing_Idle', pos: { x: 0, y: 0, z: 0.4 }, silent: true });
      });
      
      // Wait for model to load
      await page.waitForFunction(() => window._pendingLoads === 0, { timeout: 20000 });
      
      // Render a few frames to let things settle
      for (let i = 0; i < 5; i++) {
        await page.evaluate(() => {
          if (window.mixers) for (const m of window.mixers) m.update(1/30);
          if (window.composer) window.composer.render();
          else if (window.renderer) window.renderer.render(window.scene, window.camera);
        });
        await page.waitForTimeout(50);
      }
      
      const outPath = path.join(OUT_DIR, `${world}.png`);
      await page.screenshot({ path: outPath, type: 'png' });
      console.log(`  ✅ ${world}`);
    } catch (e) {
      console.log(`  ❌ ${world}: ${e.message.substring(0, 80)}`);
    }
    
    await page.close();
  }
  
  await browser.close();
  console.log(`\nDone! Screenshots in: ${OUT_DIR}`);
}

main().catch(e => { console.error(e); process.exit(1); });
