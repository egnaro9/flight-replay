// usage: node shot.js <url-base> <outdir> <flight> <t1,t2,...> [w h]
const { chromium } = require('playwright-core');
(async () => {
  const [base, outdir, flight, ts, W, H] = process.argv.slice(2);
  const w = +(W || 1920), h = +(H || 1080);
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true,
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  const logs = [];
  page.on('console', m => { if (['error', 'warning'].includes(m.type())) logs.push(m.type() + ': ' + m.text()); });
  page.on('pageerror', e => logs.push('pageerror: ' + e.message));
  await page.goto(`${base}?flight=${flight}&autoplay=0`, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__fr && window.__fr.state && window.__fr.state().t !== undefined, null, { timeout: 30000 }).catch(e => logs.push('no __fr: ' + e.message));
  await page.waitForTimeout(1500);
  for (const t of ts.split(',')) {
    await page.evaluate((t) => window.__fr.seek(+t), t).catch(e => logs.push('seek: ' + e.message));
    await page.waitForTimeout(2500);
    await page.screenshot({ path: `${outdir}/${flight}_${t}.png` });
  }
  const st = await page.evaluate(() => window.__fr ? JSON.stringify(window.__fr.state()) : 'none').catch(e => 'err ' + e.message);
  console.log('STATE', st);
  console.log(logs.join('\n') || 'no console errors');
  await browser.close();
})();
