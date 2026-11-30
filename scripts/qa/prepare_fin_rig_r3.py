#!/usr/bin/env python3
"""Crop the exact fin plates and write the rig description After Effects reads."""
import json
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FOOT = ROOT / "output/BS01-B01-R3/footage"
PAD = 300

SPECS = [
    {"id": "FIN_L", "control_angle": "FIN_L_ANGLE", "control_bend": "FIN_L_BEND", "control_flex": "FIN_L_FLEX",
     "image_side": "left", "anatomical_side": "right", "role": "pectoral", "angle_sign": 1, "bend_sign": 1,
     "angle": [-12, 16], "bend": [-22, 22], "flex": [-14, 14]},
    {"id": "LOWER_FIN_R", "control_angle": "LOWER_FIN_R", "control_bend": None, "control_flex": None,
     "image_side": "right", "anatomical_side": "left", "role": "lower", "angle_sign": -1, "bend_sign": 1,
     "angle": [-8, 10], "bend": [-12, 12], "flex": [0, 0], "bend_from_angle": 0.45},
    {"id": "LOWER_FIN_L", "control_angle": "LOWER_FIN_L", "control_bend": None, "control_flex": None,
     "image_side": "left", "anatomical_side": "right", "role": "lower", "angle_sign": 1, "bend_sign": 1,
     "angle": [-8, 10], "bend": [-12, 12], "flex": [0, 0], "bend_from_angle": 0.45},
    {"id": "FIN_R", "control_angle": "FIN_R_ANGLE", "control_bend": "FIN_R_BEND", "control_flex": "FIN_R_FLEX",
     "image_side": "right", "anatomical_side": "left", "role": "pectoral", "angle_sign": -1, "bend_sign": -1,
     "angle": [-12, 16], "bend": [-22, 22], "flex": [-14, 14]},
    {"id": "DORSAL", "control_angle": "DORSAL_SWAY", "control_bend": None, "control_flex": None,
     "image_side": "center", "anatomical_side": "dorsal", "role": "dorsal", "angle_sign": 1, "bend_sign": 1,
     "angle": [-6, 6], "bend": [-8, 8], "flex": [0, 0], "bend_from_angle": 0.7},
]


def main():
    plate = np.array(Image.open(FOOT / "body_plate.png").convert("RGBA"))
    cover = plate[:, :, 3] == 255
    out = FOOT / "crops"
    out.mkdir(exist_ok=True)
    fins = []
    for spec in SPECS:
        fin = np.array(Image.open(FOOT / f"{spec['id']}.png").convert("RGBA"))
        alpha = fin[:, :, 3] > 0
        visible = alpha & ~cover
        hidden = alpha & cover
        ys, xs = np.where(visible)
        hy, hx = np.where(hidden)
        deep = np.array([hx[np.argmax((hx - xs.mean()) ** 2 + (hy - ys.mean()) ** 2)],
                         hy[np.argmax((hx - xs.mean()) ** 2 + (hy - ys.mean()) ** 2)]]) if len(hx) else np.array([xs.mean(), ys.mean()])
        # Emergence: visible pixels nearest the buried root.
        dist = (xs - deep[0]) ** 2 + (ys - deep[1]) ** 2
        take = np.argsort(dist)[:max(40, len(dist) // 30)]
        pivot = np.array([xs[take].mean(), ys[take].mean()])
        tip_i = np.argmax((xs - pivot[0]) ** 2 + (ys - pivot[1]) ** 2)
        tip = np.array([float(xs[tip_i]), float(ys[tip_i])])
        x0 = max(0, int(xs.min()) - PAD)
        y0 = max(0, int(ys.min()) - PAD)
        # Include the buried root in the crop.
        if len(hx):
            x0 = max(0, min(x0, int(hx.min()) - 40))
            y0 = max(0, min(y0, int(hy.min()) - 40))
        x1 = min(fin.shape[1], max(int(xs.max()), int(hx.max()) if len(hx) else 0) + PAD + 1)
        y1 = min(fin.shape[0], max(int(ys.max()), int(hy.max()) if len(hy) else 0) + PAD + 1)
        Image.fromarray(fin[y0:y1, x0:x1]).save(out / f"{spec['id']}.png")
        entry = dict(spec)
        entry.update({
            "crop_origin": [x0, y0],
            "crop_size": [x1 - x0, y1 - y0],
            "pivot": [round(float(pivot[0]), 2), round(float(pivot[1]), 2)],
            "tip": [round(float(tip[0]), 2), round(float(tip[1]), 2)],
            "pivot_in_crop": [round(float(pivot[0] - x0), 2), round(float(pivot[1] - y0), 2)],
            "tip_in_crop": [round(float(tip[0] - x0), 2), round(float(tip[1] - y0), 2)],
            "visible_pixels": int(visible.sum()),
            "hidden_root_pixels": int(hidden.sum()),
        })
        fins.append(entry)
        print(spec["id"], "pivot", entry["pivot"], "tip", entry["tip"], "crop", entry["crop_origin"], entry["crop_size"])
    rig = {
        "canvas": [2400, 1600],
        "coordinate_system": "pixels, x right, y down, origin at the top-left of the 2400x1600 art",
        "deformation": "Root rotation on the static fin. CC Bend It (Render Prestart = Bend) on a duplicate when bend or flex is nonzero. Effect is fully hidden at zero so the neutral plate is unchanged.",
        "review_scale_percent": 94,
        "review_position": [993.4, 587.5],
        "fins": fins,
    }
    (FOOT / "rig.json").write_text(json.dumps(rig, indent=2) + "\n")
    print("wrote", FOOT / "rig.json")


if __name__ == "__main__":
    main()
