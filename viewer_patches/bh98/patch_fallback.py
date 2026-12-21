
p='/workspace/flight-replay-pages-deploy/sim_sky_ephemeris.js'; s=open(p).read()
old="""  const baseDate = launchUtc ? toUtcDate(launchUtc) : new Date('2026-03-20T18:00:00Z');"""
new="""  const baseDate = launchUtc ? toUtcDate(launchUtc) : fallbackLaunchDate(flight, site);"""
assert old in s; s=s.replace(old,new)
old2="// Compute full astronomical sky state"
helper='''// Daylight fallback for flights that carry no valid UTC launch timestamp (BH-98). The sun is
// computed for 14:00 local mean solar time at the launch site, on the flight calendar date when a
// title or date field gives one, else on the 2026 March equinox. The result is flagged
// verified:false, so the audit can tell it from a real UTC sun.
const MONTHS3 = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
function fallbackDateParts(flight) {
  const f = flight || {};
  const meta = f.meta || f;
  for (const v of [f.date, meta.date, f.isoDate, meta.isoDate]) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v || ''));
    if (m) return [+m[1], +m[2] - 1, +m[3]];
  }
  const t = /\(([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\s+(\d{4})/.exec(String(meta.title || f.title || ''));
  if (t && MONTHS3[t[1].toLowerCase()] !== undefined) return [+t[3], MONTHS3[t[1].toLowerCase()], +t[2]];
  return [2026, 2, 20];
}
function fallbackLaunchDate(flight, site) {
  const [y, mo, d] = fallbackDateParts(flight);
  const lon = site && Number.isFinite(site.lon) ? site.lon : -97.155;
  const utcHour = 14 - lon / 15;
  return new Date(Date.UTC(y, mo, d, 0, 0, 0) + utcHour * 3600000);
}

'''
assert old2 in s; s=s.replace(old2,helper+old2,1)
open(p,'w').write(s)
