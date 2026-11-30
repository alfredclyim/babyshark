#!/usr/bin/env python3
"""Build pixel-exact front-view fin plates from Illustrator isolations.

The Illustrator export must already exist in output/BS01-B01-R3/staging_export.
Visible fin pixels are copied from the facial eye-backing plate so a zero-control
composite matches that plate. Hidden fin roots stay on the fin layers, under the body.
"""
from pathlib import Path
import json
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "output/BS01-B01-R3/staging_export"
PROMOTE = ROOT / "output/BS01-B01-R3/footage"
EYE = ROOT / "output/BS01-B01-R2-R2A/eye_backing.png"
BODY = ROOT / "output/BS01-B01/body_0.png"

FINS = [
    # front to back matches Illustrator page-item order (lower index in front)
    {"id": "FIN_L", "file": "pectoral_image_left", "without": "without_pectoral_image_left",
     "image_side": "left", "anatomical_side": "right", "role": "pectoral",
     "angle": [-14, 18], "bend": [-28, 28], "flex": [-16, 16]},
    {"id": "LOWER_FIN_R", "file": "lower_image_right", "without": "without_lower_image_right",
     "image_side": "right", "anatomical_side": "left", "role": "lower",
     "angle": [-10, 12], "bend": [-16, 16], "flex": [0, 0]},
    {"id": "LOWER_FIN_L", "file": "lower_image_left", "without": "without_lower_image_left",
     "image_side": "left", "anatomical_side": "right", "role": "lower",
     "angle": [-10, 12], "bend": [-16, 16], "flex": [0, 0]},
    {"id": "FIN_R", "file": "pectoral_image_right", "without": "without_pectoral_image_right",
     "image_side": "right", "anatomical_side": "left", "role": "pectoral",
     "angle": [-14, 18], "bend": [-28, 28], "flex": [-16, 16]},
    {"id": "DORSAL", "file": "dorsal", "without": "without_dorsal",
     "image_side": "center", "anatomical_side": "dorsal", "role": "dorsal",
     "angle": [-7, 7], "bend": [-12, 12], "flex": [0, 0]},
]


def load(path):
    return np.array(Image.open(path).convert("RGBA"))


def save(path, array):
    Image.fromarray(array, "RGBA").save(path)


def centroid(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return [float(xs.mean()), float(ys.mean())]


def farthest(mask, origin):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    d = (xs - origin[0]) ** 2 + (ys - origin[1]) ** 2
    i = int(np.argmax(d))
    return [float(xs[i]), float(ys[i])]


def nearest_opaque(mask, point):
    ys, xs = np.where(mask)
    d = (xs - point[0]) ** 2 + (ys - point[1]) ** 2
    i = int(np.argmin(d))
    return [float(xs[i]), float(ys[i])]


def main():
    eye = load(EYE)
    body = load(BODY)
    full = load(STAGE / "full_body.png")
    if full.shape != body.shape or np.any(full != body):
        raise SystemExit("Illustrator full_body export does not match body_0.png")
    if np.any((eye[:, :, 3] != body[:, :, 3])):
        raise SystemExit("eye backing alpha differs from body_0")
    PROMOTE.mkdir(parents=True, exist_ok=True)
    claimed = np.zeros(eye.shape[:2], dtype=bool)
    body_plate = eye.copy()
    report = {"canvas": [2400, 1600], "coordinate_system": "pixels, x right, y down, origin top-left of the 2400x1600 plate", "fins": {}}
    layers = {}
    for spec in FINS:
        isolated = load(STAGE / f"{spec['file']}.png")
        removed = load(STAGE / f"{spec['without']}.png")
        visible = np.any(full != removed, axis=2)
        would_show = (isolated[:, :, 3] > 0) & (body[:, :, 3] < 255)
        show = (visible | would_show) & ~claimed
        claimed |= show
        fin = isolated.copy()
        fin[show] = eye[show]
        # Drop isolated fragments that belong to a fin already claimed, so edges are not painted twice.
        fin[claimed & ~show] = 0
        body_plate[show] = 0
        hidden = (fin[:, :, 3] > 16) & (body[:, :, 3] == 255) & ~show
        attach = hidden.copy()
        # Keep the attachment band near the exposed fin so the pivot sits at the body edge.
        if show.any() and hidden.any():
            from scipy import ndimage
            near = ndimage.binary_dilation(show, iterations=18)
            band = hidden & near
            if int(band.sum()) > 30:
                attach = band
        pivot = centroid(attach) or centroid(hidden) or centroid(show)
        tip = farthest(show, pivot)
        deep = farthest(hidden, tip) if hidden.any() else pivot
        axis = np.array(tip) - np.array(pivot)
        norm = float(np.hypot(axis[0], axis[1])) or 1.0
        direction = (axis / norm).tolist()
        perp = np.array([-axis[1], axis[0]], dtype=float)
        if perp[1] > 0:
            perp = -perp
        perp_n = float(np.hypot(perp[0], perp[1])) or 1.0
        perp = (perp / perp_n).tolist()
        # Positive rotation is clockwise and is flipped per fin so positive angle lifts the tip.
        lift_sign = -1 if spec["image_side"] == "right" else 1
        if spec["role"] == "dorsal":
            lift_sign = 1
        entry = {
            "source_mesh": spec["file"],
            "image_side": spec["image_side"],
            "anatomical_side": spec["anatomical_side"],
            "role": spec["role"],
            "pivot": [round(pivot[0], 2), round(pivot[1], 2)],
            "tip": [round(tip[0], 2), round(tip[1], 2)],
            "deep_root": [round(deep[0], 2), round(deep[1], 2)],
            "axis": [round(direction[0], 4), round(direction[1], 4)],
            "up_perpendicular": [round(perp[0], 4), round(perp[1], 4)],
            "angle_sign": lift_sign,
            "ranges": {"angle": spec["angle"], "bend": spec["bend"], "flex": spec["flex"]},
            "visible_pixels": int(show.sum()),
            "hidden_root_pixels": int(hidden.sum()),
        }
        report["fins"][spec["id"]] = entry
        layers[spec["id"]] = fin
        save(PROMOTE / f"{spec['id']}.png", fin)
        print(spec["id"], "pivot", entry["pivot"], "tip", entry["tip"], "visible", entry["visible_pixels"], "hidden", entry["hidden_root_pixels"])
    save(PROMOTE / "body_plate.png", body_plate)
    # Straight-alpha composite, front plate over fins from back to front.
    comp = np.zeros_like(eye)
    for spec in reversed(FINS):
        src = layers[spec["id"]].astype(np.float32)
        dst = comp.astype(np.float32)
        sa = src[:, :, 3:4] / 255.0
        da = dst[:, :, 3:4] / 255.0
        out_a = sa + da * (1 - sa)
        rgb = src[:, :, :3] * sa + dst[:, :, :3] * da * (1 - sa)
        out = np.zeros_like(src)
        mask = out_a[:, :, 0] > 1e-8
        out[mask, :3] = rgb[mask] / out_a[mask]
        out[:, :, 3:4] = out_a * 255.0
        comp = np.clip(np.round(out), 0, 255).astype(np.uint8)
    src = body_plate.astype(np.float32)
    dst = comp.astype(np.float32)
    sa = src[:, :, 3:4] / 255.0
    da = dst[:, :, 3:4] / 255.0
    out_a = sa + da * (1 - sa)
    rgb = src[:, :, :3] * sa + dst[:, :, :3] * da * (1 - sa)
    out = np.zeros_like(src)
    mask = out_a[:, :, 0] > 1e-8
    out[mask, :3] = rgb[mask] / out_a[mask]
    out[:, :, 3:4] = out_a * 255.0
    comp = np.clip(np.round(out), 0, 255).astype(np.uint8)
    diff = np.any(comp != eye, axis=2)
    report["neutral_reconstruction_changed_pixels"] = int(diff.sum())
    report["neutral_reconstruction_max_channel"] = int(np.max(np.abs(comp.astype(np.int16) - eye.astype(np.int16)))) if diff.any() else 0
    (PROMOTE / "pivots.json").write_text(json.dumps(report, indent=2) + "\n")
    print("reconstruction changed", report["neutral_reconstruction_changed_pixels"], "max", report["neutral_reconstruction_max_channel"])
    if report["neutral_reconstruction_changed_pixels"]:
        ys, xs = np.where(diff)
        print("diff bbox", int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


if __name__ == "__main__":
    main()
