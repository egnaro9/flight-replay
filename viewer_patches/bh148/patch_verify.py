p='verify_stage_bh148.py'
s=open(p).read()
old='''    check(g is None or re.fullmatch(r"\\d{4}-[A-Z]?\\d{3}", str(g)) is not None, f"{s} GCAT tag {g}")'''
assert old in s, 'anchor'
new='''    # Starship flight tests are listed in GCAT with a letter suffix (for example 2023-F05, 2025-U04), not a catalog number.
    _gcat_ok = g is None or re.fullmatch(r"\\d{4}-[A-Z]?\\d{3}", str(g)) is not None or (m.get("family") == "starship" and re.fullmatch(r"\\d{4}-[FU]\\d{2}", str(g)) is not None)
    check(_gcat_ok, f"{s} GCAT tag {g}")'''
s=s.replace(old,new)
s=s.replace('"""Verify an assembled next stage tree against its base. Read only."""','"""Verify an assembled next stage tree against its base. Read only.\nCopy of new_launches/verify_stage.py for the Starship Flights 1 to 8 partial merge: accepts GCAT Starship\nletter-suffix tags, and checks the added partial labels, partial metadata and starship baseline exclusion."""')
extra='''
# Added partial replays: labels, partial metadata, and exclusion from the starship family baseline.
_cat_html = open(S + "flights/index.html", encoding="utf-8").read()
for s_ in added:
    d_ = json.load(open(S + "data/" + s_ + ".json")); m_ = d_["meta"]
    ie = next((e for e in idx if e["name"] == s_), {})
    check(ie.get("family") == "starship" and ie.get("partial_replay") is True and ie.get("verification_label") == "Partial Replay" and bool(ie.get("partial_note")) and isinstance(ie.get("partial_gaps"), list) and len(ie["partial_gaps"]) > 0, f"{s_} index entry starship Partial Replay with partial_note and partial_gaps")
    check(m_.get("partial_replay") is True and bool(m_.get("partial_note")) and bool(m_.get("partial_gaps")), f"{s_} data meta partial_replay, partial_note, partial_gaps")
    check(s_ in ap and ap[s_].get("verification_status") == "partial_replay" and ap[s_].get("verification_label") == "Partial Replay" and ap[s_].get("partial_replay") is True and bool(ap[s_].get("partial_note")), f"{s_} API entry labeled Partial Replay")
    an_ = d_.get("anomalies") or {}
    check(an_.get("in_baseline") is False and "partial_replay" in (an_.get("incomplete") or []), f"{s_} excluded from family baseline")
    pg = open(S + "flights/" + s_ + "/index.html", encoding="utf-8").read()
    check("partial-note" in pg and "Partial Replay" in pg, f"{s_} report page has Partial Replay callout")
    _card = re.search(r'<article class="card" data-id="' + s_ + r'"[^>]*>.*?</article>', _cat_html, flags=re.S)
    check(bool(_card) and 'data-vehicle="starship"' in _card.group(0) and 'data-status="partial_replay"' in _card.group(0), f"{s_} catalog card present and labeled partial")
base_star = [e["name"] for e in base_idx if e.get("family") == "starship"]
bl_bad = []
for s_ in base_star:
    dd_ = json.load(open(S + "data/" + s_ + ".json"))
    for f_ in (dd_.get("anomalies") or {}).get("flags", []) or []:
        if any(n_ in set(added) for n_ in (f_.get("baseline_names") or [])):
            bl_bad.append(s_)
    if not filecmp.cmp(S + "data/" + s_ + ".json", B + "data/" + s_ + ".json", shallow=False):
        bl_bad.append(s_ + " changed")
check(not bl_bad, f"existing starship flights unchanged and no added partial in their baseline ({base_star}, bad: {bl_bad})")
part_csv_bad = [e["name"] for e in partial_base if os.path.exists(B + "flights/" + e["name"] + "/telemetry.csv") and not filecmp.cmp(S + "flights/" + e["name"] + "/telemetry.csv", B + "flights/" + e["name"] + "/telemetry.csv", shallow=False)]
check(not part_csv_bad, f"partial replay CSV files byte-identical to base (bad: {part_csv_bad})")
nasa_bad = []
for e in base_idx:
    if e.get("family") in ("saturnv", "sls"):
        for p_ in ("data/" + e["file"], "flights/" + e["name"] + "/index.html", "flights/" + e["name"] + "/telemetry.csv"):
            if os.path.exists(B + p_) and not (os.path.exists(S + p_) and filecmp.cmp(S + p_, B + p_, shallow=False)):
                nasa_bad.append(p_)
check(not nasa_bad, f"NASA flight-report files byte-identical to base (bad: {nasa_bad})")
check(os.path.exists(S + "functions/api/feedback.js") and filecmp.cmp(S + "functions/api/feedback.js", B + "functions/api/feedback.js", shallow=False), "functions/api/feedback.js preserved")
'''
anchor='print(f"base flight data files changed:'
assert anchor in s
s=s.replace(anchor, extra + anchor, 1)
open(p,'w').write(s)
print('patched')
