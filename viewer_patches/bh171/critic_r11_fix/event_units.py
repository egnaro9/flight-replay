
def r11_event_unit(e):
    """Determine an event unit from its quantity and verify it against the adjacent source text."""
    import re as _re
    import math as _math
    val = e.get("value")
    if val is None or not isinstance(val, (int, float)) or isinstance(val, bool):
        return None
    if not _math.isfinite(val):
        raise ValueError(f"Non-finite event value: {e!r}")
    key = str(e.get("key") or "").lower()
    label = str(e.get("label") or "").lower()
    source = str(e.get("method") or "")
    pattern = _re.compile(r"(?<![\w.])([-+]?\d[\d,]*(?:\.\d+)?)\s*(km/h|km/s|m/s|mph|ft/s|kPa|N/cm\^2|km|ft)(?![\w/^])")
    quantities = []
    for m in pattern.finditer(source):
        n = float(m[1].replace(",", ""))
        u = m[2]
        if u in ("km/h", "km/s", "m/s", "mph", "ft/s"):
            unit = "km/h"
            n *= {"km/h": 1, "km/s": 3600, "m/s": 3.6, "mph": 1.609344, "ft/s": 1.09728}[u]
        elif u in ("kPa", "N/cm^2"):
            unit = "kPa"
            n *= 10 if u == "N/cm^2" else 1
        else:
            unit = "km"
            n *= 0.0003048 if u == "ft" else 1
        if abs(n - float(val)) <= max(2.0 if unit == "km/h" else 0.1, abs(float(val)) * 0.003):
            quantities.append((unit, u, abs(n-float(val))))

    matched = {u for u, _, _ in quantities}
    if key == "max_q" or label == "max q" or "dynamic pressure" in label:
        unit = "kPa"
    elif key == "apogee" or any(w in label for w in ("apex", "apogee", "altitude", "height")):
        unit = "km"
    elif key == "orbit_ins":
        if "km/h" in matched and "km" not in matched:
            unit = "km/h"
        elif "km" in matched and "km/h" not in matched:
            unit = "km"
        elif e.get("unit"):
            unit = e["unit"]
        elif float(val) > 2000:
            # Known NASA orbital insertion entries above 2,000 are speeds, checked against flight data.
            unit = "km/h"
        else:
            raise ValueError(f"Cannot determine orbital insertion unit: {e!r}")
    elif key in ("meco", "seco", "stage_sep", "s1_ceco", "s2_sep", "srb_sep", "las_sep",
                 "s2_ceco_early", "s2_eng2_cutoff"):
        unit = "km/h"
    elif e.get("unit"):
        unit = e["unit"]
    elif len(matched) == 1:
        unit = next(iter(matched))
    else:
        raise ValueError(f"Cannot determine unit for event: {e!r}")

    if e.get("unit") and e["unit"] != unit:
        raise ValueError(f"Event unit {e['unit']!r} conflicts with {unit!r}: {e!r}")
    if matched and unit not in matched:
        raise ValueError(f"Event unit {unit!r} conflicts with source text {source!r}: {e!r}")
    return unit


def r11_event_value(e):
    val = e.get("value")
    if val is None:
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{val:,.1f} {r11_event_unit(e)}"
    return str(val)
