"""Unit and integration tests for Flight Replay v1.1 external launch-record cross-checks.

Covers expanded McDowell GCAT (CC-BY-4.0) and optional FAA commercial launch records
cross-checks with fail-closed MATCH / MISMATCH / UNAVAILABLE / AMBIGUOUS semantics.
"""
import json
from pathlib import Path
import pytest

from flightreplay import cli, external_records as ext, pipeline


def _sample_doc(*, name="f9b", family="falcon", site_name="SLC-4E, Vandenberg",
                lat=34.632, lon=-120.611, peak_v=27200.0, peak_alt=210.0, has_seco=True):
    upper = "ship" if family == "starship" else "stage2"
    events = [{"key": "seco", "vehicle": upper, "t": 510, "value": peak_v}] if has_seco else []
    return {
        "schema": "flightreplay/1",
        "meta": {
            "name": name,
            "title": name,
            "family": family,
            "site": {"name": site_name, "lat": lat, "lon": lon} if site_name else None,
        },
        "events": events,
        "vehicles": {
            upper: {
                "t": [100, 300, 510],
                "speed_kmh": [4000.0, 15000.0, peak_v],
                "speed_status": ["read", "read", "read"],
                "alt_km": [40.0, 140.0, peak_alt],
                "alt_status": ["read", "read", "read"],
            }
        },
        "warnings": [],
    }


def _by_check(res):
    return {c.check: c for c in res.checks}


# ========================================================================
# 1. Expanded McDowell GCAT cross-checks
# ========================================================================

def test_gcat_bundled_f9b_matches_family_site_window_and_orbit():
    doc = _sample_doc(name="f9b", family="falcon", site_name="SLC-4E, Vandenberg",
                      peak_v=27200.0, peak_alt=210.0)
    res = ext.cross_check_external_records(
        doc, enable_gcat=True, launch_utc="2026-10-31T04:05:00Z"
    )
    by = _by_check(res)
    assert res.overall_status == ext.MATCH
    assert by["gcat_vehicle_family"].status == ext.MATCH
    assert by["gcat_launch_site"].status == ext.MATCH
    assert by["gcat_launch_window"].status == ext.MATCH
    assert by["gcat_orbit_regime"].status == ext.MATCH
    assert res.gcat_match["launch_tag"] == "2026-246"
    assert res.warnings == []


def test_gcat_bundled_starship_transatmospheric_matches():
    doc = _sample_doc(name="ss14", family="starship", site_name="Starbase Pad, Texas",
                      lat=25.996, lon=-97.155, peak_v=26400.0, peak_alt=190.0)
    res = ext.cross_check_external_records(doc, enable_gcat=True)
    by = _by_check(res)
    assert res.overall_status == ext.MATCH
    assert by["gcat_vehicle_family"].status == ext.MATCH
    assert by["gcat_launch_site"].status == ext.MATCH
    assert by["gcat_orbit_regime"].status == ext.MATCH
    assert by["gcat_launch_window"].status == ext.UNAVAILABLE  # launch_utc not supplied


def test_gcat_detects_family_site_window_and_orbit_mismatches():
    # Supply f9b Launch_Tag 2026-246 (Falcon 9, SLC-4E, orbital perigee 135 km)
    # against contradictory Starship/Starbase/low-speed/wrong-UTC telemetry
    doc = _sample_doc(name="custom", family="starship", site_name="Starbase Pad, Texas",
                      lat=25.996, lon=-97.155, peak_v=8500.0, peak_alt=60.0)
    res = ext.cross_check_external_records(
        doc, enable_gcat=True, launch_tag="2026-246", launch_utc="2026-10-31T08:00:00Z"
    )
    by = _by_check(res)
    assert res.overall_status == ext.MISMATCH
    assert by["gcat_vehicle_family"].status == ext.MISMATCH
    assert by["gcat_launch_site"].status == ext.MISMATCH
    assert by["gcat_launch_window"].status == ext.MISMATCH
    assert by["gcat_orbit_regime"].status == ext.MISMATCH
    assert len(res.warnings) == 4


def test_gcat_ambiguous_date_lookup_fails_closed(tmp_path):
    # Two Falcon 9 launches on the exact same date -> AMBIGUOUS without launch_tag
    rows = [
        {"Launch_Tag": "2026-901", "Launch_Date": "2026 Nov 15 0100:00", "LV_Type": "Falcon 9",
         "Launch_Site": "CC", "Launch_Pad": "LC40", "Perigee": "200", "Apogee": "300", "LaunchCode": "OS"},
        {"Launch_Tag": "2026-902", "Launch_Date": "2026 Nov 15 1800:00", "LV_Type": "Falcon 9",
         "Launch_Site": "CC", "Launch_Pad": "LC40", "Perigee": "200", "Apogee": "300", "LaunchCode": "OS"},
    ]
    p = tmp_path / "gcat.json"
    p.write_text(json.dumps(rows), encoding="utf-8")

    doc = _sample_doc(name="unknown_run", family="falcon", site_name="SLC-40, Cape Canaveral")
    res = ext.cross_check_external_records(doc, gcat_path=str(p), launch_utc="2026-11-15")
    assert res.overall_status == ext.AMBIGUOUS
    assert _by_check(res)["gcat_record_lookup"].status == ext.AMBIGUOUS
    assert any("AMBIGUOUS" in w for w in res.warnings)


def test_gcat_failure_outcome_mismatch_and_fetch_guard(tmp_path):
    rows = [
        {"Launch_Tag": "2026-999", "Launch_Date": "2026 Dec 01 1200:00", "LV_Type": "Falcon 9",
         "Launch_Site": "CC", "Launch_Pad": "LC40", "Perigee": "-", "Apogee": "-",
         "LaunchCode": "OF", "FailCode": "F2"},
    ]
    p = tmp_path / "gcat_fail.json"
    p.write_text(json.dumps(rows), encoding="utf-8")

    doc_nom = _sample_doc(name="x", family="falcon", site_name="SLC-40, Cape Canaveral",
                          peak_v=27000.0, has_seco=True)
    res = ext.cross_check_external_records(doc_nom, gcat_path=str(p), launch_tag="2026-999")
    assert _by_check(res)["gcat_orbit_regime"].status == ext.MISMATCH

    # Network fetch must fail closed unless allow_fetch=True
    with pytest.raises(ValueError):
        ext.load_gcat_records(fetch_url="https://example.invalid/launchlog.tsv", allow_fetch=False)


# ========================================================================
# 2. Optional FAA commercial space launch records cross-checks
# ========================================================================

def test_faa_records_json_match_and_mismatch(tmp_path):
    faa = [
        {
            "license_number": "VOL-26-142",
            "notam_id": "FDC 6/1234",
            "operator": "SpaceX",
            "vehicle": "Falcon 9",
            "site": "Vandenberg Space Force Base SLC-4E",
            "launch_date": "2026-10-31",
            "window_start_utc": "2026-10-31T03:30:00Z",
            "window_end_utc": "2026-10-31T07:30:00Z",
            "status": "Success",
        }
    ]
    fp = tmp_path / "faa.json"
    fp.write_text(json.dumps(faa), encoding="utf-8")

    doc = _sample_doc(name="f9b", family="falcon", site_name="SLC-4E, Vandenberg")
    res_ok = ext.cross_check_external_records(
        doc, faa_records_path=str(fp), faa_license="VOL-26-142", launch_utc="2026-10-31T04:04:34Z"
    )
    by_ok = _by_check(res_ok)
    assert res_ok.overall_status == ext.MATCH
    assert by_ok["faa_vehicle_family"].status == ext.MATCH
    assert by_ok["faa_launch_site"].status == ext.MATCH
    assert by_ok["faa_licensed_window"].status == ext.MATCH
    assert by_ok["faa_mission_status"].status == ext.MATCH
    assert res_ok.faa_match["notam_id"] == "FDC 6/1234"

    # Launch UTC outside licensed window + wrong vehicle family -> MISMATCH
    doc_bad = _sample_doc(name="f9b", family="starship", site_name="Starbase Pad, Texas")
    res_bad = ext.cross_check_external_records(
        doc_bad, faa_records_path=str(fp), faa_license="VOL-26-142", launch_utc="2026-10-31T10:00:00Z"
    )
    by_bad = _by_check(res_bad)
    assert res_bad.overall_status == ext.MISMATCH
    assert by_bad["faa_vehicle_family"].status == ext.MISMATCH
    assert by_bad["faa_launch_site"].status == ext.MISMATCH
    assert by_bad["faa_licensed_window"].status == ext.MISMATCH


def test_faa_records_csv_and_ambiguous_handling(tmp_path):
    csv_text = (
        "license_number,operator,vehicle,site,launch_date,status\n"
        "L-1,SpaceX,Starship-Super Heavy,Boca Chica,2026-12-20,Licensed\n"
        "L-2,SpaceX,Starship-Super Heavy,Boca Chica,2026-12-20,Licensed\n"
    )
    fp = tmp_path / "faa.csv"
    fp.write_text(csv_text, encoding="utf-8")

    doc = _sample_doc(name="ss16", family="starship", site_name="Starbase Pad, Texas")
    # Ambiguous date lookup without license number
    res_amb = ext.cross_check_external_records(doc, faa_records_path=str(fp), launch_utc="2026-12-20")
    assert res_amb.overall_status == ext.AMBIGUOUS

    # Disambiguated with faa_license -> MATCH
    res_ok = ext.cross_check_external_records(
        doc, faa_records_path=str(fp), faa_license="L-1", launch_utc="2026-12-20"
    )
    assert res_ok.overall_status == ext.MATCH


# ========================================================================
# 3. Pipeline & CLI opt-in integration
# ========================================================================

def test_pipeline_and_cli_external_check_opt_in(tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    golden_glyphs = repo_root / "data" / "glyphs" / "f9b.glyphs.csv"

    # Default run has no external_records in debug.json
    out_def = tmp_path / "def"
    pipeline.run(glyphs_csv=str(golden_glyphs), out_dir=str(out_def), family="falcon",
                 name="f9b", site="slc4e", azimuth=155.4)
    dbg_def = json.loads((out_def / "debug.json").read_text(encoding="utf-8"))
    assert "external_records" not in dbg_def

    # Opt-in GCAT run writes debug["external_records"] with MATCH
    out_ext = tmp_path / "ext"
    pipeline.run(glyphs_csv=str(golden_glyphs), out_dir=str(out_ext), family="falcon",
                 name="f9b", site="slc4e", azimuth=155.4, gcat_check=True)
    dbg_ext = json.loads((out_ext / "debug.json").read_text(encoding="utf-8"))
    assert dbg_ext["external_records"]["overall_status"] == ext.MATCH

    # Standalone CLI subcommand: clean -> 0, mismatched tag -> 3, missing -> 2
    rep = tmp_path / "ext_report.json"
    rc_ok = cli.main(["external-check", str(out_def), "--gcat-check", "-o", str(rep)])
    assert rc_ok == 0
    assert json.loads(rep.read_text(encoding="utf-8"))["overall_status"] == ext.MATCH

    rc_mis = cli.main(["external-check", str(out_def), "--gcat-check", "--launch-tag", "2026-225"])
    assert rc_mis == 3

    rc_err = cli.main(["external-check", str(tmp_path / "does_not_exist")])
    assert rc_err == 2
