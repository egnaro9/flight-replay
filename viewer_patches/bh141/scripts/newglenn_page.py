#!/workspace/flight-replay/venv/bin/python3
import json, re, sys
sys.path.insert(0, '/workspace/bh128-work')
from page_tpl import DET, DER, clock, half_up, esc
S='/workspace/bh141-work/stage_site/'
slug='bo_newglenn_ng1'
d=json.load(open(S+'data/'+slug+'.json')); m=d['meta']
td=json.load(open(S+'data/bo_newglenn_ng2.json'))['meta']
page=open(S+'flights/bo_newglenn_ng2/index.html',encoding='utf-8').read()
page=page.replace('bo_newglenn_ng2',slug)
page=page.replace(esc(td['title']),esc(m['title'])).replace(td['title'],m['title'])
page=page.replace('<span class="badge tag-exact">Source-Proofed (34/36)</span>','')
page=page.replace('Launch time: 2025-11-13 20:55 UTC','Launch time: '+m['launch_utc_display'])
E={e['key']:e for e in d['events']}
kmh=lambda x: '{:,}'.format(int(half_up(x)))+' km/h'
tm=lambda e: '%s (+/-%d s)'%(clock(e['t']),e.get('time_uncertainty_s') or 1)
best=None
for vn,v in d['vehicles'].items():
 for i,a in enumerate(v['alt_km']):
  if a is not None and v['alt_status'][i]=='read' and (best is None or a>best[0]):
   best=(a,v['t'][i],vn)
mq,meco,seco,sep=E['max_q'],E['meco'],E['seco'],E['stage_sep']
mqval='%d kPa'%int(half_up(half_up(mq['value'],1)))
tiles=[
 ('Max Q (Derived)',mqval,'Standard atmosphere, no wind | '+tm(mq)),
 ('Booster MECO',kmh(meco['value']),'Detected '+tm(meco)),
 ('Upper Stage SECO',kmh(seco['value']),'Detected '+tm(seco)),
 ('Peak Altitude Read','%.1f km'%best[0],'At '+clock(best[1]))]
NL=chr(10)
grid=NL+''.join('    <div class="stat">'+NL+'      <div class="lbl">%s</div><div class="val">%s</div><div class="note">%s</div>'%t+NL+'    </div>'+NL for t in tiles)+'  '
gs=page.index('<section class="stat-grid"'); gs=page.index('>',gs)+1; ge=page.index('</section>',gs)
page=page[:gs]+grid+page[ge:]
rows=[
 ('Liftoff','T+00:00:00 (+/-1 s)','0 km/h',DET,'Mission clock zero from webcast timebase fit'),
 ('Max Q',tm(mq),mqval+' (standard atmosphere, no wind)',DER,'Peak USSA76 dynamic pressure from read speed and altitude (%.1f kPa in CSV)'%d['vehicles']['stage1']['q_kpa'][int(mq['t'])]),
 ('Booster MECO',tm(meco),kmh(meco['value']),DET,'Booster main engine cutoff from proper-G transition'),
 ('Stage separation', '<unc>', '', '', ''),
]
rows=rows[:-1]
rows += [
 ('Stage separation / GS2 telemetry active',clock(sep['t'])+' (+/-1 s)',kmh(sep['value']),DET,'GS2 telemetry activation on webcast bar'),
 ('Booster Apogee',tm(E['apogee']),'%.1f km'%E['apogee']['value'],DET,'Booster maximum altitude'),
 ('Peak Altitude Read',clock(best[1])+' (+/-1 s)','%.1f km'%best[0],DET,'Peak altitude observed in webcast telemetry; time from the 1 Hz overlay samples (+/-1 s)'),
 ('Upper Stage SECO',tm(seco),kmh(seco['value']),DET,'Upper stage engine cutoff from proper-G transition'),
]
ts=page.index('<h2>Mission Events</h2>'); ta=page.index('<tbody>',ts)+len('<tbody>'); tb=page.index('</tbody>',ta)
body=NL+NL.join('        <tr>'+''.join('<td>'+x+'</td>' for x in r)+'</tr>' for r in rows)+NL+'      '
page=page[:ta]+body+page[tb:]
s1=d['vehicles']['stage1']['t'][-1]; s2=d['vehicles']['stage2']['t'][-1]
coverage=('<h2>Telemetry Coverage</h2>'+NL+
 '<p class="sub">Booster telemetry ends at %s, when the booster overlay froze before the booster was lost during recovery. No booster landing occurred. '%clock(s1)+
 'Upper stage telemetry ends at %s, after SECO, because the webcast overlay no longer supplied new readings.</p>'%clock(s2)+NL+NL+'  ')
page=page.replace('<h2>Download telemetry (CSV)</h2>',coverage+'<h2>Download telemetry (CSV)</h2>',1)
src=json.load(open(S+'data/sources.json'))['flights'][slug]
chan=src['channel']+(' (official webcast)' if src.get('official') else '')
a=page.index('<h2>Source Proof</h2>'); b=page.index('<h2>Provenance &amp; Verification</h2>')
page=page[:a]+'<h2>Source Proof</h2>'+NL+'  <p class="sub">Automated webcast HUD proof stills for this flight are pending; telemetry was extracted by OCR from the public webcast <a href="https://www.youtube.com/watch?v=%s">%s</a> (channel: <strong>%s</strong>). Open <a href="/?flight=%s&amp;proof=1&amp;split=1">Proof Mode</a> to compare against a local video file.</p>'%(src['video_id'],esc(src['video_title']),esc(chan),slug)+NL+NL+'  '+page[b:]
page=page.replace(', <a href="/verify/%s.json">verify/%s.json</a>'%(slug,slug),'')
page=page.replace('ecfxcTEl-1I',src['video_id'])
desc='%s webcast-read launch telemetry from public webcast overlays. Max Q %s. Replay in 3D globe or chase mode.'%(esc(m['title']),mqval)
page=page.replace('Max Q 28 kPa. Replay in 3D globe or chase mode.','Max Q %s. Replay in 3D globe or chase mode.'%mqval)
for bad in ['NG-2','NG2','ESCAPADE','ecfxcTEl','Nov 13','34 of 36','Source-Proofed','2025-11-13']:
 assert bad not in page, bad
open(S+'flights/'+slug+'/index.html','w',encoding='utf-8').write(page)
print('Page ok (New Glenn):',slug)
