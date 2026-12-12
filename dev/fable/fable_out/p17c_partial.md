=== EDIT: flightreplay/anomaly.py ===
<<<<<<< OLD
PROFILE_MIN_COVER = 0.9
=======
MODELLED_BAND_SECONDS = {("starship", "ship", "alt_km"): (139, 424)}   # frozen band seconds fitted on modelled ss13/ss15 altitude (see BUILD_LOG round 6)
PROFILE_MIN_COVER = 0.9
>>>>>>> NEW

=== EDIT: flightreplay/anomaly.py ===
<<<<<<< OLD
            band = {int(r["t"]): r for r in rows if r.get("n", 0) >= 2}
            series = _series(doc, vehicle, q)
=======
            band = {int(r["t"]): r for r in rows if r.get("n", 0) >= 2}
            modelled = MODELLED_BAND_SECONDS.get((fam, vehicle, q))
            if modelled is not None:
                lo, hi = modelled
                removed = [t for t in band if lo <= t <= hi]
                for t in removed:
                    del band[t]
                if removed:
                    incomplete.append({
                        "kind": "profile", "status": "band_modelled", "flight": name,
                        "vehicle": vehicle, "quantity": q,
                        "t0": lo, "t1": hi,
                        "baseline_names": names,
                    })
            series = _series(doc, vehicle, q)
>>>>>>> NEW