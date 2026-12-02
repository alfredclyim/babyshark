"""Build the Y01-A yellow front layers from the verified source package.

Source videos and the reference PNG are read only. Output goes to the ignored
prepared-artwork directory and a private staging folder.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_front as yf


ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIR = Path(yf.__dict__.get("SOURCE") or "")  # replaced below
EXPECTED = {
    "yellow front-view swimming loop.mp4": "3a2abb05d61dfffcd54f4aa36db6389bed32900867ac60b2e1f40c85df3308f6",
    "yellow Side-view swimming loop 2.mp4": "43ec4ed99d4114c1be14ecba71d317976148fc0a1becead7300c5b26b2a860ed",
    "yellow Side-view swimming loop.mp4": "b142eafd50eb66f0969fa7ba0b9c8ccb80b6fa36eb67408f37ec2bc8baf04339",
    "yellow front-to-side turn.mp4": "a086938aced90b1b835afdf94349d18e6cc61844573bce4eabe8b95b6b9ab487",
    "yellow side-to-front turn.mp4": "ee20bffdee594e754d06705295975eeb8db7a00e00529b3d11712e7d7a95e13a",
    "yellow happy reaction.mp4": "b79a9f63d80d727573874b16543a89d98292b7047afc2235b96a519505ea1919",
    "yellow happy reaction 2.mp4": "77702cc8f33a2559415427fba80e73ba305878848d6b0597de470c343790ec46",
    "yellow_front_rig_reference.png": "b64732520d08f886e318a2303905de1f2b2923e1d9f9ca86ed6a5549129cfa0f",
    "yellow_side_rig_reference.png": "35c7f3700cce0eef8633082086a0fb828c7dc028e2a5ea1b1db2486224f2ab43",
}
WORKING_SCALE = 3
FRONT_VIDEO = "yellow front-view swimming loop.mp4"
SIDE_VIDEO = "yellow Side-view swimming loop 2.mp4"
FRONT_PNG = "yellow_front_rig_reference.png"
SIDE_PNG = "yellow_side_rig_reference.png"

# Top to bottom. This is the reverse of yellow_front.separate_keyed order.
# The body stays above the fin fronts so the rest pose matches the keyed frame.
# Fin fronts and their underlaps still rotate together. The free end is outside
# the body, and the underlap stays hidden behind it.
LAYER_ORDER_TOP = [
    "mouth_rest",
    "body",
    "pectoral_right_front",
    "pectoral_left_front",
    "dorsal_front",
    "pectoral_right_under",
    "pectoral_left_under",
    "dorsal_under",
]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_dir():
    import os
    env = os.environ.get("YELLOW_SOURCE_DIR")
    if env:
        return Path(env)
    return ROOT / "assets" / "source" / "yellow-video"


def verify_sources(folder):
    report = []
    for name, expected in EXPECTED.items():
        path = folder / name
        if not path.is_file():
            raise SystemExit("missing source file %s" % path)
        actual = sha256(path)
        if actual != expected:
            raise SystemExit("hash mismatch %s %s" % (name, actual))
        report.append({"file": name, "sha256": actual, "bytes": path.stat().st_size})
    return report


def frame_zero_delta(video, reference, temp):
    temp.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-frames:v", "1", str(temp)],
    )
    decoded = np.array(Image.open(temp).convert("RGB"))
    ref = np.array(Image.open(reference).convert("RGB"))
    if decoded.shape != ref.shape:
        raise SystemExit("frame shape %s != reference %s" % (decoded.shape, ref.shape))
    delta = np.abs(decoded.astype(np.int16) - ref.astype(np.int16))
    return {"max": int(delta.max()), "mean": float(delta.mean()), "shape": list(decoded.shape)}


def probe_video(path):
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,nb_frames,codec_name,pix_fmt",
            "-of", "json", str(path),
        ],
        text=True,
    )
    stream = json.loads(raw)["streams"][0]
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": stream["r_frame_rate"],
        "frames": int(stream["nb_frames"]),
        "codec": stream["codec_name"],
        "pix_fmt": stream["pix_fmt"],
    }


def save_mask(path, mask):
    yf.save_png(path, (mask.astype(np.uint8) * 255))


def label(image, text):
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, min(canvas.size[0], 8 + 7 * len(text)), 16), fill=(255, 255, 255))
    draw.text((4, 2), text, fill=(0, 0, 0))
    return canvas


def panel(rgba, box, shift=(0, 0)):
    crop = yf.masked_crop(rgba, box, 12)
    if shift != (0, 0):
        moved = np.zeros_like(crop)
        dy, dx = shift
        h, w = crop.shape[:2]
        y0, y1 = max(0, dy), min(h, h + dy)
        x0, x1 = max(0, dx), min(w, w + dx)
        sy0, sy1 = max(0, -dy), min(h, h - dy)
        sx0, sx1 = max(0, -dx), min(w, w - dx)
        moved[y0:y1, x0:x1] = crop[sy0:sy1, sx0:sx1]
        crop = moved
    board = yf.checkerboard(crop.shape[0], crop.shape[1])
    return Image.fromarray(yf.over_bg(crop, (0, 0, 0)) * 0 + yf.over_rgba_on(crop, board))


def over_rgba_on_board(rgba):
    board = yf.checkerboard(rgba.shape[0], rgba.shape[1])
    return yf.over_bg(rgba, (0, 0, 0)) if False else _over_board(rgba, board)


def _over_board(rgba, board):
    alpha = rgba[:, :, 3:4].astype(np.float32) / 255.0
    out = rgba[:, :, :3].astype(np.float32) * alpha + board.astype(np.float32) * (1.0 - alpha)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def character_box(rgba, pad=8):
    ys, xs = np.where(rgba[:, :, 3] > 0)
    return [int(xs.min()) - pad, int(ys.min()) - pad, int(xs.max() - xs.min()) + 1 + pad * 2, int(ys.max() - ys.min()) + 1 + pad * 2]


def hstack(images):
    height = max(image.height for image in images)
    width = sum(image.width for image in images)
    canvas = Image.new("RGB", (width, height), (232, 232, 232))
    x = 0
    for image in images:
        canvas.paste(image.convert("RGB"), (x, 0))
        x += image.width
    return canvas


def vstack(images):
    width = max(image.width for image in images)
    height = sum(image.height for image in images)
    canvas = Image.new("RGB", (width, height), (232, 232, 232))
    y = 0
    for image in images:
        canvas.paste(image, (0, y))
        y += image.height
    return canvas


def rgb_image(array):
    return Image.fromarray(array)


def crop_rgb(rgba, box, color):
    return Image.fromarray(yf.over_bg(yf.masked_crop(rgba, box, 0), color))


def controls_manifest():
    def slider(default, minimum, maximum, status, notes):
        return {"default": default, "min": minimum, "max": maximum, "status": status, "notes": notes}

    return {
        "FACIAL_CONTROL": {
            "MOUTH_VISIBLE": slider(100, 0, 100, "authored", "100 shows the rest mouth. 0 hides it. The mouth stays parented to the body pivot."),
            "MOUTH_INDEX": slider(0, 0, 6, "placeholder", "Only index 0 has artwork. Any other index hides the mouth. Do not treat 1-6 as visemes."),
            "EYE_LOOK_X": slider(0, -1, 1, "placeholder", "No gaze artwork in Y01-A. The slider does not move pixels."),
            "EYE_LOOK_Y": slider(0, -1, 1, "placeholder", "No gaze artwork in Y01-A."),
            "EYE_LOOK_AMOUNT": slider(0, 0, 100, "placeholder", "No gaze artwork in Y01-A."),
            "BLINK_BOTH": slider(0, 0, 100, "placeholder", "No blink artwork in Y01-A."),
            "BLINK_LEFT": slider(0, 0, 100, "placeholder", "No blink artwork in Y01-A."),
            "BLINK_RIGHT": slider(0, 0, 100, "placeholder", "No blink artwork in Y01-A."),
        },
        "FIN_CONTROL": {
            "FIN_L_ANGLE": slider(0, -12, 18, "authored", "Degrees. Positive raises the image-left fin. Tested clean near +16 and -10."),
            "FIN_R_ANGLE": slider(0, -12, 18, "authored", "Degrees. Positive raises the image-right fin."),
            "DORSAL_SWAY": slider(0, -10, 10, "authored", "Degrees. Positive moves the tip toward image-right. Tested near ±8."),
        },
        "BODY_CONTROL": {
            "BODY_X": slider(0, -80, 80, "authored", "Working-pixel offset. Positive moves image-right."),
            "BODY_Y": slider(0, -60, 60, "authored", "Working-pixel offset. Positive moves down."),
            "BODY_ROTATION": slider(0, -12, 12, "authored", "Degrees. Positive is clockwise."),
            "BODY_SCALE": slider(100, 94, 106, "authored", "Percent."),
            "BODY_SQUASH_AMOUNT": slider(0, -6, 6, "authored", "Percent added to X scale and subtracted from Y scale, on top of BODY_SCALE."),
        },
    }


def demo_keys():
    def ease(layer, slider, keys):
        return {"layer": layer, "slider": slider, "interpolation": "ease", "keys": keys}

    def hold(layer, slider, keys):
        return {"layer": layer, "slider": slider, "interpolation": "hold", "keys": keys}

    return [
        ease("FIN_CONTROL", "FIN_L_ANGLE", [[0, 0], [30, 0], [62, 16], [96, 0], [290, 0], [312, 14], [330, 0]]),
        ease("FIN_CONTROL", "FIN_R_ANGLE", [[0, 0], [100, 0], [132, 16], [166, 0], [290, 0], [314, 12], [330, 0]]),
        ease("FIN_CONTROL", "DORSAL_SWAY", [[0, 0], [170, 0], [192, 8], [214, -8], [230, 0], [300, 0], [318, 6], [330, 0]]),
        ease("BODY_CONTROL", "BODY_Y", [[0, 0], [230, 0], [252, -32], [268, 16], [290, 0], [308, -18], [330, 0]]),
        ease("BODY_CONTROL", "BODY_X", [[0, 0], [236, 0], [260, 22], [290, 0]]),
        ease("BODY_CONTROL", "BODY_ROTATION", [[0, 0], [234, 0], [258, 6], [286, -4], [300, 0]]),
        ease("BODY_CONTROL", "BODY_SQUASH_AMOUNT", [[0, 0], [244, 0], [260, 4], [286, 0], [310, 3], [330, 0]]),
        hold("FACIAL_CONTROL", "MOUTH_VISIBLE", [[0, 100], [330, 100], [331, 0], [347, 0], [348, 100], [359, 100]]),
        hold("FACIAL_CONTROL", "MOUTH_INDEX", [[0, 0], [359, 0]]),
    ]


def layer_records(native_layers, masks, pivots, native_dir, working_dir):
    observed = {
        "body": "body_observed",
        "mouth_rest": "mouth_observed",
        "dorsal_front": "dorsal_observed",
        "pectoral_left_front": "pectoral_left_observed",
        "pectoral_right_front": "pectoral_right_observed",
    }
    reconstructed = {
        "body": "body_reconstructed",
        "dorsal_under": "dorsal_reconstructed",
        "pectoral_left_under": "pectoral_left_reconstructed",
        "pectoral_right_under": "pectoral_right_reconstructed",
    }
    seam = {
        "dorsal_under": "dorsal_seam",
        "pectoral_left_under": "pectoral_left_seam",
        "pectoral_right_under": "pectoral_right_seam",
    }
    pivot_for = {
        "body": "body",
        "mouth_rest": "mouth_rest",
        "dorsal_front": "dorsal",
        "dorsal_under": "dorsal",
        "pectoral_left_front": "pectoral_left",
        "pectoral_left_under": "pectoral_left",
        "pectoral_right_front": "pectoral_right",
        "pectoral_right_under": "pectoral_right",
    }
    roles = {
        "body": "body, belly, eyes, nostrils",
        "mouth_rest": "resting pink smile",
        "dorsal_front": "visible dorsal fin",
        "dorsal_under": "hidden dorsal root underlap",
        "pectoral_left_front": "visible image-left pectoral",
        "pectoral_left_under": "hidden image-left pectoral root",
        "pectoral_right_front": "visible image-right pectoral",
        "pectoral_right_under": "hidden image-right pectoral root",
    }
    records = []
    for index, name in enumerate(LAYER_ORDER_TOP):
        layer = native_layers[name]
        alpha = layer[:, :, 3] > 0
        pivot = pivots[pivot_for[name]]
        records.append({
            "name": name,
            "role": roles[name],
            "draw_order": index,
            "file_native": str(native_dir / (name + ".png")),
            "file_working": str(working_dir / (name + ".png")),
            "pivot_native": [round(float(pivot[0]), 3), round(float(pivot[1]), 3)],
            "pivot_working": yf.scale_point(pivot, WORKING_SCALE),
            "bounds_native": yf._bbox(alpha),
            "observed_pixels": int(masks[observed[name]].sum()) if name in observed else int(masks[seam[name]].sum()) if name in seam else 0,
            "reconstructed_pixels": int(masks[reconstructed[name]].sum()) if name in reconstructed else 0,
            "seam_overlap_pixels": int(masks[seam[name]].sum()) if name in seam else 0,
        })
    return records


def rig_build(records, output_dir, footage_dir):
    by_name = {record["name"]: record for record in records}
    body_pivot = by_name["body"]["pivot_working"]
    review_anchor = [688 * WORKING_SCALE // 2, 464 * WORKING_SCALE // 2]
    fins = [
        {"null": "FIN_L", "pivot": by_name["pectoral_left_front"]["pivot_working"], "control": "FIN_L_ANGLE", "sign": -1, "min": -12, "max": 18},
        {"null": "FIN_R", "pivot": by_name["pectoral_right_front"]["pivot_working"], "control": "FIN_R_ANGLE", "sign": 1, "min": -12, "max": 18},
        {"null": "DORSAL", "pivot": by_name["dorsal_front"]["pivot_working"], "control": "DORSAL_SWAY", "sign": 1, "min": -10, "max": 10},
    ]
    parent = {
        "mouth_rest": "BODY_PIVOT",
        "body": "BODY_PIVOT",
        "pectoral_left_front": "FIN_L",
        "pectoral_left_under": "FIN_L",
        "pectoral_right_front": "FIN_R",
        "pectoral_right_under": "FIN_R",
        "dorsal_front": "DORSAL",
        "dorsal_under": "DORSAL",
    }
    return {
        "fps": 30,
        "demo_frames": 360,
        "neutral_frames": 30,
        "canvas": [688 * WORKING_SCALE, 464 * WORKING_SCALE],
        "review": {
            "width": 1920,
            "height": 1080,
            "anchor": review_anchor,
            "position": [960, 540],
            "scale": 100,
        },
        "background": [217 / 255.0, 217 / 255.0, 217 / 255.0],
        "footage_dir": str(footage_dir),
        "output_dir": str(output_dir),
        "body_pivot": body_pivot,
        "layers": [
            {
                "name": record["name"].upper(),
                "file": record["name"] + ".png",
                "pivot": record["pivot_working"],
                "parent": parent[record["name"]],
            }
            for record in records
        ],
        "fins": fins,
        "body_ranges": {
            "BODY_X": [-80, 80],
            "BODY_Y": [-60, 60],
            "BODY_ROTATION": [-12, 12],
            "BODY_SCALE": [94, 106],
            "BODY_SQUASH_AMOUNT": [-6, 6],
        },
        "demo_keys": demo_keys(),
        "sliders": controls_manifest(),
    }


def write_reports(report_dir, keyed, composite, mouth_off, layers, masks, box):
    report_dir.mkdir(parents=True, exist_ok=True)
    colors = {
        "white": (255, 255, 255),
        "black": (0, 0, 0),
        "midgray": (128, 128, 128),
        "lightgray": (217, 217, 217),
    }
    strips = []
    for name, color in colors.items():
        image = crop_rgb(composite, box, color)
        image = label(image, name)
        strips.append(image)
        yf.save_png(report_dir / ("neutral_" + name + ".png"), yf.over_bg(composite, color))
    yf.save_png(report_dir / "neutral_transparent.png", composite)
    yf.save_png(report_dir / "keyed_transparent.png", keyed)
    comparison = vstack([
        hstack([
            label(Image.fromarray(_over_board(yf.masked_crop(keyed, box, 0), yf.checkerboard(*yf.masked_crop(keyed, box, 0).shape[:2]))), "keyed"),
            label(Image.fromarray(_over_board(yf.masked_crop(composite, box, 0), yf.checkerboard(*yf.masked_crop(composite, box, 0).shape[:2]))), "composite"),
            label(Image.fromarray(yf.over_bg(yf.masked_crop(mouth_off, box, 0), (217, 217, 217))), "mouth off"),
        ]),
        hstack(strips),
    ])
    comparison.save(report_dir / "neutral_comparison.png")

    # Zero RGB error is black. Reconstructed regions are drawn so the plate is readable.
    heat = np.zeros(keyed.shape[:2] + (3,), np.uint8)
    heat[masks["body_reconstructed"]] = (80, 80, 220)
    heat[masks["dorsal_reconstructed"]] = (220, 60, 60)
    heat[masks["pectoral_left_reconstructed"]] = (60, 90, 220)
    heat[masks["pectoral_right_reconstructed"]] = (60, 160, 220)
    rgb_delta = np.abs(composite[:, :, :3].astype(np.int16) - keyed[:, :, :3].astype(np.int16)).max(axis=2)
    heat[rgb_delta > 0] = (255, 0, 0)
    Image.fromarray(heat).save(report_dir / "error_heatmap.png")

    mouth_box = yf._bbox(masks["mouth_observed"])
    mouth_pair = hstack([
        label(Image.fromarray(yf.over_bg(yf.magnify(yf.masked_crop(composite, mouth_box, 16), 4), (230, 230, 230))), "mouth on 4x"),
        label(Image.fromarray(yf.over_bg(yf.magnify(yf.masked_crop(mouth_off, mouth_box, 16), 4), (230, 230, 230))), "mouth off 4x"),
    ])
    full_pair = hstack([
        label(crop_rgb(composite, box, (217, 217, 217)), "mouth on"),
        label(crop_rgb(mouth_off, box, (217, 217, 217)), "mouth off"),
    ])
    vstack([full_pair, mouth_pair]).save(report_dir / "mouth_on_off.png")

    dorsal_box = yf._bbox(masks["dorsal_observed"])
    fin_box = yf._bbox(masks["pectoral_left_observed"])
    dark = (keyed[:, :, 0] < 45) & (keyed[:, :, 1] < 45) & (keyed[:, :, 2] < 70) & (keyed[:, :, 3] > 200)
    eye_box = yf._bbox(dark)
    crops = hstack([
        label(Image.fromarray(yf.magnify(yf.masked_crop(composite, eye_box, 10), 3)), "eyes 3x"),
        label(Image.fromarray(yf.magnify(yf.over_bg(yf.masked_crop(composite, mouth_box, 8), (230, 230, 230)), 3)), "smile 3x"),
        label(Image.fromarray(yf.magnify(yf.over_bg(yf.masked_crop(composite, dorsal_box, 8), (230, 230, 230)), 3)), "dorsal 3x"),
        label(Image.fromarray(yf.magnify(yf.over_bg(yf.masked_crop(composite, fin_box, 8), (180, 180, 180)), 3)), "fin 3x"),
    ])
    crops.save(report_dir / "crops_eye_smile_dorsal_fin.png")

    rest_panels = []
    moved_panels = []
    for name in LAYER_ORDER_TOP:
        rest = Image.fromarray(_over_board(yf.masked_crop(layers[name], box, 0), yf.checkerboard(*yf.masked_crop(layers[name], box, 0).shape[:2])))
        shifted = np.roll(np.roll(layers[name], 28, axis=1), -18, axis=0)
        moved = Image.fromarray(_over_board(yf.masked_crop(shifted, box, 0), yf.checkerboard(*yf.masked_crop(shifted, box, 0).shape[:2])))
        rest_panels.append(label(rest, name))
        moved_panels.append(label(moved, name + " moved"))
    rows = []
    for start in range(0, len(rest_panels), 4):
        rows.append(hstack(rest_panels[start:start + 4]))
        rows.append(hstack(moved_panels[start:start + 4]))
    vstack(rows).save(report_dir / "layer_contact_sheet.png")
    return {"eye_bounds": eye_box, "mouth_bounds": mouth_box, "dorsal_bounds": dorsal_box, "fin_bounds": fin_box}


def main():
    folder = source_dir()
    prepared = ROOT / "assets" / "prepared" / "yellow" / "front"
    staging = ROOT / "output" / "Y01-A.staging"
    native_dir = prepared / "native"
    working_dir = prepared / "working"
    mask_dir = native_dir / "masks"
    report_dir = staging / "reports"
    for path in (native_dir, working_dir, mask_dir, report_dir, staging / "renders"):
        path.mkdir(parents=True, exist_ok=True)

    before = {name: sha256(folder / name) for name in EXPECTED}
    sources = verify_sources(folder)
    videos = {name: probe_video(folder / name) for name in EXPECTED if name.endswith(".mp4")}
    for spec in videos.values():
        if spec["width"] != 688 or spec["height"] != 464 or spec["frames"] != 145 or spec["fps"] != "24/1":
            raise SystemExit("unexpected video spec %s" % spec)
    front_delta = frame_zero_delta(folder / FRONT_VIDEO, folder / FRONT_PNG, staging / "reports" / "_front0.png")
    side_delta = frame_zero_delta(folder / SIDE_VIDEO, folder / SIDE_PNG, staging / "reports" / "_side0.png")
    if front_delta["max"] > 2 or side_delta["max"] > 2:
        raise SystemExit("reference frame does not match video frame 0: %s %s" % (front_delta, side_delta))
    (staging / "reports" / "_front0.png").unlink()
    (staging / "reports" / "_side0.png").unlink()

    reference = folder / FRONT_PNG
    shutil.copy2(reference, native_dir / "reference_unmodified.png")
    rgb = yf.load_rgb(reference)
    keyed, key_report = yf.key_green(rgb)
    if key_report["opaque_rgb_changed"] or key_report["solid_source_lost"]:
        raise SystemExit("key changed solid pixels %s" % key_report)
    separated = yf.separate_keyed(keyed)
    delta = np.abs(separated["composite"].astype(np.int16) - keyed.astype(np.int16))
    if int(delta.max()) != 0:
        raise SystemExit("mouth-on composite is not exact: max %s" % int(delta.max()))
    off_layers = dict(separated["layers"])
    off_layers["mouth_rest"] = np.zeros_like(off_layers["mouth_rest"])
    mouth_off = yf.composite_layers(off_layers, separated["order"])
    mouth_mask = separated["masks"]["mouth_observed"]
    if yf.pink_residual_count(mouth_off, mouth_mask) != 0:
        raise SystemExit("mouth-off still contains pink inside the mouth mask")
    outside = ~separated["masks"]["body_reconstructed"]
    outside_delta = np.abs(mouth_off.astype(np.int16) - keyed.astype(np.int16))
    if int(outside_delta[outside].max()) != 0:
        raise SystemExit("mouth-off changed pixels outside the reconstructed belly")

    yf.save_png(native_dir / "keyed_full.png", keyed)
    yf.save_png(native_dir / "composite_mouth_on.png", separated["composite"])
    yf.save_png(native_dir / "composite_mouth_off.png", mouth_off)
    for name, layer in separated["layers"].items():
        yf.save_png(native_dir / (name + ".png"), layer)
    for name, mask in separated["masks"].items():
        save_mask(mask_dir / (name + ".png"), mask)

    working_layers = {}
    for name, layer in separated["layers"].items():
        scaled = yf.upscale_rgba(layer, WORKING_SCALE)
        working_layers[name] = scaled
        yf.save_png(working_dir / (name + ".png"), scaled)
    working_composite = yf.composite_layers(working_layers, separated["order"])
    yf.save_png(working_dir / "composite_mouth_on.png", working_composite)
    working_off_layers = dict(working_layers)
    working_off_layers["mouth_rest"] = np.zeros_like(working_layers["mouth_rest"])
    yf.save_png(working_dir / "composite_mouth_off.png", yf.composite_layers(working_off_layers, separated["order"]))

    records = layer_records(separated["layers"], separated["masks"], separated["pivots"], native_dir, working_dir)
    metrics = yf.neutral_metrics(keyed, separated["composite"], np.zeros(keyed.shape[:2], bool))
    box = character_box(keyed, 6)
    # character_box already padded and may go negative; clamp via masked_crop later. Rebuild a safe box.
    ys, xs = np.where(keyed[:, :, 3] > 0)
    box = [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]
    crops = write_reports(report_dir, keyed, separated["composite"], mouth_off, separated["layers"], separated["masks"], box)
    manifest = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-A",
        "native_canvas": [int(keyed.shape[1]), int(keyed.shape[0])],
        "working_scale": WORKING_SCALE,
        "working_canvas": [int(keyed.shape[1] * WORKING_SCALE), int(keyed.shape[0] * WORKING_SCALE)],
        "interpolation": "premultiplied Lanczos x3 via Pillow. This does not recover source detail. The character on the reference is about %d x %d pixels." % (box[2], box[3]),
        "source_reference": FRONT_PNG,
        "source_hashes": sources,
        "frame_zero_vs_reference": {"front": front_delta, "side_loop_2": side_delta},
        "video_probe": videos,
        "key": key_report,
        "circle": separated["circle"],
        "layers": records,
        "draw_order_top_to_bottom": LAYER_ORDER_TOP,
        "composite_order_bottom_to_top": list(separated["order"]),
        "controls": controls_manifest(),
        "placeholders": ["MOUTH_INDEX other than 0", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"],
        "kept_on_body": {
            "eyes": "Whites, iris, and highlights stay on the body. The sclera fades into the yellow head over a few pixels, so a cut would duplicate that edge.",
            "nostrils": "Small dark marks stay on the head. They do not need a separate control in Y01-A.",
            "eye_dark_bounds": crops["eye_bounds"],
        },
        "not_in_this_rig": [
            "Tail and lower fins are not visible in the front rest pose and were not invented from the side view.",
            "The front swim clip shows small upper side fins in later frames. They are hidden in the frame-0 rest pose and are not part of this rig.",
            "Seven mouth shapes, gaze, blink, singing, and dance are later milestones.",
        ],
        "metrics_native_mouth_on": metrics,
        "mouth_off_pink_pixels_in_mask": 0,
        "reconstruction": {
            "mouth": "Navier-Stokes inpaint from the surrounding belly, only inside the pink smile mask. Hidden while the rest mouth is on.",
            "fin_underlap": "26px of fin-root color extended under the opaque body, plus a 2px opaque seam copy of the fin edge. Hidden at rest.",
            "occluded_pixels": "Underlap and the mouth-off belly are inferred from neighboring observed pixels. They are not a photograph of hidden geometry.",
        },
        "add_mouth_shape": "Paint a new full-canvas PNG at the working size, registered to the same pixels as mouth_rest.png. Import it into YB_ART_MASTER, parent it to BODY_PIVOT, and give it the same anchor and position as MOUTH_REST. Extend the mouth opacity expression so MOUTH_INDEX N shows that layer and hides the others. Do not nudge the layer to find the smile.",
        "character_bounds_native": box,
    }
    yf.write_json(prepared / "layer_manifest.json", manifest)
    yf.write_json(staging / "layer_manifest.json", manifest)
    build = rig_build(records, staging, working_dir)
    yf.write_json(prepared / "rig_build.json", build)
    yf.write_json(staging / "rig_build.json", build)
    after = {name: sha256(folder / name) for name in EXPECTED}
    if after != before:
        raise SystemExit("source package changed during prepare")
    summary = {
        "status": "layers_ready",
        "character_bounds_native": box,
        "metrics": metrics,
        "key": key_report,
        "circle": separated["circle"],
        "pivots_working": {record["name"]: record["pivot_working"] for record in records},
        "frame_zero": {"front": front_delta, "side": side_delta},
    }
    yf.write_json(staging / "reports" / "prepare_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
