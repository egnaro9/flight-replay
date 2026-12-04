=== REPLACE FUNCTION: flightreplay/anomaly.py attach ===
FROZEN_SHA256 = "aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192"


def attach(doc, name, path=None, warns=None, expected_sha256=FROZEN_SHA256):
    """Assess doc against the frozen file, store doc["anomalies"], append warnings.

    Never raises because of the thresholds file. If the file is missing, does
    not match the frozen sha256, or cannot be read or assessed, the result has
    status "unavailable" with a reason and no flags are computed. Otherwise
    status is "flagged", "incomplete" or "ok". Pass expected_sha256=None to
    skip the hash check (for tests). Does not change severity on its own.
    """
    path = default_thresholds_path() if path is None else os.fspath(path)
    base = os.path.basename(path)

    def unavailable(reason, status, digest=None):
        return {
            "status": "unavailable",
            "reason": reason,
            "flags": [],
            "incomplete": [{"status": status, "flight": name}],
            "ok": False,
            "thresholds_sha256": digest,
        }

    def fmt_time(value):
        try:
            return _fmt_t(value)
        except Exception:
            return str(value)

    def describe(item):
        if not isinstance(item, dict):
            return str(item)
        parts = []
        if item.get("kind") is not None:
            parts.append(str(item["kind"]))
        if item.get("status") is not None:
            parts.append(str(item["status"]))
        if item.get("key") is not None:
            parts.append(str(item["key"]))
        elif item.get("quantity") is not None:
            parts.append(str(item["quantity"]))
        if item.get("vehicle") is not None:
            parts.append("vehicle " + str(item["vehicle"]))
        if item.get("t") is not None:
            parts.append("at " + fmt_time(item["t"]))
        elif item.get("t0") is not None and item.get("t1") is not None:
            parts.append(fmt_time(item["t0"]) + ".." + fmt_time(item["t1"]))
        elif item.get("gap") is not None:
            gap = item["gap"]
            if isinstance(gap, (list, tuple)) and len(gap) == 2:
                parts.append("gap " + fmt_time(gap[0]) + ".." + fmt_time(gap[1]))
            else:
                parts.append("gap " + fmt_time(gap))
        return " ".join(parts) if parts else "unknown"

    digest = None
    if not os.path.isfile(path):
        result = unavailable("thresholds file not found: %s" % base, "no_thresholds")
    else:
        try:
            digest = sha256_file(path)
            if expected_sha256 is not None and digest.lower() != expected_sha256.lower():
                result = unavailable(
                    "thresholds file %s has sha256 %s but the frozen file is %s; "
                    "anomaly flags not computed"
                    % (base, digest[:12], expected_sha256[:12]),
                    "thresholds_mismatch",
                    digest,
                )
            else:
                th = load_thresholds(path)
                result = assess(doc, name, th)
                result["thresholds_sha256"] = digest
                if result.get("flags"):
                    result["status"] = "flagged"
                elif result.get("incomplete"):
                    result["status"] = "incomplete"
                else:
                    result["status"] = "ok"
        except Exception as exc:
            result = unavailable(
                "thresholds file %s could not be read: %s: %s"
                % (base, type(exc).__name__, exc),
                "thresholds_unreadable",
                digest,
            )

    doc["anomalies"] = result
    if warns is not None:
        if result["status"] == "unavailable":
            warns.append("anomaly flags unavailable: %s" % result["reason"])
        else:
            warns.extend(flag_warning(f) for f in result.get("flags") or [])
            for item in result.get("incomplete") or []:
                warns.append("anomaly check not assessed: " + describe(item))
    return result