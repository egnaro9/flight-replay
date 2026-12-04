=== EDIT: viewer/hud.js ===
<<<<<<< OLD
    let ab = $('anomaly-badge');
    const nFlag = ((F.raw && F.raw.anomalies && F.raw.anomalies.flags) || []).length;
    if (!ab) {
      ab = document.createElement('span');
      ab.id = 'anomaly-badge';
      ab.className = 'badge anomaly';
      badge.insertAdjacentElement('afterend', ab);
    }
    ab.hidden = nFlag === 0;
    ab.textContent = nFlag ? ('ANOMALY' + (nFlag > 1 ? ' x' + nFlag : '')) : '';
=======
    let ab = $('anomaly-badge');
    const anB = (F.raw && F.raw.anomalies) || null;
    const bFlags = (anB && Array.isArray(anB.flags)) ? anB.flags : [];
    const bInc = (anB && Array.isArray(anB.incomplete)) ? anB.incomplete : [];
    const nFlag = bFlags.length;
    const nLow = bFlags.filter(f => f && f.confidence === 'low').length;
    if (!ab) {
      ab = document.createElement('span');
      ab.id = 'anomaly-badge';
      ab.className = 'badge anomaly';
      badge.insertAdjacentElement('afterend', ab);
    }
    if (!anB || anB.status === 'unavailable') {
      ab.hidden = false;
      ab.className = 'badge anomaly unavailable';
      ab.textContent = 'ANOMALY CHECK UNAVAILABLE';
      ab.title = 'The anomaly check did not run: ' +
        String((anB && anB.reason) || 'no anomaly result in this file') +
        '. This is not a clean result.';
    } else if (nFlag) {
      ab.hidden = false;
      ab.className = 'badge anomaly';
      ab.textContent = 'ANOMALY' + (nFlag > 1 ? ' x' + nFlag : '') +
        (nLow ? ' (' + nLow + ' LOW CONF)' : '');
      ab.title = nFlag + ' deviation(s) from the baseline flights' +
        (nLow ? ', ' + nLow + ' with a small baseline (low confidence)' : '') +
        (bInc.length ? '; ' + bInc.length + ' check(s) not assessed' : '') +
        '. See the info panel.';
    } else if (bInc.length) {
      ab.hidden = false;
      ab.className = 'badge anomaly partial';
      ab.textContent = 'NOT FULLY ASSESSED';
      ab.title = 'No flags, but ' + bInc.length +
        ' check(s) could not be assessed. See the info panel.';
    } else {
      ab.hidden = true;
      ab.className = 'badge anomaly';
      ab.textContent = '';
      ab.title = '';
    }
>>>>>>> NEW

=== EDIT: viewer/hud.js ===
<<<<<<< OLD
    const anom = F.anomalies || {};
    const aflags = Array.isArray(anom.flags) ? anom.flags : [];
    if (aflags.length) {
      h += '<h3>ANOMALIES</h3><p>Compared with other flights of the same family in the frozen baseline. Thresholds were set from those flights only.</p><ul>';
      for (const f of aflags) {
        if (f.kind === 'event') {
          h += '<li>' + esc(String(f.key || '')) + ' (' + esc(String(f.vehicle || '')) + ') at T+' +
            esc(String(f.t)) + ' s is ' + (f.deviation > 0 ? '+' : '') + esc(String(f.deviation)) +
            ' s from the baseline median ' + esc(String(f.baseline_median)) + ' s (threshold ' +
            esc(String(f.threshold)) + ' s; ' + esc((f.baseline_names || []).join(', ')) + ')</li>';
        } else {
          h += '<li>' + esc(String(f.vehicle || '')) + ' ' + esc(String(f.quantity || '')) +
            ' T+' + esc(String(f.t0)) + ' to T+' + esc(String(f.t1)) + ' s, max deviation ' +
            esc(String(f.max_abs_deviation)) + ' at T+' + esc(String(f.at_t)) + ' s</li>';
        }
      }
      h += '</ul>';
    }
=======
    const anom = F.anomalies || {status: 'unavailable'};
    const aflags = Array.isArray(anom.flags) ? anom.flags : [];
    const ainc = Array.isArray(anom.incomplete) ? anom.incomplete : [];
    const auninf = Array.isArray(anom.uninformative) ? anom.uninformative : [];
    h += '<h3>ANOMALIES</h3>';
    if (anom.status === 'unavailable') {
      h += '<p>Anomaly check unavailable: ' +
        esc(String(anom.reason || 'no anomaly result in this file')) + '</p>';
    } else {
      if (aflags.length) {
        h += '<p>Compared with other flights of the same family in the frozen baseline. Thresholds were set from those flights only.</p><ul>';
        for (const f of aflags) {
          let tail = '';
          if (f.confidence === 'low') {
            tail += ' [low confidence: n=' + esc(String(f.n)) + ' baseline flights]';
          }
          if (f.kind === 'event') {
            if (f.floor_bound) tail += ' [threshold at the 3 s floor]';
            h += '<li>' + esc(String(f.key || '')) + ' (' + esc(String(f.vehicle || '')) + ') at T+' +
              esc(String(f.t)) + ' s is ' + (f.deviation > 0 ? '+' : '') + esc(String(f.deviation)) +
              ' s from the baseline median ' + esc(String(f.baseline_median)) + ' s (threshold ' +
              esc(String(f.threshold)) + ' s; ' + esc((f.baseline_names || []).join(', ')) + ')' +
              tail + '</li>';
          } else {
            h += '<li>' + esc(String(f.vehicle || '')) + ' ' + esc(String(f.quantity || '')) +
              ' T+' + esc(String(f.t0)) + ' to T+' + esc(String(f.t1)) + ' s, max deviation ' +
              esc(String(f.max_abs_deviation)) + ' at T+' + esc(String(f.at_t)) + ' s' +
              tail + '</li>';
          }
        }
        h += '</ul>';
      } else {
        h += '<p>No flags against the frozen baseline.</p>';
      }
      if (ainc.length) {
        h += '<p>Not assessed (' + ainc.length + '):</p><ul>';
        for (const it of ainc.slice(0, 20)) {
          let when = '';
          if (it.t != null) {
            when = ' at T+' + esc(String(it.t)) + ' s';
          } else if (it.t0 != null && it.t1 != null) {
            when = ' T+' + esc(String(it.t0)) + ' to T+' + esc(String(it.t1)) + ' s';
          }
          h += '<li>' + esc(String(it.status || '')) + ' ' + esc(String(it.kind || '')) + ' ' +
            esc(String(it.key || it.quantity || '')) + ' ' + esc(String(it.vehicle || '')) +
            when + '</li>';
        }
        if (ainc.length > 20) {
          h += '<li>and ' + (ainc.length - 20) + ' more</li>';
        }
        h += '</ul>';
      }
      if (auninf.length) {
        h += '<p>Uninformative checks: ' + auninf.map(u =>
          esc(String(u.key || '')) + ' (' + esc(String(u.vehicle || '')) + ', n=' +
          esc(String(u.n)) + '): check cannot flag a realistic deviation (threshold ' +
          esc(String(u.threshold)) + ' s)').join('; ') + '</p>';
      }
    }
>>>>>>> NEW

=== EDIT: viewer/app.js ===
<<<<<<< OLD
    anomalies: raw.anomalies || {flags: [], incomplete: [], ok: true},
=======
    anomalies: raw.anomalies || {status: 'unavailable', flags: [], incomplete: [], ok: false},
>>>>>>> NEW

=== EDIT: viewer/style.css ===
<<<<<<< OLD
.badge.anomaly { background: #3a1d12; color: #ffd0b0; margin-left: 0.4em; }
=======
.badge.anomaly { background: #3a1d12; color: #ffd0b0; margin-left: 0.4em; }
.badge.anomaly.unavailable { background: #333; color: #ddd; border: 1px dashed #888; }
.badge.anomaly.partial { background: #2c2a12; color: #f0e6a0; }
>>>>>>> NEW