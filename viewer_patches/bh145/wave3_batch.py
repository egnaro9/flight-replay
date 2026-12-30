#!/usr/bin/env python3
"""Wave 3 batch extraction for Flight Replay (free local script, run detached with nohup). Never deploys.

usage: wave3_batch.py BATCH_NAME SLUG [SLUG ...]

For each slug in wave3_manifest.json:
  download the credited source (same yt-dlp options, cookies-by-path, backoff and bot-check stop as
  new_launches/pipeline.py; X broadcasts as pipeline.download_x), extract with the unchanged family extractor
  (flightreplay extract --family falcon for Falcon 9), run insights, delete the video, then run the unchanged
  Falcon audit (audit_bh128.py audit_out_sl131 copy + strict_bh128.py, under the bwrap overlay used by pipeline.py)
  and the pipeline CSV gate. Extraction must exit 0 (clean); review runs are held, as in Wave 2 staging.
  Flights passing every gate are copied to new_launches/ready_queue/<slug>/ and added to ready_queue/manifest.json
  and READY.md under an exclusive lock.
Outputs: wave3_runs/<BATCH_NAME>/status.json, wave3_runs/<BATCH_NAME>/<slug>/, wave3_runs/<BATCH_NAME>/logs/.
"""
import datetime as dt, fcntl, glob, json, os, shutil, subprocess, sys, time

ARCH = '/workspace/flight-replay-archive'
W3 = ARCH + '/wave3_runs'
NL = ARCH + '/new_launches'
QUEUE = NL + '/ready_queue'
LIVE = '/workspace/bh144-work/stage_site'
TMP = '/tmp/fr_wave3'
sys.path.insert(0, NL)
import pipeline as P  # reuse download, audit and CSV gate unchanged

batch = sys.argv[1]
slugs = sys.argv[2:]
BD = os.path.join(W3, batch)
os.makedirs(os.path.join(BD, 'logs'), exist_ok=True)
os.makedirs(TMP, exist_ok=True)
P.TMP = TMP  # downloads for this batch go to /tmp/fr_wave3
STATUS = os.path.join(BD, 'status.json')

def now(): return dt.datetime.now().astimezone().isoformat(timespec='seconds')
def log(m): print(f'[{now()}] {m}', flush=True)
def lj(p, d):
    try: return json.load(open(p))
    except Exception: return d
def sj(p, o):
    tmp = p + '.tmp'
    json.dump(o, open(tmp, 'w'), indent=1, ensure_ascii=False)
    os.replace(tmp, p)

man = lj(ARCH + '/wave3_manifest.json', None)
by_slug = {e['slug']: e for e in man['flights']}
st = lj(STATUS, {'batch': batch, 'started': now(), 'pid': os.getpid(), 'flights': {}})
st['pid'] = os.getpid()

def free_gb():
    s = os.statvfs('/workspace'); return s.f_bavail * s.f_frsize / 1e9

def entry_for(e):
    keys = ('slug', 'title', 'family', 'extractor', 'site', 'site_info', 'azimuth', 'azimuth_note', 'url', 'video_id',
            'source_channel', 'source_title', 'launch_utc', 'll_mission', 'll2_id', 'orbit', 'launch_status')
    out = {k: e.get(k) for k in keys}
    out['wave'] = 'wave3'
    out['verified'] = True
    out['verification'] = e.get('verification')
    out['source_platform'] = e.get('source_platform', 'youtube')
    if (e.get('gcat') or {}).get('tag'): out['gcat_tag'] = e['gcat']['tag']
    return out

def add_to_queue(e, run_dir, gates, audit, csvg):
    lockp = os.path.join(W3, '.ready_queue.lock')
    with open(lockp, 'w') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        slug = e['slug']
        qd = os.path.join(QUEUE, slug)
        os.makedirs(qd, exist_ok=True)
        for f in ('telemetry.json', 'insights.json', 'entry.json'):
            shutil.copy2(os.path.join(run_dir, f), os.path.join(qd, f))
        # csv gate wrote telemetry.csv into ready_queue/<slug>/ already
        live = {x['name'] for x in json.load(open(LIVE + '/data/index.json'))}
        assert slug not in live, 'already live'
        mp = os.path.join(QUEUE, 'manifest.json')
        shutil.copy2(mp, os.path.join(BD, 'ready_queue_manifest.before_wave3.json')) if not os.path.exists(os.path.join(BD, 'ready_queue_manifest.before_wave3.json')) else None
        m = json.load(open(mp))
        m['ready'] = [r for r in m.get('ready', []) if r['slug'] != slug]
        src = {'video_id': e['video_id'], 'channel': e['source_channel'], 'video_title': e['source_title'],
               'official': e['source_channel'] in ('SpaceX', 'Rocket Lab', 'Blue Origin'),
               'platform': e.get('source_platform', 'youtube'), 'url': e['url']}
        m['ready'].append({'slug': slug, 'kind': e['kind'], 'title': e['title'], 'll2_id': e['ll2_id'], 'launch_utc': e['launch_utc'],
                           'gcat': e['gcat'], 'site_info': e.get('site_info'), 'source': src, 'run_dir': qd, 'gates': gates,
                           'audit': audit.get('strict') or audit.get('result'), 'csv_gate': csvg, 'wave': 'wave3', 'batch': batch,
                           'added_by': 'wave3_runs/wave3_batch.py'})
        m['wave3_note'] = ('Wave 3 flights are appended by wave3_runs/wave3_batch.py. new_launches/pipeline.py rebuilds this manifest '
                           'from its own state and would drop them; re-append from wave3_runs/ready_wave3.json if that happens.')
        sj(mp, m)
        rw = lj(os.path.join(W3, 'ready_wave3.json'), {'ready': []})
        rw['ready'] = [r for r in rw['ready'] if r['slug'] != slug] + [r for r in m['ready'] if r['slug'] == slug]
        rw['updated'] = now()
        sj(os.path.join(W3, 'ready_wave3.json'), rw)
        rp = os.path.join(QUEUE, 'READY.md')
        if not os.path.exists(os.path.join(BD, 'READY.before_wave3.md')):
            shutil.copy2(rp, os.path.join(BD, 'READY.before_wave3.md'))
        txt = open(rp).read()
        marker = '## Wave 3 ready'
        base = txt.split('\n' + marker)[0].rstrip('\n')
        lines = [base, '', marker, '', f"Updated {now()} (ET) by wave3_runs/wave3_batch.py. Nothing deployed.", '']
        for r in sorted(rw['ready'], key=lambda r: r['launch_utc']):
            lines.append(f"- {r['slug']}: {r['title']}; source {r['source']['channel']} {r['source']['video_id']}; GCAT {r['gcat'].get('tag')}; LL2 {r['ll2_id']}; batch {r['batch']}")
        lines += ['', 'Note: the daily new-launch pipeline rewrites READY.md and manifest.json from its own state; if the Wave 3 section disappears, re-append from wave3_runs/ready_wave3.json.', '']
        open(rp, 'w').write('\n'.join(lines))

yt_blocked = False
for slug in slugs:
    e = by_slug[slug]
    rec = st['flights'].setdefault(slug, {})
    if rec.get('result') in ('ready', 'held'):
        log(f'{slug}: already {rec["result"]}, skip'); continue
    run_dir = os.path.join(BD, slug)
    os.makedirs(run_dir, exist_ok=True)
    logpath = os.path.join(BD, 'logs', slug + '.log')
    if free_gb() < 5:
        rec.update(result='stopped', reason=f'disk free {free_gb():.1f} GB < 5 GB'); sj(STATUS, st); log(f'{slug}: low disk, stopping'); break
    video = None
    try:
        if e.get('source_platform') == 'x':
            log(f'{slug}: downloading X broadcast {e["url"]}')
            video = P.download_x(slug, e['url'], logpath)
            note = '' if video else 'X broadcast download failed'
        else:
            if yt_blocked or P.yt_cooldown_left() > 0:
                rec.update(result='blocked_youtube', reason='YouTube bot-check cooldown active; not retried'); sj(STATUS, st)
                log(f'{slug}: youtube cooldown, skipped'); continue
            log(f'{slug}: downloading {e["url"]} ({e["source_channel"]})')
            video, note = P.download(slug, e['url'], logpath)
            if not video and note.startswith('youtube_bot_check'):
                yt_blocked = True
        if not video:
            rec.update(result='download_failed', reason=note or 'download failed'); sj(STATUS, st); log(f'{slug}: download failed {note}')
            if yt_blocked: log('YouTube bot check; stopping batch (no bypass)'); break
            continue
        rec['video_bytes'] = os.path.getsize(video)
        ent = entry_for(e)
        ep = os.path.join(run_dir, 'entry.json')
        sj(ep, ent)
        t0 = time.time()
        rc = P.run_logged(P.extract_cmd(ent, video, run_dir, ep), logpath, 5 * 3600)
        rec['extract_exit'] = rc
        rec['extract_s'] = round(time.time() - t0, 1)
        if os.path.exists(os.path.join(run_dir, 'telemetry.json')):
            rec['insights_exit'] = P.run_logged([P.FR, 'insights', run_dir], logpath, 1800)
    finally:
        P.cleanup(slug)
        rec['video_deleted'] = P.find_video(slug) is None
    if rec.get('extract_exit') not in (0, 3) or not os.path.exists(os.path.join(run_dir, 'telemetry.json')):
        rec.update(result='extract_failed', reason=f"extract exit {rec.get('extract_exit')}"); sj(STATUS, st)
        log(f'{slug}: extract failed rc={rec.get("extract_exit")}'); continue
    status = 'clean' if rec['extract_exit'] == 0 else 'review'
    a = P.audit_falcon(slug, run_dir, status, LIVE, os.path.join(TMP, 'audit'))
    c = P.csv_gate(slug, run_dir, os.path.join(TMP, 'audit'))
    gates = {'family_audit_pass': bool(a['pass']), 'csv_gate_pass': bool(c['pass']),
             'gcat_listed': (e.get('gcat') or {}).get('status') == 'listed',
             'source_credited': bool(e.get('source_credited')), 'extract_clean': rec['extract_exit'] == 0}
    reasons = []
    if not gates['family_audit_pass']:
        reasons.append('family audit failed: ' + json.dumps(a.get('structural_issues') or (a.get('strict') or {}).get('fail'))[:300])
    if not gates['csv_gate_pass']: reasons.append('CSV gate failed: ' + ', '.join(c.get('problems') or []))
    if not gates['gcat_listed']: reasons.append('GCAT match not unique/listed')
    if not gates['source_credited']: reasons.append('source not credited')
    if not gates['extract_clean']: reasons.append(f"extraction ended in review (exit {rec['extract_exit']}), held as in Wave 2")
    rec.update(gates=gates, audit_strict=a.get('strict'), structural_issues=a.get('structural_issues'), csv_gate=c,
               result='ready' if all(gates.values()) else 'held', reasons=reasons, finished=now())
    sj(os.path.join(run_dir, 'audit.json'), {'audit': a, 'csv_gate': c, 'gates': gates})
    if rec['result'] == 'ready':
        add_to_queue(e, run_dir, gates, a, c)
    sj(STATUS, st)
    log(f"{slug}: extract exit {rec['extract_exit']} -> {rec['result']} {reasons}")
    time.sleep(10)
st['finished'] = now()
sj(STATUS, st)
log('batch done: ' + json.dumps({s: r.get('result') for s, r in st['flights'].items()}))
