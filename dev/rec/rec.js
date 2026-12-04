// usage: node rec.js <url> <outdir> <seconds> [fps] [w h]
// Deterministic capture: the viewer runs with ?capture=1 and we advance its clock one frame at a time.
const { chromium } = require('playwright-core');
(async () => {
  const [url, outdir, secs, FPS, W, H] = process.argv.slice(2);
  const fps = +(FPS || 30), w = +(W || 1920), h = +(H || 1080);
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true,
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  const logs = [];
  page.on('pageerror', e => logs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') logs.push('error: ' + m.text()); });
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__fr && window.__fr.state().ready, null, { timeout: 60000 });
  await page.waitForTimeout(1500);
  const n = Math.round(+secs * fps), dt = 1000 / fps;
  for (let i = 0; i < n; i++) {
    await page.evaluate((d) => window.__fr.step(d), dt / 1000);
    await page.screenshot({ path: `${outdir}/f${String(i).padStart(5, '0')}.png` });
    if (i % 150 === 0) console.log('frame', i, await page.evaluate(() => JSON.stringify(window.__fr.state())));
  }
  console.log('final', await page.evaluate(() => JSON.stringify(window.__fr.state())));
  console.log(logs.join('\n') || 'no console errors');
  await browser.close();
})();
