import json,re,html,math,csv,io
S='/workspace/bh128-work/live_base/site/'
def half_up(x,d=0):
    f=10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f,x)
def clock(t):
    t=int(round(t)); return 'T+%02d:%02d:%02d'%(t//3600,(t%3600)//60,t%60)
def esc(s): return html.escape(str(s),quote=False)
DET='<span class="badge tag-exact" title="Mission milestone detected automatically from clean telemetry." data-def="Mission milestone detected automatically from clean telemetry.">DETECTED</span>'
DER='<span class="badge tag-withheld" title="Computed from read speed and altitude using USSA76 standard atmosphere (no wind)." data-def="Computed from read speed and altitude using USSA76 standard atmosphere (no wind).">DERIVED</span>'
BND='<span class="badge tag-bound" title="Largest or earliest value observed in readable telemetry; true peak or cutoff may lie in a gap or after data ends." data-def="Largest or earliest value observed in readable telemetry; true peak or cutoff may lie in a gap or after data ends.">&gt;= LOWER BOUND</span>'
def ev(d,key,veh=None):
    for e in d.get('events') or []:
        if e.get('key')==key and (veh is None or e.get('vehicle')==veh): return e
    return None
def csv_q(slug,t):
    rows=list(csv.DictReader(open(S+'flights/'+slug+'/telemetry.csv')))
    for r in rows:
        if r['stage']=='stage1' and int(float(r['t_s']))==int(round(t)): return r['q_kpa']
    return None
def build(slug, template_slug, withheld=False):
    d=json.load(open(S+'data/'+slug+'.json')); m=d['meta']
    tpl=open(S+'flights/'+template_slug+'/index.html').read()
    td=json.load(open(S+'data/'+template_slug+'.json'))['meta']
    title=m['title']
    page=tpl.replace(template_slug, slug).replace(template_slug.replace('-','_'), slug.replace('-','_'))
    page=page.replace(esc(td['title']), esc(title)).replace(td['title'], title)
    # description
    mq=ev(d,'max_q')
    if withheld:
        desc='%s webcast-read launch telemetry from public webcast overlays. Max Q Withheld. Replay in 3D globe or chase mode.'%(esc(title))
    else:
        desc='%s webcast-read launch telemetry from public webcast overlays. Max Q %d kPa. Replay in 3D globe or chase mode.'%(esc(title), int(half_up(half_up(mq['value'],1))))
    page=re.sub(r'(<meta name="description" content=")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    page=re.sub(r'(<meta property="og:description" content=")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    page=re.sub(r'(\n  "description": ")[^"]*(")', lambda x:x.group(1)+desc+x.group(2), page)
    # hero sub
    disp=m['launch_utc_display']+(' (minute precision)' if m.get('launch_utc_precision')=='minute' else '')
    sub='\n      %s | Launch time: %s | Independent open-telemetry project, not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.\n    '%(esc(m['site']['name']), disp)
    hs=page.index('<p class="sub">', page.index('<h1>'))+len('<p class="sub">')
    he=page.index('</p>', hs)
    page=page[:hs]+sub+page[he:]
    # tiles and rows
    u=lambda e: e.get('time_uncertainty_s')
    meco=ev(d,'meco','stage1')
    s2apo=ev(d,'apogee','stage2'); s1apo=ev(d,'apogee','stage1')
    apo = s2apo if s2apo else s1apo
    tiles=[]
    if withheld:
        tiles.append(('Max Q (Derived)','Withheld','Withheld due to altitude overlay gap across Max Q window'))
    else:
        tiles.append(('Max Q (Derived)','%d kPa'%int(half_up(half_up(mq['value'],1))),'Standard atmosphere, no wind | %s (+/-%d s)'%(clock(mq['t']),u(mq))))
    if meco and not meco.get('bound'):
        tiles.append(('Booster MECO','%s km/h'%'{:,}'.format(int(half_up(meco['value']))),'Detected %s (+/-%d s)'%(clock(meco['t']),u(meco))))
    else:
        tiles.append(('Booster MECO','--','Not reported'))
    tiles.append(('Upper Stage SECO','--','Not reported in webcast span'))
    if apo.get('bound'):
        tiles.append(('Last Altitude Read','&gt;= %d km'%int(half_up(apo['value'])),'Lower bound at %s; webcast telemetry ends during climb'%clock(apo['t'])))
    else:
        tiles.append(('Peak Altitude Read','%d km'%int(half_up(apo['value'])),'At %s'%clock(apo['t'])))
    grid='\n'+''.join('    <div class="stat">\n      <div class="lbl">%s</div><div class="val">%s</div><div class="note">%s</div>\n    </div>\n'%t for t in tiles)+'  '
    gs=page.index('<section class="stat-grid"'); gs=page.index('>',gs)+1; ge=page.index('</section>',gs)
    page=page[:gs]+grid+page[ge:]
    rows=[]
    det = DET
    bnd = BND
    rows.append('<tr><td>Liftoff</td><td>T+00:00:00 (+/-1 s)</td><td>0 km/h</td><td>%s</td><td>Mission clock zero from webcast timebase fit</td></tr>'%det)
    if withheld:
        rows.append('<tr><td>Max Q</td><td>--</td><td>Withheld</td><td><span class="badge tag-withheld" title="Omitted because telemetry coverage or quality around this moment did not meet the reporting rule." data-def="Omitted because telemetry coverage or quality around this moment did not meet the reporting rule.">WITHHELD</span></td><td>Withheld because altitude overlay has a modelled gap across the Max Q window</td></tr>')
    else:
      q=csv_q(slug,mq['t'])
      w=mq.get('window')
      note=("Peak USSA76 dynamic pressure from read speed and altitude (%s kPa in CSV); +/-%d s is the largest distance from the reported midpoint to an edge of this flight's own window where q stays within 1 percent of its peak (T+%d s to T+%d s); Falcon 9 derived Max Q runs 1.5 to 5.5 s later than callouts on exact window midpoints"%('%.1f'%half_up(mq['value'],1),u(mq),w[0],w[1]))
      rows.append('<tr><td>Max Q</td><td>%s (plateau +/-%d s; +1.5..5.5 s bias)</td><td>%d kPa (standard atmosphere, no wind)</td><td>%s</td><td>%s</td></tr>'%(clock(mq['t']),u(mq),int(half_up(half_up(mq['value'],1))),DER,note))
    if meco and not meco.get('bound'):
        rows.append('<tr><td>Booster MECO</td><td>%s (+/-%d s)</td><td>%s km/h</td><td>%s</td><td>Booster main engine cutoff from proper-G transition</td></tr>'%(clock(meco['t']),u(meco),'{:,}'.format(int(half_up(meco['value']))),DET))
    if apo.get('bound'):
        rows.append('<tr><td>Last Altitude Read</td><td>&gt;= %s (+/-1 s)</td><td>&gt;= %d km</td><td>%s</td><td>Still climbing at end of webcast telemetry; true apogee is higher; time from the 1 Hz overlay samples (+/-1 s)</td></tr>'%(clock(apo['t']),int(half_up(apo['value'])),bnd))
    else:
        rows.append('<tr><td>Peak Altitude Read</td><td>%s (+/-1 s)</td><td>%d km</td><td>%s</td><td>Peak altitude observed in webcast telemetry; time from the 1 Hz overlay samples (+/-1 s)</td></tr>'%(clock(apo['t']),int(half_up(apo['value'])),DET))
    ts=page.index('<h2>Mission Events</h2>'); ta=page.index('<tbody>',ts)+len('<tbody>'); tb=page.index('</tbody>',ta)
    page=page[:ta]+'\n        '+'\n        '.join(rows)+'\n      '+page[tb:]
    # bib year
    yr=m['launch_utc'][:4]
    page=re.sub(r'(\n  year = \{)\d{4}(\})', lambda x:x.group(1)+yr+x.group(2), page)
    src=json.load(open(S+'data/sources.json'))['flights']
    page=re.sub(r'video ID <code>[^<]*</code>', 'video ID <code>%s</code>'%src[slug]['video_id'], page)
    G='proper G in telemetry.csv is derived from speed and altitude; webcast overlay G samples (where displayed) are published in data/%s.json'%slug
    N='webcast overlays do not display a G channel'
    hasg=any(x is not None for v in d['vehicles'].values() for x in (v.get('g_overlay') or []))
    page=page.replace(N,G) if hasg else page.replace(G,N)
    return page

if __name__=='__main__':
    snap=json.load(open('/workspace/flight-replay-r3/viewer_patches/bh128/snapshot_clean.json'))
    import difflib
    ok=0; bad=[]
    for s in snap['clean_in_site']:
      try:
        tpl='f9-20250618-starlink-10-18' if s!='f9-20250618-starlink-10-18' else 'f9-20250727-starlink-17-2'
        p=build(s,tpl)
      except Exception as e:
        bad.append(s); print('ERR',s,repr(e)); continue
      live=open(S+'flights/'+s+'/index.html').read()
      if p==live: ok+=1
      else:
        bad.append(s)
        if len(bad)<=3:
            print('#### ',s)
            for l in list(difflib.unified_diff(live.splitlines(),p.splitlines(),lineterm='',n=0))[:30]: print(l[:300])
    print('pages reproduced',ok,'of',len(snap['clean_in_site']),'bad',len(bad))
