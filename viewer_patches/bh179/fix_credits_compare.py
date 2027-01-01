#!/usr/bin/env python3
"""Correct source credits on new Falcon pages and make New Glenn comparable."""
import hashlib, html, json, os, re
W = '/workspace/bh141-work/'
S = W + 'stage_site/'
added = json.load(open(W + 'added.json'))
sources = json.load(open(S + 'data/sources.json'))['flights']

for slug in added:
    if not slug.startswith('f9-'):
        continue
    p = S + 'flights/' + slug + '/index.html'
    h = open(p, encoding='utf-8').read()
    src = sources[slug]
    chan = html.escape(src['channel']) + (' (official webcast)' if src.get('official') else ' (re-stream of SpaceX webcast)')
    h, n1 = re.subn(r'(public webcast stream \(channel: <strong>)[^<]*(</strong>)', lambda m: m.group(1) + chan + m.group(2), h)
    if n1 == 0:
        # Newer report templates contain verified Source Proof from the template flight.
        # New flights have no proof record until they pass the separate proof checks.
        aa = h.index('<h2>Source Proof</h2>')
        bb = h.index('<h2>Provenance &amp; Verification</h2>')
        assert aa < bb, slug
        assert not os.path.exists(S + 'verify/' + slug + '.json'), slug
        vid = html.escape(src['video_id'])
        section = ('<h2>Source Proof</h2>\n  <p class="sub">Automated webcast HUD proof stills for this flight are pending; '
                   'telemetry was extracted by OCR from the public webcast stream (channel: <strong>%s</strong>, source ID <code>%s</code>). '
                   'Open <a href="/?flight=%s&amp;proof=1&amp;split=1">Proof Mode</a> to compare against a local video file.</p>\n\n  ') % (chan, vid, slug)
        h = h[:aa] + section + h[bb:]
        n1 = 1
    h, n2 = re.subn(r'(video ID <code>[^<]*</code> \(channel: )[^<]*?(?=\), <a href="/data/)', lambda m: m.group(1) + chan, h)
    assert n1 == 1 and n2 == 1, (slug, n1, n2)

    # Recompute report-specific wind sensitivity instead of retaining the template's values.
    import ast
    r8path='/workspace/flight-replay-archive/critic_r8_fix/apply_r8_fixes.py'
    tree=ast.parse(open(r8path,encoding='utf-8').read())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_flight_maxq_wind_sentence')
    ns={'re':re}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),r8path,'exec'),ns)
    data=json.load(open(S+'data/'+slug+'.json',encoding='utf-8'))
    wind=re.compile(r"a 5% density change (?:or 20 m/s wind shifts Max Q by roughly 2 kPa\.|shifts Max Q by 5%[^\n<]*\.)")
    sentence=ns['_flight_maxq_wind_sentence'](data,h)
    h,nw=wind.subn(lambda m: sentence,h,count=1)
    assert nw==1,(slug,'wind sensitivity sentence',nw)
    assert html.escape(src['channel']) in h
    open(p, 'w', encoding='utf-8').write(h)
    print('corrected source credit', slug, chan)

if 'bo_newglenn_ng1' in added:
    slug = 'bo_newglenn_ng1'
    raw = open(S + 'data/' + slug + '.json', 'rb').read()
    d = json.loads(raw)
    p = S + 'data/' + slug + '.insights.json'
    ins = json.load(open(p))
    events = []
    for e in d['events']:
        k = e['key']
        tag = 'lower bound' if e.get('bound') == 'lower' else 'exact'
        events.append({
            'basis': e.get('method'), 'key': k, 'label': e.get('label'), 'reason': None,
            'source': 'telemetry.json events', 't': e.get('t'), 'tag': tag,
            'value': e.get('value'), 'vehicle': e.get('vehicle'),
            'uncertainty_s': e.get('time_uncertainty_s') or 1,
            'past': {'dropped': [], 'median_t': None, 'n': 0, 'names': [],
                     'note': 'family newglenn has no baseline', 'offset_s': None,
                     'source': 'data/' + slug + '.json', 'status': 'no baseline',
                     'threshold': None, 'times': [], 'unchecked': []},
        })
    ins.update({'baseline_size': 0, 'events': events, 'telemetry_sha256': hashlib.sha256(raw).hexdigest()})
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(ins, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print('wrote NG-1 insights events', len(events))

    # Legacy insight files (existing NG-2 and one Electron flight) store events as {}.
    # Fall back to the events recorded in that flight's own telemetry file.
    p = S + 'compare/index.html'
    h = open(p, encoding='utf-8').read()
    marker = 'bh141: legacy insights fallback'
    if marker not in h:
        old = "      var f = { name: name, title: (res[0].meta && res[0].meta.title) || entry.title || name, tel: res[0], ins: res[1] };"
        assert h.count(old) == 1
        new = """      // bh141: legacy insights fallback
      var insights = res[1] || {};
      if (!Array.isArray(insights.events)) {
        insights.events = (Array.isArray(res[0].events) ? res[0].events : []).map(function (e) {
          var copy = Object.assign({}, e);
          copy.tag = e.bound === 'lower' ? 'lower bound' : (e.bound != null ? 'withheld' : 'exact');
          if (e.time_uncertainty_s != null) copy.uncertainty_s = e.time_uncertainty_s;
          return copy;
        });
      }
      var f = { name: name, title: (res[0].meta && res[0].meta.title) || entry.title || name, tel: res[0], ins: insights };"""
        h = h.replace(old, new)
        open(p, 'w', encoding='utf-8').write(h)
    print('compare fallback present')

# Keep the 404 page's catalog report count consistent with the published reports.
p = S + '404.html'
h = open(p, encoding='utf-8').read()
count = len(json.load(open(S + 'api/flights.json'))['flights'])
h, n = re.subn(r'Browse Launch Catalog \(\d+ Reports\)', 'Browse Launch Catalog (%d Reports)' % count, h)
assert n == 1, n
open(p, 'w', encoding='utf-8').write(h)
print('404 catalog reports', count)
