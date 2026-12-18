"""Optional external launch-record cross-checks (expanded McDowell GCAT and FAA records).

Cross-checks extracted Flight Replay telemetry and metadata against:
1. Jonathan McDowell's General Catalog of Artificial Space Objects (GCAT, CC-BY-4.0)
   launch log TSV/JSON records (local/cached by default; network fetch only behind an
   explicit opt-in flag).
2. Optional FAA commercial space launch license, launch table, or NOTAM/TFR JSON/CSV
   records supplied or cached locally.

Fail-closed semantics:
- Never fabricates or coerces telemetry values from external records.
- Every check reports an explicit status: MATCH, MISMATCH, UNAVAILABLE, or AMBIGUOUS.
- Multiple candidate rows without a disambiguating key always return AMBIGUOUS.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import csv
import json
import math
from pathlib import Path
import re
import urllib.request

MATCH = "MATCH"
MISMATCH = "MISMATCH"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"

GCAT_PROVENANCE = "Jonathan McDowell GCAT (CC-BY-4.0)"
FAA_PROVENANCE = "FAA Commercial Space Launch Records"
DEFAULT_GCAT_REL = Path("data") / "orbit" / "gcat_launch_rows.tsv"

# Known v1.0 corpus run name -> GCAT Launch_Tag mapping (matches insights/orbit.py).
KNOWN_RUN_TAGS = {
    "ss13": "2026-U04",
    "ss14": "2026-225",
    "ss15": "2026-256",
    "f9b": "2026-246",
    "u432": "2026-251",
    "f9a": "2026-255",
    "nrol": "2026-262",
    "ng25": "2026-271",
    "old23": "2023-131",
}

SITE_COORDS = {
    "slc4e": (34.632, -120.611),
    "slc40": (28.5619, -80.5772),
    "lc39a": (28.6082, -80.6041),
    "starbase": (25.9960, -97.1550),
}

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


@dataclass
class RecordCheck:
    """One atomic external cross-check verdict."""
    source: str
    check: str
    status: str
    observed: object
    expected: object
    detail: str
    provenance: str

    def to_dict(self):
        return {
            "source": self.source,
            "check": self.check,
            "status": self.status,
            "observed": self.observed,
            "expected": self.expected,
            "detail": self.detail,
            "provenance": self.provenance,
        }


@dataclass
class ExternalRecordsResult:
    """Aggregated external cross-check results, provenance, and warnings."""
    checks: list = field(default_factory=list)
    gcat_match: dict = field(default_factory=dict)
    faa_match: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def overall_status(self):
        statuses = [c.status for c in self.checks]
        if not statuses:
            return UNAVAILABLE
        if MISMATCH in statuses:
            return MISMATCH
        if AMBIGUOUS in statuses:
            return AMBIGUOUS
        if MATCH in statuses:
            return MATCH
        return UNAVAILABLE

    def to_dict(self):
        return {
            "overall_status": self.overall_status,
            "n_checks": len(self.checks),
            "status_counts": {
                s: sum(1 for c in self.checks if c.status == s)
                for s in (MATCH, MISMATCH, AMBIGUOUS, UNAVAILABLE)
            },
            "gcat_match": self.gcat_match or None,
            "faa_match": self.faa_match or None,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
        }


def _default_gcat_path():
    return Path(__file__).resolve().parent.parent / DEFAULT_GCAT_REL


def _clean_cell(val):
    if val is None:
        return None
    s = str(val).strip()
    return None if (s == "" or s == "-") else s


def _to_float(val):
    s = _clean_cell(val)
    if s is None:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def parse_gcat_date(text):
    """Parse GCAT Launch_Date like '2026 Oct 31 0404:34' or ISO-8601 into UTC datetime."""
    s = _clean_cell(text)
    if not s:
        return None
    # Try ISO-8601 first
    iso = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        pass
    # GCAT format: YYYY Mon DD [HHMM[:SS]]
    m = re.match(r"^(\d{4})\s+([A-Za-z]{3})\s+(\d{1,2})(?:\s+(\d{2})(\d{2})(?::(\d{2}))?)?", s)
    if not m:
        return None
    yr = int(m.group(1))
    mon = _MONTHS.get(m.group(2).lower())
    if mon is None:
        return None
    day = int(m.group(3))
    hh = int(m.group(4)) if m.group(4) else 0
    mm = int(m.group(5)) if m.group(5) else 0
    ss = int(m.group(6)) if m.group(6) else 0
    try:
        return datetime(yr, mon, day, hh, mm, ss, tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_utc(text):
    """Parse an ISO-8601 UTC timestamp or YYYY-MM-DD date string into (datetime, is_date_only)."""
    s = _clean_cell(text)
    if not s:
        return None, False
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return datetime.fromisoformat(s).replace(tzinfo=timezone.utc), True
        except ValueError:
            return None, False
    dt = parse_gcat_date(s)
    return dt, False


def load_gcat_records(path=None, *, fetch_url=None, allow_fetch=False, timeout_s=15.0):
    """Load GCAT launch log rows from a local TSV/JSON file (or fetch if explicitly allowed)."""
    if fetch_url is not None:
        if not allow_fetch:
            raise ValueError("network fetch requires allow_fetch=True")
        req = urllib.request.Request(fetch_url, headers={"User-Agent": "flightreplay/1.1"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        return _parse_gcat_tsv_text(raw)

    p = Path(path) if path is not None else _default_gcat_path()
    if not p.is_file():
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".json":
        data = json.loads(text)
        return list(data) if isinstance(data, list) else list(data.get("records", []))
    return _parse_gcat_tsv_text(text)


def _parse_gcat_tsv_text(text):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    header = None
    rows = []
    for ln in lines:
        if ln.startswith("#"):
            if header is None:
                header = [h.strip() for h in ln.lstrip("#").split("	")]
            continue
        if header is None:
            header = [h.strip() for h in ln.split("	")]
            continue
        parts = ln.split("	")
        if len(parts) < len(header):
            parts += [""] * (len(header) - len(parts))
        row = {header[i]: parts[i].strip() for i in range(len(header))}
        rows.append(row)
    return rows


def load_faa_records(path):
    """Load FAA commercial launch records from a local JSON or CSV file."""
    if path is None:
        return []
    p = Path(path)
    if not p.is_file():
        return []
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return list(data.get("records") or data.get("launches") or [])
        return []
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _canonical_family(lv_text):
    s = (_clean_cell(lv_text) or "").lower()
    if "starship" in s or "super heavy" in s:
        return "starship"
    if "falcon" in s:
        return "falcon"
    return None


def _canonical_site_from_text(site_text, pad_text=None):
    combined = f"{site_text or ''} {pad_text or ''}".lower()
    if "starbase" in combined or "boca chica" in combined or "stb" in combined or "olp" in combined:
        return "starbase"
    if "slc-4e" in combined or "slc4e" in combined or "vandenberg" in combined or "vsfbs" in combined:
        return "slc4e"
    if "lc-39a" in combined or "lc39a" in combined or "39a" in combined or "kennedy" in combined or "ksc" in combined:
        return "lc39a"
    if "slc-40" in combined or "slc40" in combined or "lc40" in combined or "cape canaveral" in combined or re.search(r"\bcc\b", combined):
        return "slc40"
    return None


def _canonical_site_from_meta(site_meta):
    if not isinstance(site_meta, dict):
        return None
    by_name = _canonical_site_from_text(site_meta.get("name"))
    if by_name is not None:
        return by_name
    lat = _to_float(site_meta.get("lat"))
    lon = _to_float(site_meta.get("lon"))
    if lat is None or lon is None:
        return None
    best_k, best_d = None, 1e9
    for k, (slat, slon) in SITE_COORDS.items():
        d_km = math.hypot((lat - slat) * 111.0, (lon - slon) * 111.0 * math.cos(math.radians(slat)))
        if d_km < best_d:
            best_d, best_k = d_km, k
    return best_k if best_d <= 25.0 else None


def _extract_flight_observables(doc):
    """Extract upper-stage SECO speed, peak speed, and apogee from telemetry.json doc."""
    meta = doc.get("meta") or {}
    fam = meta.get("family")
    events = doc.get("events") or []
    vehicles = doc.get("vehicles") or {}
    upper = "ship" if fam == "starship" else "stage2"

    seco_ev = next((e for e in events if e.get("key") == "seco" and e.get("vehicle") == upper), None)
    if seco_ev is None:
        seco_ev = next((e for e in events if e.get("key") == "seco"), None)

    apogee_ev = next((e for e in events if e.get("key") == "apogee" and e.get("vehicle") == upper), None)
    peak_v = None
    peak_alt = None
    vdoc = vehicles.get(upper) or (next(iter(vehicles.values())) if vehicles else None)
    if isinstance(vdoc, dict):
        sp = vdoc.get("speed_kmh") or []
        sp_st = vdoc.get("speed_status") or []
        read_sp = [float(v) for v, st in zip(sp, sp_st) if v is not None and st == "read"]
        if read_sp:
            peak_v = max(read_sp)
        al = vdoc.get("alt_km") or []
        al_st = vdoc.get("alt_status") or []
        read_al = [float(a) for a, st in zip(al, al_st) if a is not None and st == "read"]
        if read_al:
            peak_alt = max(read_al)

    return {
        "name": meta.get("name"),
        "title": meta.get("title"),
        "family": fam,
        "site": _canonical_site_from_meta(meta.get("site")),
        "site_raw": meta.get("site"),
        "seco_event": seco_ev,
        "apogee_event": apogee_ev,
        "peak_speed_kmh": peak_v,
        "peak_alt_km": peak_alt,
    }


def find_gcat_record(records, *, launch_tag=None, run_name=None, launch_utc=None,
                     family=None, site=None):
    """Find a unique GCAT record. Returns (status, matched_row_or_None, detail)."""
    if not records:
        return UNAVAILABLE, None, "no GCAT records loaded"

    tag = _clean_cell(launch_tag) or (KNOWN_RUN_TAGS.get(str(run_name)) if run_name else None)
    if tag:
        hits = [r for r in records if _clean_cell(r.get("Launch_Tag")) == tag]
        if len(hits) == 1:
            return MATCH, hits[0], f"matched GCAT Launch_Tag {tag}"
        if len(hits) > 1:
            return AMBIGUOUS, None, f"multiple ({len(hits)}) GCAT rows share Launch_Tag {tag}"
        return UNAVAILABLE, None, f"Launch_Tag {tag} not found in GCAT records"

    if launch_utc:
        dt_q, _date_only = parse_utc(launch_utc)
        if dt_q is None:
            return UNAVAILABLE, None, f"could not parse launch_utc {launch_utc!r}"
        q_date = dt_q.date()
        hits = []
        for r in records:
            rdt = parse_gcat_date(r.get("Launch_Date"))
            if rdt is None or rdt.date() != q_date:
                continue
            if family and _canonical_family(r.get("LV_Type")) not in (None, family):
                continue
            if site and _canonical_site_from_text(r.get("Launch_Site"), r.get("Launch_Pad")) not in (None, site):
                continue
            hits.append(r)
        if len(hits) == 1:
            return MATCH, hits[0], f"matched GCAT row on {q_date.isoformat()}"
        if len(hits) > 1:
            tags = [r.get("Launch_Tag", "?") for r in hits]
            return AMBIGUOUS, None, f"multiple ({len(hits)}) GCAT rows match {q_date.isoformat()}: {', '.join(tags)}"
        return UNAVAILABLE, None, f"no GCAT row matched {q_date.isoformat()}"

    return UNAVAILABLE, None, "no launch_tag, known run name, or launch_utc provided for GCAT lookup"


def check_gcat_records(doc, records, *, launch_tag=None, launch_utc=None, window_tol_s=600.0):
    """Run expanded McDowell GCAT cross-checks on a telemetry.json doc."""
    obs = _extract_flight_observables(doc)
    checks = []
    warnings = []

    match_st, row, detail = find_gcat_record(
        records, launch_tag=launch_tag, run_name=obs["name"],
        launch_utc=launch_utc, family=obs["family"], site=obs["site"],
    )
    if row is None:
        checks.append(RecordCheck("gcat", "gcat_record_lookup", match_st, obs["name"], launch_tag or launch_utc,
                                  detail, GCAT_PROVENANCE))
        if match_st == AMBIGUOUS:
            warnings.append(f"gcat_record_lookup AMBIGUOUS: {detail}")
        return checks, {}, warnings

    gcat_tag = _clean_cell(row.get("Launch_Tag"))
    gcat_date_str = _clean_cell(row.get("Launch_Date"))
    gcat_dt = parse_gcat_date(gcat_date_str)
    match_summary = {
        "launch_tag": gcat_tag,
        "launch_date": gcat_date_str,
        "lv_type": _clean_cell(row.get("LV_Type")),
        "mission": _clean_cell(row.get("Mission")),
        "launch_site": _clean_cell(row.get("Launch_Site")),
        "launch_pad": _clean_cell(row.get("Launch_Pad")),
        "perigee_km": _to_float(row.get("Perigee")),
        "apogee_km": _to_float(row.get("Apogee")),
        "launch_code": _clean_cell(row.get("LaunchCode")),
    }

    # 1. Vehicle family check
    gcat_fam = _canonical_family(row.get("LV_Type"))
    if gcat_fam is None or obs["family"] is None:
        checks.append(RecordCheck("gcat", "gcat_vehicle_family", UNAVAILABLE, obs["family"],
                                  row.get("LV_Type"), "vehicle family not determinable from GCAT or metadata",
                                  GCAT_PROVENANCE))
    elif gcat_fam == obs["family"]:
        checks.append(RecordCheck("gcat", "gcat_vehicle_family", MATCH, obs["family"],
                                  gcat_fam, f"GCAT LV_Type {row.get('LV_Type')!r} matches family {obs['family']}",
                                  GCAT_PROVENANCE))
    else:
        msg = f"telemetry family {obs['family']!r} contradicts GCAT LV_Type {row.get('LV_Type')!r} ({gcat_fam})"
        checks.append(RecordCheck("gcat", "gcat_vehicle_family", MISMATCH, obs["family"], gcat_fam,
                                  msg, GCAT_PROVENANCE))
        warnings.append(f"gcat_vehicle_family MISMATCH: {msg}")

    # 2. Launch site / pad check
    gcat_site = _canonical_site_from_text(row.get("Launch_Site"), row.get("Launch_Pad"))
    if gcat_site is None or obs["site"] is None:
        checks.append(RecordCheck("gcat", "gcat_launch_site", UNAVAILABLE, obs["site"], gcat_site,
                                  "launch site missing in telemetry metadata or GCAT row", GCAT_PROVENANCE))
    elif gcat_site == obs["site"]:
        checks.append(RecordCheck("gcat", "gcat_launch_site", MATCH, obs["site"], gcat_site,
                                  f"site {obs['site']} matches GCAT {row.get('Launch_Site')}/{row.get('Launch_Pad')}",
                                  GCAT_PROVENANCE))
    else:
        msg = f"telemetry site {obs['site']!r} contradicts GCAT {row.get('Launch_Site')}/{row.get('Launch_Pad')} ({gcat_site})"
        checks.append(RecordCheck("gcat", "gcat_launch_site", MISMATCH, obs["site"], gcat_site,
                                  msg, GCAT_PROVENANCE))
        warnings.append(f"gcat_launch_site MISMATCH: {msg}")

    # 3. Launch UTC window check
    if launch_utc and gcat_dt is not None:
        obs_dt, date_only = parse_utc(launch_utc)
        if obs_dt is None:
            checks.append(RecordCheck("gcat", "gcat_launch_window", UNAVAILABLE, launch_utc, gcat_date_str,
                                      "could not parse supplied launch_utc", GCAT_PROVENANCE))
        elif date_only:
            st = MATCH if obs_dt.date() == gcat_dt.date() else MISMATCH
            det = f"date {obs_dt.date().isoformat()} vs GCAT {gcat_dt.date().isoformat()}"
            checks.append(RecordCheck("gcat", "gcat_launch_window", st, launch_utc, gcat_date_str,
                                      det, GCAT_PROVENANCE))
            if st == MISMATCH:
                warnings.append(f"gcat_launch_window MISMATCH: {det}")
        else:
            delta_s = abs((obs_dt - gcat_dt).total_seconds())
            st = MATCH if delta_s <= window_tol_s else MISMATCH
            det = f"UTC offset {delta_s:.1f} s vs tolerance {window_tol_s:.0f} s"
            checks.append(RecordCheck("gcat", "gcat_launch_window", st, launch_utc, gcat_date_str,
                                      det, GCAT_PROVENANCE))
            if st == MISMATCH:
                warnings.append(f"gcat_launch_window MISMATCH: {det}")
    else:
        checks.append(RecordCheck("gcat", "gcat_launch_window", UNAVAILABLE, launch_utc, gcat_date_str,
                                  "launch_utc not supplied (GCAT launch time recorded for reference)",
                                  GCAT_PROVENANCE))

    # 4. Orbital vs suborbital & outcome consistency
    perigee = _to_float(row.get("Perigee"))
    apogee = _to_float(row.get("Apogee"))
    lcode = (_clean_cell(row.get("LaunchCode")) or "").upper()
    fail_code = _clean_cell(row.get("FailCode"))
    peak_v = obs["peak_speed_kmh"]
    peak_alt = obs["peak_alt_km"]

    if peak_v is None:
        checks.append(RecordCheck("gcat", "gcat_orbit_regime", UNAVAILABLE, None,
                                  {"perigee_km": perigee, "apogee_km": apogee, "launch_code": lcode},
                                  "no upper-stage read speed in telemetry", GCAT_PROVENANCE))
    elif fail_code is not None or lcode.endswith("F"):
        # Catalog records a launch failure
        if obs["seco_event"] is not None and peak_v >= 25000.0:
            msg = f"telemetry shows nominal orbital SECO ({peak_v:.0f} km/h) but GCAT marks failure ({lcode}/{fail_code})"
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MISMATCH, round(peak_v, 1),
                                      {"launch_code": lcode, "fail_code": fail_code}, msg, GCAT_PROVENANCE))
            warnings.append(f"gcat_orbit_regime MISMATCH: {msg}")
        else:
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MATCH, round(peak_v, 1),
                                      {"launch_code": lcode, "fail_code": fail_code},
                                      "telemetry without nominal orbital SECO is consistent with GCAT failure record",
                                      GCAT_PROVENANCE))
    elif perigee is not None and perigee >= 80.0:
        # Published orbital launch (positive perigee >= 80 km)
        if peak_v >= 22000.0 and (peak_alt is None or peak_alt >= 100.0):
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MATCH,
                                      {"peak_speed_kmh": round(peak_v, 1), "peak_alt_km": round(peak_alt, 1) if peak_alt is not None else None},
                                      {"regime": "orbital", "perigee_km": perigee, "apogee_km": apogee},
                                      f"upper-stage speed {peak_v:.0f} km/h consistent with GCAT orbital class (perigee {perigee:.0f} km)",
                                      GCAT_PROVENANCE))
        else:
            msg = f"upper-stage peak speed {peak_v:.0f} km/h (alt {peak_alt}) is far below GCAT orbital regime (perigee {perigee:.0f} km)"
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MISMATCH,
                                      {"peak_speed_kmh": round(peak_v, 1), "peak_alt_km": peak_alt},
                                      {"regime": "orbital", "perigee_km": perigee, "apogee_km": apogee},
                                      msg, GCAT_PROVENANCE))
            warnings.append(f"gcat_orbit_regime MISMATCH: {msg}")
    elif perigee is not None and perigee < 80.0:
        # Transatmospheric or suborbital profile (e.g. Starship IFT with negative/low perigee)
        regime = "transatmospheric" if perigee < 0 else "low_perigee_orbital"
        if peak_v >= 15000.0:
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MATCH,
                                      {"peak_speed_kmh": round(peak_v, 1), "peak_alt_km": round(peak_alt, 1) if peak_alt is not None else None},
                                      {"regime": regime, "perigee_km": perigee, "apogee_km": apogee},
                                      f"upper-stage speed {peak_v:.0f} km/h consistent with GCAT {regime} profile (perigee {perigee:.0f} km, apogee {apogee})",
                                      GCAT_PROVENANCE))
        else:
            msg = f"upper-stage peak speed {peak_v:.0f} km/h below expected {regime} range"
            checks.append(RecordCheck("gcat", "gcat_orbit_regime", MISMATCH,
                                      round(peak_v, 1), {"regime": regime, "perigee_km": perigee},
                                      msg, GCAT_PROVENANCE))
            warnings.append(f"gcat_orbit_regime MISMATCH: {msg}")
    else:
        checks.append(RecordCheck("gcat", "gcat_orbit_regime", UNAVAILABLE, round(peak_v, 1),
                                  {"perigee_km": perigee, "apogee_km": apogee},
                                  "GCAT row has no perigee/apogee orbital parameters", GCAT_PROVENANCE))

    return checks, match_summary, warnings


def find_faa_record(records, *, license_number=None, launch_utc=None, family=None, site=None):
    """Find a unique FAA commercial space launch record. Returns (status, row_or_None, detail)."""
    if not records:
        return UNAVAILABLE, None, "no FAA launch records loaded"

    lic = _clean_cell(license_number)
    if lic:
        hits = [r for r in records if _clean_cell(r.get("license_number") or r.get("license")) == lic]
        if len(hits) == 1:
            return MATCH, hits[0], f"matched FAA license {lic}"
        if len(hits) > 1:
            return AMBIGUOUS, None, f"multiple ({len(hits)}) FAA records share license {lic}"
        return UNAVAILABLE, None, f"FAA license {lic} not found"

    if launch_utc:
        dt_q, _ = parse_utc(launch_utc)
        if dt_q is None:
            return UNAVAILABLE, None, f"could not parse launch_utc {launch_utc!r}"
        q_date = dt_q.date()
        hits = []
        for r in records:
            r_date_s = r.get("launch_date") or r.get("date") or r.get("window_start_utc")
            rdt, _ = parse_utc(r_date_s)
            if rdt is None or rdt.date() != q_date:
                continue
            if family and _canonical_family(r.get("vehicle")) not in (None, family):
                continue
            if site and _canonical_site_from_text(r.get("site") or r.get("launch_site")) not in (None, site):
                continue
            hits.append(r)
        if len(hits) == 1:
            return MATCH, hits[0], f"matched FAA record on {q_date.isoformat()}"
        if len(hits) > 1:
            return AMBIGUOUS, None, f"multiple ({len(hits)}) FAA records match {q_date.isoformat()}"
        return UNAVAILABLE, None, f"no FAA record matched {q_date.isoformat()}"

    return UNAVAILABLE, None, "no license_number or launch_utc provided for FAA lookup"


def check_faa_records(doc, records, *, license_number=None, launch_utc=None):
    """Cross-check extracted flight metadata/telemetry against local FAA launch records."""
    obs = _extract_flight_observables(doc)
    checks = []
    warnings = []

    match_st, row, detail = find_faa_record(
        records, license_number=license_number, launch_utc=launch_utc,
        family=obs["family"], site=obs["site"],
    )
    if row is None:
        checks.append(RecordCheck("faa", "faa_record_lookup", match_st, obs["name"],
                                  license_number or launch_utc, detail, FAA_PROVENANCE))
        if match_st == AMBIGUOUS:
            warnings.append(f"faa_record_lookup AMBIGUOUS: {detail}")
        return checks, {}, warnings

    match_summary = {
        "license_number": _clean_cell(row.get("license_number") or row.get("license")),
        "notam_id": _clean_cell(row.get("notam_id") or row.get("tfr_id")),
        "operator": _clean_cell(row.get("operator")),
        "vehicle": _clean_cell(row.get("vehicle")),
        "site": _clean_cell(row.get("site") or row.get("launch_site")),
        "status": _clean_cell(row.get("status") or row.get("outcome")),
    }

    # 1. Operator & vehicle family
    op = (_clean_cell(row.get("operator")) or "").lower()
    faa_fam = _canonical_family(row.get("vehicle"))
    if faa_fam is None or obs["family"] is None:
        checks.append(RecordCheck("faa", "faa_vehicle_family", UNAVAILABLE, obs["family"],
                                  row.get("vehicle"), "vehicle family unavailable in FAA record or telemetry",
                                  FAA_PROVENANCE))
    elif (op and "spacex" not in op and "space exploration" not in op):
        msg = f"FAA record operator {row.get('operator')!r} is not SpaceX"
        checks.append(RecordCheck("faa", "faa_vehicle_family", MISMATCH, "SpaceX", row.get("operator"),
                                  msg, FAA_PROVENANCE))
        warnings.append(f"faa_vehicle_family MISMATCH: {msg}")
    elif faa_fam == obs["family"]:
        checks.append(RecordCheck("faa", "faa_vehicle_family", MATCH, obs["family"], faa_fam,
                                  f"FAA vehicle {row.get('vehicle')!r} matches family {obs['family']}",
                                  FAA_PROVENANCE))
    else:
        msg = f"telemetry family {obs['family']!r} contradicts FAA vehicle {row.get('vehicle')!r} ({faa_fam})"
        checks.append(RecordCheck("faa", "faa_vehicle_family", MISMATCH, obs["family"], faa_fam,
                                  msg, FAA_PROVENANCE))
        warnings.append(f"faa_vehicle_family MISMATCH: {msg}")

    # 2. Launch site check
    faa_site = _canonical_site_from_text(row.get("site") or row.get("launch_site"))
    if faa_site is None or obs["site"] is None:
        checks.append(RecordCheck("faa", "faa_launch_site", UNAVAILABLE, obs["site"], faa_site,
                                  "launch site missing in telemetry or FAA record", FAA_PROVENANCE))
    elif faa_site == obs["site"]:
        checks.append(RecordCheck("faa", "faa_launch_site", MATCH, obs["site"], faa_site,
                                  f"site {obs['site']} matches FAA site {row.get('site') or row.get('launch_site')!r}",
                                  FAA_PROVENANCE))
    else:
        msg = f"telemetry site {obs['site']!r} contradicts FAA site {row.get('site') or row.get('launch_site')!r} ({faa_site})"
        checks.append(RecordCheck("faa", "faa_launch_site", MISMATCH, obs["site"], faa_site,
                                  msg, FAA_PROVENANCE))
        warnings.append(f"faa_launch_site MISMATCH: {msg}")

    # 3. Licensed launch window / date match
    w_start, _ = parse_utc(row.get("window_start_utc"))
    w_end, _ = parse_utc(row.get("window_end_utc"))
    r_date, _ = parse_utc(row.get("launch_date") or row.get("date"))
    obs_dt, date_only = parse_utc(launch_utc) if launch_utc else (None, False)

    if obs_dt is None:
        checks.append(RecordCheck("faa", "faa_licensed_window", UNAVAILABLE, None,
                                  row.get("window_start_utc") or row.get("launch_date"),
                                  "launch_utc not supplied to verify FAA window", FAA_PROVENANCE))
    elif w_start is not None and w_end is not None and not date_only:
        in_win = (w_start <= obs_dt <= w_end)
        st = MATCH if in_win else MISMATCH
        det = f"{obs_dt.isoformat()} vs licensed window [{w_start.isoformat()}, {w_end.isoformat()}]"
        checks.append(RecordCheck("faa", "faa_licensed_window", st, obs_dt.isoformat(),
                                  [w_start.isoformat(), w_end.isoformat()], det, FAA_PROVENANCE))
        if st == MISMATCH:
            warnings.append(f"faa_licensed_window MISMATCH: {det}")
    elif r_date is not None:
        st = MATCH if obs_dt.date() == r_date.date() else MISMATCH
        det = f"date {obs_dt.date().isoformat()} vs FAA date {r_date.date().isoformat()}"
        checks.append(RecordCheck("faa", "faa_licensed_window", st, obs_dt.date().isoformat(),
                                  r_date.date().isoformat(), det, FAA_PROVENANCE))
        if st == MISMATCH:
            warnings.append(f"faa_licensed_window MISMATCH: {det}")
    else:
        checks.append(RecordCheck("faa", "faa_licensed_window", UNAVAILABLE, launch_utc, None,
                                  "FAA record lacks window or date", FAA_PROVENANCE))

    # 4. Mission status consistency
    st_raw = (_clean_cell(row.get("status") or row.get("outcome")) or "").lower()
    if not st_raw:
        checks.append(RecordCheck("faa", "faa_mission_status", UNAVAILABLE, None, None,
                                  "FAA record has no mission status/outcome", FAA_PROVENANCE))
    elif any(k in st_raw for k in ("fail", "mishap", "anomaly")):
        if obs["seco_event"] is not None and (obs["peak_speed_kmh"] or 0.0) >= 25000.0:
            msg = f"telemetry shows nominal orbital SECO but FAA status is {st_raw!r}"
            checks.append(RecordCheck("faa", "faa_mission_status", MISMATCH, "nominal_seco", st_raw,
                                      msg, FAA_PROVENANCE))
            warnings.append(f"faa_mission_status MISMATCH: {msg}")
        else:
            checks.append(RecordCheck("faa", "faa_mission_status", MATCH, "no_nominal_orbital_seco", st_raw,
                                      f"telemetry consistent with FAA status {st_raw!r}", FAA_PROVENANCE))
    elif any(k in st_raw for k in ("success", "licensed", "active", "completed")):
        checks.append(RecordCheck("faa", "faa_mission_status", MATCH, "telemetry_present", st_raw,
                                  f"FAA status {st_raw!r} consistent with extracted launch telemetry",
                                  FAA_PROVENANCE))
    else:
        checks.append(RecordCheck("faa", "faa_mission_status", UNAVAILABLE, None, st_raw,
                                  f"unrecognized FAA status {st_raw!r}", FAA_PROVENANCE))

    return checks, match_summary, warnings


def cross_check_external_records(doc, *,
                                 enable_gcat=False,
                                 gcat_path=None,
                                 launch_tag=None,
                                 launch_utc=None,
                                 faa_records_path=None,
                                 faa_license=None,
                                 gcat_fetch_url=None,
                                 allow_fetch=False):
    """Run requested GCAT and/or FAA external cross-checks on a telemetry.json dict."""
    all_checks = []
    all_warnings = []
    gcat_match = {}
    faa_match = {}

    effective_utc = launch_utc
    if enable_gcat or gcat_path is not None or gcat_fetch_url is not None:
        gcat_rows = load_gcat_records(
            gcat_path, fetch_url=gcat_fetch_url, allow_fetch=allow_fetch
        )
        g_checks, gcat_match, g_warns = check_gcat_records(
            doc, gcat_rows, launch_tag=launch_tag, launch_utc=launch_utc
        )
        all_checks.extend(g_checks)
        all_warnings.extend(g_warns)
        # If launch_utc was not supplied, use matched GCAT timestamp as reference for FAA window check.
        if effective_utc is None and gcat_match.get("launch_date"):
            effective_utc = gcat_match["launch_date"]

    if faa_records_path is not None:
        faa_rows = load_faa_records(faa_records_path)
        f_checks, faa_match, f_warns = check_faa_records(
            doc, faa_rows, license_number=faa_license, launch_utc=effective_utc
        )
        all_checks.extend(f_checks)
        all_warnings.extend(f_warns)

    return ExternalRecordsResult(
        checks=all_checks,
        gcat_match=gcat_match,
        faa_match=faa_match,
        warnings=all_warnings,
    )
