"""BH-110: video_t_s column for Flight Replay 1-Hz CSV exports.

video_t_s is the source webcast video timestamp (seconds) that Proof Mode seeks to for a
mission time t, with the fine-tune offset at its default of 0:

  offset(t) = Proof manifest timebase_segments rule, when verify/<flight>.json has one
              (last segment whose mt0 <= t, else the first segment offset)
            = Proof manifest t0_video_s, when a manifest exists without segments
            = meta.timebase.segments rule on the flight JSON (same last-mt0 rule)
            = meta.clock_offset_s, when segments are absent
  video_t_s = t + offset(t)

Blank when the flight is a NASA flight-report flight with no webcast video, when the
flight is a local CSV replay, or when no offset is known.
"""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
from typing import Any

COL = "video_t_s"


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _seg_offset(segs: list[dict[str, Any]], t: float) -> float | None:
    """Same rule as segOffsetForReplay in proof.js."""
    good = [s for s in segs if isinstance(s, dict) and _num(s.get("offset")) is not None]
    if not good:
        return None
    for s in reversed(good):
        mt0 = _num(s.get("mt0"))
        if mt0 is not None and t >= mt0:
            return _num(s.get("offset"))
    return _num(good[0].get("offset"))


def has_webcast(meta: dict[str, Any], manifest: dict[str, Any] | None) -> bool:
    if manifest and manifest.get("youtube_video_id"):
        return True
    src = str(meta.get("source_url") or "")
    return "youtube.com" in src or "youtu.be" in src


def video_offset(meta: dict[str, Any], manifest: dict[str, Any] | None, t: float) -> float | None:
    if meta.get("isLocalCsv"):
        return None
    if meta.get("data_source_type") == "nasa_flight_report" and not has_webcast(meta, manifest):
        return None
    if manifest:
        segs = manifest.get("timebase_segments")
        if isinstance(segs, list) and segs:
            off = _seg_offset(segs, t)
            if off is not None:
                return off
        t0 = _num(manifest.get("t0_video_s"))
        if t0 is not None:
            return t0
    tb = meta.get("timebase")
    segs = tb.get("segments") if isinstance(tb, dict) else None
    if isinstance(segs, list) and segs:
        off = _seg_offset(segs, t)
        if off is not None:
            return off
    return _num(meta.get("clock_offset_s"))


def fmt(v: float | None) -> str:
    if v is None:
        return ""
    r = round(v, 3)
    if abs(r - round(r)) < 1e-9:
        return str(int(round(r)))
    return ("%.3f" % r).rstrip("0").rstrip(".")


def video_t_s(meta: dict[str, Any], manifest: dict[str, Any] | None, t: Any) -> str:
    tv = _num(t)
    if tv is None:
        return ""
    off = video_offset(meta, manifest, tv)
    if off is None:
        return ""
    return fmt(tv + off)


def load_manifest(site: Path, flight_id: str) -> dict[str, Any] | None:
    p = site / "verify" / f"{flight_id}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def add_column(csv_text: str, tel: dict[str, Any], manifest: dict[str, Any] | None) -> str:
    """Append video_t_s as the last column. Idempotent: an existing video_t_s column is recomputed."""
    rows = list(csv.reader(io.StringIO(csv_text)))
    if not rows:
        return csv_text
    header = rows[0]
    tcol = None
    for name in ("t_s", "t"):
        if name in header:
            tcol = header.index(name)
            break
    if tcol is None:
        raise ValueError("no t_s or t column")
    if COL in header:
        k = header.index(COL)
        rows = [r[:k] + r[k + 1:] for r in rows]
        header = rows[0]
    meta = tel.get("meta") or {}
    nl = "\r\n" if "\r\n" in csv_text else "\n"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator=nl)
    w.writerow(header + [COL])
    for r in rows[1:]:
        if not r:
            continue
        w.writerow(r + [video_t_s(meta, manifest, r[tcol])])
    return buf.getvalue()
