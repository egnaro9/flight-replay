"""Round 6 (C): regression subset of the hole sweep (validation/hole_sweep.py).

Ten holed runs, one per kind of silent wrong event the round 6 red team found on 162863a
(F6-1 stage 2 coverage at separation and SES-1, MECO beside a hole, stage 1 peak in a hole;
F6-2 Starship samples moved between stages across a hole at staging). Ground truth is the
unholed 162863a run, committed as events plus the readings time base in
tests/fixtures/hole_sweep_ref. Every one of these ids gave an exact wrong event at exit 0
before round 6; now none may give an exact wrong event or a lower bound above the truth.
The full 453-run sweep is run locally: python validation/hole_sweep.py --out DIR."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "tests" / "fixtures" / "hole_sweep_ref"
SUBSET = [
    "f9b__stage_sep_stage2__right_5_5",
    "f9b__stage_sep_stage2__left_5_5",
    "ng25__meco_stage1__right_5_20",
    "nrol__meco_stage1__all_5_5",
    "old23__peak_speed_stage1__right_5_20",
    "old23__stage_sep_stage2__all_30_30",
    "ss13__meco_booster__all_5_5",
    "ss14__stage_sep_ship__right_5_5",
    "ss15__meco_booster__right_20_5",
    "u432__peak_speed_stage1__all_30_30",
]

sys.path.insert(0, str(ROOT / "validation"))
import hole_sweep  # noqa: E402


@pytest.fixture(scope="module")
def sweep(tmp_path_factory):
    out = tmp_path_factory.mktemp("sweep")
    rc = hole_sweep.main(["--out", str(out), "--ref", str(REF), "--jobs", "5",
                          "--only", ",".join(SUBSET)])
    return rc, json.load(open(out / "summary.json")), out


def test_subset_ids_exist(sweep):
    hole_sweep.REF = str(REF)
    ids = {j["id"] for j in hole_sweep.jobs()}
    assert set(SUBSET) <= ids


def test_subset_runs_all_ran(sweep):
    _rc, s, _out = sweep
    assert s["counts"]["runs"] == len(SUBSET)


def test_no_wrong_event_in_subset(sweep):
    rc, s, _out = sweep
    assert s["bad"] == []
    assert s["silent_wrong_runs"] == 0
    assert rc == 0


def test_comparator_flags_exact_wrong_and_bound_above():
    hole_sweep.REF = str(REF)
    base = {(e["key"], e.get("vehicle")): e
            for e in json.load(open(REF / "nrol" / "telemetry.json"))["events"]}
    meco = dict(base[("meco", "stage1")])
    far = dict(meco, t=meco["t"] + 3)
    res = hole_sweep.compare("nrol", {"events": [far]})
    assert res[0][0] == "EXACT_WRONG"
    near = dict(meco, t=meco["t"] + 2)
    assert hole_sweep.compare("nrol", {"events": [near]})[0][0] == "exact_ok"
    off = dict(meco, value=meco["value"] * 1.011)
    assert hole_sweep.compare("nrol", {"events": [off]})[0][0] == "EXACT_WRONG"
    hi = dict(meco, value=meco["value"] * 1.002, bound="lower")
    assert hole_sweep.compare("nrol", {"events": [hi]})[0][0] == "BOUND_ABOVE_TRUTH"
    lo = dict(meco, value=meco["value"] * 0.9, bound="lower")
    assert hole_sweep.compare("nrol", {"events": [lo]})[0][0] == "bound_ok"


@pytest.mark.parametrize("jid", ["ss13__meco_booster__all_5_5", "ss14__stage_sep_ship__right_5_5",
                                 "ss15__meco_booster__right_20_5"])
def test_starship_hole_at_staging_moves_no_samples_between_stages(sweep, jid):
    """F6-2: across a hole at staging, ship readings must not enter the booster track; the run
    warns (severity at least warn)."""
    _rc, _s, out = sweep
    d = out / jid / "out"
    doc = json.load(open(d / "telemetry.json"))
    # round 7: the hole is reported through the withheld events (and any frames given to no
    # stage); the old per-track "not assigned to the booster" warning is gone with STACK_HOLE_S
    assert doc["events_withheld"] or any("given to no stage" in w for w in doc["warnings"])
    assert json.load(open(d / "debug.json"))["severity"] in ("warn", "high")
    clean = {(e["key"], e["vehicle"]): e for e in
             json.load(open(REF / jid.split("__")[0] / "telemetry.json"))["events"]}
    b = doc["vehicles"]["booster"]
    sp = [v for v, st in zip(b["speed_kmh"], b["speed_status"]) if st == "read" and v is not None]
    assert max(sp) <= clean[("peak_speed", "booster")]["value"] * 1.001
