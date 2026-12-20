
import re, os, json
from xml.sax.saxutils import escape
D='/workspace/flight-replay-pages-deploy/'
h=open('/workspace/bh80/before/index.html',encoding='utf-8').read()
title="Flight Replay: Verified Orbital Launch Telemetry, 179 Flights"
desc="Verify orbital launch telemetry for 179 flights from SpaceX, Rocket Lab, Blue Origin and NASA, read by OCR from public webcast overlays, with 3D replay."
ogd="Orbital launch telemetry verification software for 179 flights across SpaceX (Starship, Falcon 9), Rocket Lab (Electron), Blue Origin (New Glenn) and NASA (Artemis I, Apollo 11). Telemetry is read from public webcast overlays via OCR, and from official public-domain NASA flight reports for Artemis I and Apollo 11. Not official provider data. Interactive 3D replay."
def rep(pat, new):
    global h
    h, n = re.subn(pat, lambda m: new, h, count=1)
    assert n==1, pat
rep(r'<title>.*?</title>', f'<title>{title}</title>')
rep(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{desc}">')
rep(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{title}">')
rep(r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{ogd}">')
rep(r'<meta name="twitter:title" content="[^"]*">', f'<meta name="twitter:title" content="{title}">')
rep(r'<meta name="twitter:description" content="[^"]*">', f'<meta name="twitter:description" content="{ogd}">')
m=re.search(r'<script type="application/ld\+json">\n(.*?)\n<\/script>', h, re.S)
ld=json.loads(m.group(1))
attrib=("Telemetry is read from public webcast overlays via OCR, and from official public-domain NASA flight reports for Artemis I and Apollo 11. "
        "It is not official provider data. Flight Replay is an independent open-source project and is not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.")
app, ds = ld['@graph']
app['@type']=["SoftwareApplication","WebApplication"]
app['description']=("Open-source orbital launch telemetry verification software with an interactive 3D globe replay. "
  "Covers 179 flights: SpaceX Starship and Falcon 9, Rocket Lab Electron, Blue Origin New Glenn, and NASA Artemis I and Apollo 11. "
  "Each channel records whether a value was read from the source or modelled, and values outside physical bounds are rejected. " + attrib)
ds['name']="Flight Replay Verified Orbital Launch Telemetry Corpus"
ds['description']=("Verified orbital launch telemetry for 179 flights across SpaceX Starship and Falcon 9, Rocket Lab Electron, Blue Origin New Glenn, "
  "and NASA Artemis I and Apollo 11, including speed, altitude, G-load, dynamic pressure and mission events such as Max Q, MECO, staging, SECO and apogee, "
  "with explicit read-versus-modelled provenance and fail-closed bounds. " + attrib)
ds['keywords']=["orbital launch telemetry","telemetry verification","Starship","Falcon 9","Electron","New Glenn","Artemis I","Apollo 11","OCR"]
new=json.dumps(ld, indent=2, ensure_ascii=False)
json.loads(new)
h=h[:m.start(1)]+new+h[m.end(1):]
assert '\u2014' not in h and '\u2013' not in h
open(D+'index.html','w',encoding='utf-8').write(h)

base='https://flightreplay.org/'
dirs=sorted(d for d in os.listdir(D+'flights') if os.path.isdir(D+'flights/'+d) and os.path.isfile(D+'flights/'+d+'/index.html'))
old=re.findall(r'<loc>([^<]*)</loc>', open('/workspace/bh80/before/sitemap.xml').read())
oldids=[re.search(r'/flights/([^/]+)/$',u).group(1) for u in old if re.match(r'https://flightreplay.org/flights/[^/]+/$', u)]
order=[i for i in oldids if i in dirs]+[i for i in dirs if i not in oldids]
top=[(base,'1.0'),(base+'flights/','0.9'),(base+'compare/','0.8'),(base+'sandbox/','0.8'),(base+'sim/','0.7'),(base+'llms.txt','0.6')]
lines=['<?xml version="1.0" encoding="UTF-8"?>','<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
for u,p in top: lines.append(f'  <url><loc>{u}</loc><lastmod>2026-12-20</lastmod><priority>{p}</priority></url>')
for i in order: lines.append(f'  <url><loc>{base}flights/{escape(i)}/</loc><lastmod>2026-12-20</lastmod><priority>0.8</priority></url>')
lines.append('</urlset>')
s='\n'.join(lines)+'\n'
assert '\u2014' not in s and '\u2013' not in s
open(D+'sitemap.xml','w').write(s)
print('dirs',len(dirs),'sitemap urls',len(top)+len(order))
print(len(title),len(desc))
