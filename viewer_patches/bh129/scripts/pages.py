import json, re, html, math, sys
sys.path.insert(0, '/workspace/bh128-work')
import page_tpl
S='/workspace/bh129-work/stage_site/'
page_tpl.S=S
def hu(x,d=0):
    f=10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f,x)
def clock(t):
    t=int(round(t)); return 'T+%02d:%02d:%02d'%(t//3600,(t%3600)//60,t%60)
def esc(s): return html.escape(str(s),quote=False)
def ev(d,k):
    return next((e for e in d['events'] if e['key']==k), None)
DET=page_tpl.DET
DER=page_tpl.DER

# Starlink 13-1, Max Q withheld
slug='f9-20250121-starlink-13-1'
d=json.load(open(S+'data/'+slug+'.json'))
page=page_tpl.build(slug, 'f9-20251014-amazon-leo', withheld=True)
wh=[w for w in d.get('events_withheld') or [] if w.get('key')=='max_q']
reason=wh[0]['reason'] if wh else 'Max Q not reported'
if 'altitude overlay' not in reason:
    page=page.replace('Withheld because altitude overlay has a modelled gap across the Max Q window', 'Withheld: '+page_tpl.esc(reason))
    page=page.replace('Withheld due to altitude overlay gap across Max Q window', 'Withheld: '+page_tpl.esc(reason))
open(S+'flights/'+slug+'/index.html','w',encoding='utf-8').write(page)
print(slug, 'withheld reason:', reason, 'falcon badge', 'badge falcon' in page, 'iqQAb3p3uec' in page)

added=json.load(open('/workspace/bh129-work/added.json'))
for slug in [s for s in added if s.startswith('rl-')]:
    d=json.load(open(S+'data/'+slug+'.json')); m=d['meta']
    tpl=open(S+'flights/rl_electron_n101/index.html',encoding='utf-8').read()
    td=json.load(open(S+'data/rl_electron_n101.json'))['meta']
    page=tpl.replace('rl_electron_n101', slug)
    page=page.replace(esc(td['title']), esc(m['title'])).replace(td['title'], m['title'])
    # drop source proof badge
    page=page.replace('<span class="badge tag-exact">Source-Proofed (17/18)</span>', '')
    mq=ev(d,'max_q'); meco=ev(d,'meco'); seco=ev(d,'seco'); apo=ev(d,'apogee')
    desc='%s webcast-read launch telemetry from public webcast overlays. Max Q %d kPa. Replay in 3D globe or chase mode.'%(esc(m['title']), int(hu(hu(mq['value'],1))))
    page=re.sub(r'(<meta name="description" content=")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    page=re.sub(r'(<meta property="og:description" content=")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    page=re.sub(r'(\n  "description": ")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    disp=m['launch_utc_display']+(' (minute precision)' if m.get('launch_utc_precision')=='minute' else '')
    sub='\n      %s | Launch time: %s | Independent open-telemetry project, not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.\n    '%(esc(m['site']['name']), disp)
    hs=page.index('<p class="sub">', page.index('<h1>'))+len('<p class="sub">')
    he=page.index('</p>', hs)
    page=page[:hs]+sub+page[he:]
    u=lambda e: e.get('time_uncertainty_s')
    tiles=[
      ('Max Q (Derived)','%d kPa'%int(hu(hu(mq['value'],1))),'Standard atmosphere, no wind | %s (+/-%d s)'%(clock(mq['t']), u(mq) or 1)),
      ('Booster MECO','%s km/h'%'{:,}'.format(int(hu(meco['value']))),'Detected %s (+/-%d s)'%(clock(meco['t']), u(meco))),
      ('Upper Stage SECO','%s km/h'%'{:,}'.format(int(hu(seco['value']))),'Detected %s (+/-%d s)'%(clock(seco['t']), u(seco))),
    ]
    if apo.get('bound'):
        tiles.append(('Last Altitude Read','&gt;= %d km'%int(hu(apo['value'])),'Lower bound at %s; webcast telemetry ends during climb'%clock(apo['t'])))
    else:
        tiles.append(('Peak Altitude Read','%d km'%int(hu(apo['value'])),'At %s'%clock(apo['t'])))
    grid='\n'+''.join('    <div class="stat">\n      <div class="lbl">%s</div><div class="val">%s</div><div class="note">%s</div>\n    </div>\n'%t for t in tiles)+'  '
    gs=page.index('<section class="stat-grid"'); gs=page.index('>',gs)+1; ge=page.index('</section>',gs)
    page=page[:gs]+grid+page[ge:]
    rows=[]
    rows.append('<tr><td>Liftoff</td><td>T+00:00:00 (+/-1 s)</td><td>0 km/h</td><td>%s</td><td>Mission clock zero from webcast timebase fit</td></tr>'%DET)
    rows.append('<tr><td>Max Q</td><td>%s (+/-%d s)</td><td>%d kPa (standard atmosphere, no wind)</td><td>%s</td><td>Peak USSA76 dynamic pressure from read speed and altitude (%s kPa); derived, not a webcast callout</td></tr>'%(clock(mq['t']), u(mq) or 1, int(hu(hu(mq['value'],1))), DER, '%.1f'%hu(mq['value'],1)))
    rows.append('<tr><td>Booster MECO</td><td>%s (+/-%d s)</td><td>%s km/h</td><td>%s</td><td>Booster main engine cutoff from proper-G transition</td></tr>'%(clock(meco['t']), u(meco), '{:,}'.format(int(hu(meco['value']))), DET))
    rows.append('<tr><td>Upper Stage SECO</td><td>%s (+/-%d s)</td><td>%s km/h</td><td>%s</td><td>Upper stage engine cutoff from proper-G transition</td></tr>'%(clock(seco['t']), u(seco), '{:,}'.format(int(hu(seco['value']))), DET))
    if apo.get('bound'):
        rows.append('<tr><td>Last Altitude Read</td><td>&gt;= %s (+/-1 s)</td><td>&gt;= %d km</td><td>%s</td><td>Still climbing at end of webcast telemetry; true apogee is higher; time from the 1 Hz overlay samples (+/-1 s)</td></tr>'%(clock(apo['t']), int(hu(apo['value'])), page_tpl.BND))
    else:
        rows.append('<tr><td>Peak Altitude Read</td><td>%s (+/-1 s)</td><td>%d km</td><td>%s</td><td>Peak altitude observed in webcast telemetry; time from the 1 Hz overlay samples (+/-1 s)</td></tr>'%(clock(apo['t']), int(hu(apo['value'])), DET))
    ts=page.index('<h2>Mission Events</h2>'); ta=page.index('<tbody>',ts)+len('<tbody>'); tb=page.index('</tbody>',ta)
    page=page[:ta]+'\n        '+'\n        '.join(rows)+'\n      '+page[tb:]
    page=re.sub(r'(\n  year = \{)\d{4}(\})', lambda x:x.group(1)+m['launch_utc'][:4]+x.group(2), page)
    src=json.load(open(S+'data/sources.json'))['flights'][slug]
    chan=src['channel'] + (' (official webcast)' if src.get('official') else '')
    # source proof section: pending, no verify manifest
    a=page.index('<h2>Source Proof</h2>')
    b=page.index('<h2>Provenance &amp; Verification</h2>')
    page=page[:a]+'<h2>Source Proof</h2>\n  <p class="sub">Automated webcast HUD proof stills for this flight are pending; telemetry was extracted by template-matching OCR from the public webcast stream (channel: <strong>%s</strong>). Open <a href="/?flight=%s&amp;proof=1&amp;split=1">Proof Mode</a> to compare against a local video file.</p>\n\n  '%(esc(chan), slug)+page[b:]
    page=page.replace(', <a href="/verify/%s.json">verify/%s.json</a>'%(slug, slug), '')
    page=re.sub(r'channel: [^)<]*\)', 'channel: %s)'%esc(chan), page)
    page=re.sub(r'video ID <code>[^<]*</code>', 'video ID <code>%s</code>'%src['video_id'], page)
    assert 'Source-Proofed' not in page and 'verify/'+slug not in page and 'Falcon 9' not in page and 'rl_electron_n101' not in page
    assert 'badge electron' in page
    open(S+'flights/'+slug+'/index.html','w',encoding='utf-8').write(page)
    print(slug, 'page ok', m['site']['name'])
