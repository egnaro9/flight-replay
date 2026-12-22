import json, sys, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from video_t_s import add_column, load_manifest
site = Path(sys.argv[1]); backup = Path(sys.argv[2]) if len(sys.argv) > 2 else None
n = 0
for p in sorted((site / "flights").glob("*/telemetry.csv")):
    fid = p.parent.name
    tel = json.loads((site / "data" / f"{fid}.json").read_text(encoding="utf-8"))
    if backup:
        b = backup / fid; b.mkdir(parents=True, exist_ok=True)
        if not (b / "telemetry.csv").exists(): shutil.copy2(p, b / "telemetry.csv")
    src = (backup / fid / "telemetry.csv") if backup else p
    txt = src.read_bytes().decode("utf-8")
    out = add_column(txt, tel, load_manifest(site, fid))
    p.write_bytes(out.encode("utf-8"))
    n += 1
print("updated", n)
