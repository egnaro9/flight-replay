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
    h, n2 = re.subn(r'(video ID <code>[^<]*</code> \(channel: )[^<]*?(?=\), <a href="/data/)', lambda m: m.group(1) + chan, h)
    assert n1 == 1 and n2 == 1, (slug, n1, n2)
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
