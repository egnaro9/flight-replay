```python
"""extract.py: read the SpaceX Falcon 9 webcast telemetry overlay into a CSV.

Usage: python extract.py VIDEO OUT.csv --t0 0 --t1 600 --step 1 --crops DIR
"""
import argparse
import copy
import csv
import json
import math
import os
import re
import sys

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

REF_W, REF_H = 1920.0, 1080.0
MARGIN = 4      # px of extra crop margin at 1080p
SCALE = 3       # cubic upscale factor
PAD = 30        # white border in px after upscaling
MIN_RANGE = 40  # grayscale range below which a ROI is treated as empty
# OCR look-alikes for the minus sign (em dash, en dash, CJK "one", underscore)
DASHES = ("\u2014", "\u2013", "\u4e00", "_")


def _frac(x0, x1, y0, y1):
    return [x0 / REF_W, x1 / REF_W, y0 / REF_H, y1 / REF_H]


DEFAULT_CONFIG = {
    "boxes": {
        "clock": _frac(860, 1085, 972, 1025),
        "speed_l": _frac(70, 200, 975, 1025),
        "alt_l": _frac(250, 355, 975, 1025),
        "speed_r": _frac(1535, 1660, 975, 1025),
        "alt_r": _frac(1720, 1805, 975, 1025),
        "g": _frac(1600, 1720, 980, 1035),
        "label_r": _frac(1480, 1860, 930, 1080),
        "bar": _frac(0, 1920, 930, 1080),
    },
    # values above these are rejected as impossible (km/h, g)
    "limits": {"speed": 45000, "g": 9.9},
}

FIELDS = ["speed_l", "alt_l", "speed_r", "alt_r", "g"]
COLS = (["video_t", "clock_s", "clock_conf", "layout"] + FIELDS
        + [f + "_conf" for f in FIELDS] + [f + "_raw" for f in FIELDS]
        + ["clock_raw", "label_raw"])


def load_config(path=None):
    """Return the default config, overridden by the JSON file at path if given."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            user = json.load(fh)
        for key, val in user.items():
            if isinstance(val, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(val)
            else:
                cfg[key] = val
    return cfg


def _crop(frame, box_frac, margin=0):
    h, w = frame.shape[:2]
    m = int(round(margin * h / REF_H))
    x0 = max(0, int(round(box_frac[0] * w)) - m)
    x1 = min(w, int(round(box_frac[1] * w)) + m)
    y0 = max(0, int(round(box_frac[2] * h)) - m)
    y1 = min(h, int(round(box_frac[3] * h)) + m)
    return frame[y0:y1, x0:x1]


def _parse(raw, kind):
    """Parse OCR text for the given kind; return None when it is not clean."""
    if kind == "text":
        return raw.upper()
    s = raw.upper().replace(" ", "").replace(",", "")
    if kind == "int":
        return int(s) if re.fullmatch(r"0|[1-9]\d{0,4}", s) else None
    if kind == "dec":
        return float(s) if re.fullmatch(r"(0|[1-9]\d{0,4})(\.\d)?", s) else None
    if kind == "clock":
        for ch in DASHES:
            s = s.replace(ch, "-")
        s = re.sub(r"[.;]", ":", s)
        m = re.fullmatch(r"T([+-])(\d\d):?(\d\d):?(\d\d)", s)
        if not m:
            return None
        hh, mm, ss = int(m.group(2)), int(m.group(3)), int(m.group(4))
        if mm > 59 or ss > 59:
            return None
        secs = hh * 3600 + mm * 60 + ss
        return -secs if m.group(1) == "-" else secs
    raise ValueError("unknown kind: %r" % kind)


def read_roi(ocr, frame, box_frac, kind):
    """OCR one ROI. kind in {"int","dec","clock","text"}.

    Returns (value or None, confidence, raw_text). Confidence is the lowest
    RapidOCR score among the text pieces found, even if the parse is rejected.
    """
    crop = _crop(frame, box_frac, MARGIN)
    if crop.size == 0:
        return None, 0.0, ""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    if int(gray.max()) - int(gray.min()) < MIN_RANGE:
        return None, 0.0, ""  # flat region, nothing to read
    gray = cv2.resize(gray, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
    if kind == "text":
        img = 255 - gray  # small labels: keep grey levels, just invert
    else:
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        img = 255 - bw    # black digits on white
    img = cv2.copyMakeBorder(img, PAD, PAD, PAD, PAD, cv2.BORDER_CONSTANT, value=255)
    result, _ = ocr(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
    if not result:
        return None, 0.0, ""
    items = sorted(result, key=lambda r: min(p[0] for p in r[0]))  # left to right
    raw = " ".join(str(r[1]) for r in items)
    conf = min(float(r[2]) for r in items)
    return _parse(raw, kind), conf, raw


def _layout(label_text):
    t = re.sub(r"[^A-Z0-9]", "", label_text.upper())
    if "FORCE" in t:
        return "A"
    if "STAGE2" in t or "SPEED" in t:
        return "B"
    return "none"


def _field(ocr, frame, cfg, name, row):
    kind = "int" if name.startswith("speed") else "dec"
    val, conf, raw = read_roi(ocr, frame, cfg["boxes"][name], kind)
    limit = cfg.get("limits", {}).get(name.split("_")[0])
    if val is not None and limit is not None and val > limit:
        val = None
    row[name] = "" if val is None else val
    row[name + "_conf"] = round(conf, 3)
    row[name + "_raw"] = raw


def extract_video(video_path, out_csv, t_start, t_end, step=1.0, config=None,
                  crops_dir=None):
    """Sample the video every `step` seconds and write one CSV row per sample."""
    cfg = config if config is not None else load_config(None)
    boxes = cfg["boxes"]
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise IOError("cannot open video: %s" % video_path)
    if crops_dir:
        os.makedirs(crops_dir, exist_ok=True)
    ocr = RapidOCR()
    n = int(math.floor((t_end - t_start) / step + 1e-9)) + 1
    offsets = []
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLS)
        writer.writeheader()
        for i in range(max(n, 0)):
            t = round(t_start + i * step, 3)
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            row = dict.fromkeys(COLS, "")
            row["video_t"] = t
            row["layout"] = "none"
            if ok and frame is not None:
                if crops_dir:
                    name = "%09.2f.png" % t
                    cv2.imwrite(os.path.join(crops_dir, name), _crop(frame, boxes["bar"]))
                clock, cconf, craw = read_roi(ocr, frame, boxes["clock"], "clock")
                row["clock_s"] = "" if clock is None else clock
                row["clock_conf"] = round(cconf, 3)
                row["clock_raw"] = craw
                label, _, _ = read_roi(ocr, frame, boxes["label_r"], "text")
                row["label_raw"] = label or ""
                layout = _layout(label or "")
                row["layout"] = layout
                if layout != "none" or clock is not None:
                    _field(ocr, frame, cfg, "speed_l", row)
                    _field(ocr, frame, cfg, "alt_l", row)
                if layout == "A":
                    _field(ocr, frame, cfg, "g", row)
                elif layout == "B":
                    _field(ocr, frame, cfg, "speed_r", row)
                    _field(ocr, frame, cfg, "alt_r", row)
                if clock is not None:
                    offsets.append(t - clock)
            else:
                print("t=%.2f: frame read failed" % t, file=sys.stderr)
            writer.writerow(row)
            fh.flush()
            if i % 20 == 0:
                print("sample %d/%d t=%.2f clock=%s layout=%s" % (
                    i + 1, n, t, row["clock_s"], row["layout"]), file=sys.stderr)
    cap.release()
    if offsets:
        med = float(np.median(offsets))
        bad = sum(1 for o in offsets if abs(o - med) > 1.5)
        print("seek check: clock read in %d/%d samples, median(video_t - clock_s)"
              "=%.2f s, %d samples deviate by more than 1.5 s" % (
                  len(offsets), n, med, bad), file=sys.stderr)
    else:
        print("seek check: clock never read, check the boxes", file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract SpaceX webcast telemetry")
    ap.add_argument("video")
    ap.add_argument("out_csv")
    ap.add_argument("--t0", type=float, default=0.0, help="start time in video, s")
    ap.add_argument("--t1", type=float, default=None, help="end time in video, s")
    ap.add_argument("--step", type=float, default=1.0, help="sampling step, s")
    ap.add_argument("--crops", default=None, help="directory for bottom bar PNGs")
    ap.add_argument("--config", default=None, help="JSON config overriding defaults")
    args = ap.parse_args(argv)
    t1 = args.t1
    if t1 is None:
        cap = cv2.VideoCapture(args.video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        t1 = max(0.0, cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps - 1.0)
        cap.release()
    extract_video(args.video, args.out_csv, args.t0, t1, step=args.step,
                  config=load_config(args.config), crops_dir=args.crops)


if __name__ == "__main__":
    main()
```

- **Not run:** I have not run this against a video, so the boxes and OCR behaviour are untested on real frames.
- **One OCR variant:** I followed the size limit, so there is one preprocessing path and one OCR call per ROI, not the two variants from item 2. Washed-out frames give None with the raw text kept in `*_raw`.
- **Boxes I guessed:** `g` is its own box (x 1600-1720, y 980-1035), because the right speed box would cut off a number at x 1620-1700. `label_r` is wider than you specified (x 1480-1860, y 930-1080) so it catches the label and the "STAGE 2" caption wherever they sit. Both are in the config.
- **Layout rule:** "FORCE" in the label strip gives A, "STAGE2" or "SPEED" gives B, otherwise none. The left speed and altitude are still read when layout is none but the clock parsed, so a failed label read does not lose data.
- **Strict parsing:** the clock needs "T", a sign and six digits; numbers with leading zeros, stray letters, speed above 45000 or g above 9.9 are rejected. No O-to-0 style fixes are applied, so expect some avoidable None values; the confidence is reported even when the parse is rejected.
- **Seeking and extras:** seeking uses `CAP_PROP_POS_MSEC` only. A stderr summary at the end reports the median of `video_t - clock_s` and how many samples deviate by more than 1.5 s (holds and cutaways will also show up there). I added two columns at the end, `clock_raw` and `label_raw`. OCR is sequential, at up to 6 calls per sample.