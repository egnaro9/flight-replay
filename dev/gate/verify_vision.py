"""Independent vision-model transcription of random bar strips (ground truth for accuracy).
The verifier sees only the image, never the extractor output."""
import random, json, sys, re, concurrent.futures as cf
import fable
WIN = {"f9a": (857, 1397), "f9b": (759, 1289), "ss15": (2594, 3134), "ss14": (27, 567), "nrol": (908, 1448), "old23": (406, 946),
       # round 1 true holdout (drawn after the cleaning freeze, seed VSEED=20269123)
       "ss13": (14, 554), "ng25": (74, 600), "u432": (49, 589)}
import os
SEED = int(os.environ.get("VSEED","20261204"))
TAG = os.environ.get("VTAG","")
PROMPT = """Each image below is the bottom overlay strip of a SpaceX launch webcast frame. For each image, transcribe exactly what is printed, reading only the pixels (do not infer or correct).
Return ONLY a JSON object mapping the image label to an object with keys:
 "clock": the mission clock text, like "T+00:04:20" or null,
 "L1","L2": the first and second large gauge NUMBER on the LEFT half (leftmost number, then the number to its right), as strings exactly as printed (keep any decimal point, no units), or null if that gauge has no number (icon, empty, dimmed to unreadable),
 "R1","R2": the first and second gauge NUMBER in the RIGHT part of the strip (left to right among the numbers right of the centre clock), as strings, or null if absent. If a right gauge shows an engine-dot icon or a rocket picture instead of a number, that slot is null.
Gauge numbers are in circles labelled SPEED KM/H, ALTITUDE KM or G-FORCE G. Ignore small caption text. No commentary."""
def sample(name, n=int(os.environ.get("VN", "60"))):
    exclude = set()
    if TAG:
        p_ = f"out/{name}_truth.json"
        exclude = set(json.load(open(p_))["times"]) if os.path.exists(p_) else set()
    rnd = random.Random(SEED + hash(name) % 1000 if False else SEED + sum(map(ord, name)))
    lo, hi = WIN[name]
    return sorted(rnd.sample([t for t in range(lo, hi) if t not in exclude], n))
def run(name, ts, bs=10):
    batches = [ts[i:i+bs] for i in range(0, len(ts), bs)]
    def one(b):
        content = []
        for t in b:
            content.append({"type": "text", "text": f"Image label: {t}"})
            content.append(fable.img_block(f"bars/{name}/{t:05d}.png"))
        content.append({"type": "text", "text": PROMPT})
        out = fable.call([{"role": "user", "content": content}], f"verify_{name}", max_tokens=6000, thinking={"type": "adaptive"}, effort="low")
        m = re.search(r"\{.*\}", out, re.S)
        return json.loads(m.group(0))
    res = {}
    with cf.ThreadPoolExecutor(3) as ex:
        for r in ex.map(one, batches): res.update(r)
    return res
if __name__ == "__main__":
    for name in sys.argv[1:]:
        ts = sample(name)
        res = run(name, ts)
        json.dump({"times": ts, "truth": res}, open(f"out/{name}_truth{TAG}.json", "w"), indent=1)
        print(name, len(res))
