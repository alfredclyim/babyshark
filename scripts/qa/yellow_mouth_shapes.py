"""Yellow front mouth shapes for Y01-B1.

Index 0 is the accepted R2 rest smile and is never repainted here. Indices
1-6 are hand-authored raster curves. They use the measured smile parabola,
the observed pink palette, and the white belly as a hard boundary. They are
not traced from Blue artwork and they are not a generative redraw.
"""

from __future__ import annotations

import math

import cv2
import numpy as np


CANVAS = (1392, 2064)  # height, width
CENTER_X = 1031.5
HALF_WIDTH = 129.5  # observed smile, x = 902..1161
AA = 1.2

# Observed stroke colors on mouth_rest, top highlight to lower core.
LIP_HI = np.array([214.0, 126.0, 158.0], np.float32)
LIP_LO = np.array([186.0, 70.0, 106.0], np.float32)
CAV_LT = np.array([184.0, 86.0, 116.0], np.float32)
CAV_DK = np.array([156.0, 52.0, 84.0], np.float32)

# JS Math.round: halves go toward +infinity.
# -0.5 -> 0, 0.5 -> 1, 2.5 -> 3, 6.5 -> 7, -1.5 -> -1.


def js_round(value):
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        return value
    return float(math.floor(value + 0.5))


def mouth_opacity(index, mouth_index, visible):
    """Opacity for one mouth layer.

    MOUTH_VISIBLE below 50 hides every mouth. Otherwise the index is rounded
    with JavaScript Math.round. A rounded value outside 0..6 hides every
    mouth. Exactly one layer is at 100 for every other finite value.
    """
    index = int(index)
    if float(visible) < 50.0:
        return 0
    rounded = js_round(mouth_index)
    if math.isnan(rounded) or math.isinf(rounded):
        return 0
    if rounded < 0.0 or rounded > 6.0:
        return 0
    return 100 if int(rounded) == index else 0


MOUTH_CLASSES = (
    {
        "index": 0,
        "semantic": "closed rest smile",
        "origin": "observed",
        "file": "mouth_00.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["silence", "rest", "closed approach"],
        "evidence": "Byte copy of the R2 mouth_rest layer. The front reference and the front swim loop show this same closed pink smile.",
    },
    {
        "index": 1,
        "semantic": "wide open",
        "origin": "authored",
        "file": "mouth_01.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["wide open vowel", "aa-like large aperture"],
        "evidence": "No open mouth appears in the source clips. Wide aperture drawn inside the smile footprint, darker pink cavity, no teeth.",
    },
    {
        "index": 2,
        "semantic": "rounded O",
        "origin": "authored",
        "file": "mouth_02.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["rounded vowel", "oh or oo-like"],
        "evidence": "Authored oval lip ring centered on the smile. The source has no rounded mouth.",
    },
    {
        "index": 3,
        "semantic": "narrow slit",
        "origin": "authored",
        "file": "mouth_03.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["narrow vowel", "thin consonant channel"],
        "evidence": "Authored thin opening along the smile curve. Used for an E-like or consonant slit, not a copied Blue shape.",
    },
    {
        "index": 4,
        "semantic": "small closed consonant",
        "origin": "authored",
        "file": "mouth_04.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["pressed closure", "bilabial consonant"],
        "evidence": "Shorter closed smile, corners still up. A small articulation, not a sad or downturned face. The source has no separate consonant pose.",
    },
    {
        "index": 5,
        "semantic": "medium cheerful smile",
        "origin": "authored",
        "file": "mouth_05.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["medium open smile", "eh-like"],
        "evidence": "Authored opening between the rest smile and the wide mouth. Same pink, same anchor.",
    },
    {
        "index": 6,
        "semantic": "tall open A",
        "origin": "authored",
        "file": "mouth_06.png",
        "teeth": False,
        "tongue": False,
        "approximate_phoneme_coverage": ["tall open vowel", "ah-like"],
        "evidence": "Authored taller, narrower opening than the wide mouth. No teeth. The source does not show this shape.",
    },
)


def belly_masks(body):
    """Largest lavender-white belly component, plus a 2px eroded core.

    Eye whites are separate components and are not part of the mouth boundary.
    The lower belly is shaded, so a pure-white threshold would cut the smile.
    """
    rgb = body[:, :, :3].astype(np.int16)
    alpha = body[:, :, 3]
    light = (alpha > 200) & (rgb[:, :, 2] > 165) & (rgb[:, :, 2] + 20 >= rgb[:, :, 0]) & (rgb[:, :, 1] > 150)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(light.astype(np.uint8), 8)
    if count <= 1:
        raise ValueError("belly mask is empty")
    label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    belly = labels == label
    core = cv2.erode(belly.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    return belly, core


def _curve(y_center, y_corner, width, samples=161):
    half = HALF_WIDTH * float(width)
    u = np.linspace(-1.0, 1.0, samples)
    x = CENTER_X + u * half
    y = float(y_center) - (float(y_center) - float(y_corner)) * (u * u)
    radius = None
    return np.stack([x, y], axis=1), u


def _radii(u, radius_center, radius_end):
    return float(radius_end) + (float(radius_center) - float(radius_end)) * (1.0 - u * u)


def _stroke(xx, yy, pts, radii):
    best = np.full(xx.shape, 1e9, np.float32)
    best_r = np.ones(xx.shape, np.float32)
    for i in range(len(pts) - 1):
        x0, y0 = float(pts[i, 0]), float(pts[i, 1])
        x1, y1 = float(pts[i + 1, 0]), float(pts[i + 1, 1])
        r0 = float(radii[i])
        r1 = float(radii[i + 1])
        dx = x1 - x0
        dy = y1 - y0
        denom = dx * dx + dy * dy
        if denom < 1e-6:
            t = np.zeros(xx.shape, np.float32)
            dist = np.hypot(xx - x0, yy - y0)
        else:
            t = ((xx - x0) * dx + (yy - y0) * dy) / denom
            np.clip(t, 0.0, 1.0, out=t)
            dist = np.hypot(xx - (x0 + t * dx), yy - (y0 + t * dy))
        closer = dist < best
        best = np.where(closer, dist, best)
        best_r = np.where(closer, r0 + (r1 - r0) * t, best_r)
    coverage = np.clip((best_r - best) / AA + 0.5, 0.0, 1.0).astype(np.float32)
    return coverage


def _empty():
    return np.zeros((CANVAS[0], CANVAS[1], 4), np.float32)


def _lip_color(yy, y0, y1):
    span = max(1.0, float(y1) - float(y0))
    t = np.clip((yy - float(y0)) / span, 0.0, 1.0)[..., None]
    return LIP_HI * (1.0 - t) + LIP_LO * t


def _composite(base_rgb, base_a, rgb, coverage):
    cover = coverage[..., None]
    out_rgb = rgb * cover + base_rgb * (1.0 - cover)
    out_a = coverage + base_a * (1.0 - coverage)
    return out_rgb, out_a


def _paint_band(spec, cavity):
    height, width = CANVAS
    # Evaluate only the belly neighborhood. The rest of the canvas stays clear.
    x0, x1 = 860, 1220
    y0, y1 = 860, 1045
    xs = np.arange(x0, x1, dtype=np.float32) + 0.5
    ys = np.arange(y0, y1, dtype=np.float32) + 0.5
    xx, yy = np.meshgrid(xs, ys)
    rgb = np.zeros(xx.shape + (3,), np.float32)
    alpha = np.zeros(xx.shape, np.float32)
    lower = spec["lower"]
    pts, u = _curve(lower["y_center"], lower["y_corner"], lower["width"])
    rad = _radii(u, lower["radius_center"], lower["radius_end"])
    if cavity and "upper" in spec:
        upper = spec["upper"]
        up_pts, up_u = _curve(upper["y_center"], upper["y_corner"], upper["width"])
        up_rad = _radii(up_u, upper["radius_center"], upper["radius_end"])
        inner_up = up_pts.copy()
        inner_up[:, 1] = up_pts[:, 1] + up_rad
        inner_lo = pts.copy()
        inner_lo[:, 1] = pts[:, 1] - rad
        poly = np.vstack([inner_up, inner_lo[::-1]])
        mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
        local = np.round(poly - np.array([x0, y0])).astype(np.int32)
        cv2.fillPoly(mask, [local], 255)
        # Soften the cavity edge by a one-pixel blur of the mask, then the lip covers it.
        soft = cv2.GaussianBlur(mask, (0, 0), 0.8).astype(np.float32) / 255.0
        t = np.clip((yy - (y0 + 8)) / 80.0, 0.0, 1.0)[..., None]
        cav = CAV_DK * (1.0 - t) + CAV_LT * t
        rgb, alpha = _composite(rgb, alpha, cav, soft)
        up_cov = _stroke(xx, yy, up_pts, up_rad)
        rgb, alpha = _composite(rgb, alpha, _lip_color(yy, up_pts[:, 1].min() - 8, pts[:, 1].max() + 4), up_cov)
    cov = _stroke(xx, yy, pts, rad)
    rgb, alpha = _composite(rgb, alpha, _lip_color(yy, pts[:, 1].min() - 6, pts[:, 1].max() + 6), cov)
    canvas = _empty()
    patch = canvas[y0:y1, x0:x1]
    patch[:, :, :3] = rgb
    patch[:, :, 3] = alpha
    return canvas


def _paint_oval(spec):
    height, width = CANVAS
    x0, x1 = 860, 1220
    y0, y1 = 860, 1045
    xs = np.arange(x0, x1, dtype=np.float32) + 0.5
    ys = np.arange(y0, y1, dtype=np.float32) + 0.5
    xx, yy = np.meshgrid(xs, ys)
    cx = float(spec["cx"])
    cy = float(spec["cy"])
    rx = float(spec["rx"])
    ry = float(spec["ry"])
    thick = float(spec["thickness"])
    rix = max(4.0, rx - thick)
    riy = max(4.0, ry - thick)
    n_out = np.hypot((xx - cx) / rx, (yy - cy) / ry)
    n_in = np.hypot((xx - cx) / rix, (yy - cy) / riy)
    scale = min(rx, ry)
    cov_out = np.clip((1.0 - n_out) * scale / AA + 0.5, 0.0, 1.0)
    cov_hole = np.clip((n_in - 1.0) * scale / AA + 0.5, 0.0, 1.0)
    lip = (cov_out * cov_hole).astype(np.float32)
    cav = np.clip((1.0 - n_in) * scale / AA + 0.5, 0.0, 1.0).astype(np.float32)
    t = np.clip((yy - (cy - ry)) / max(1.0, 2.0 * ry), 0.0, 1.0)[..., None]
    rgb = np.zeros(xx.shape + (3,), np.float32)
    alpha = np.zeros(xx.shape, np.float32)
    rgb, alpha = _composite(rgb, alpha, CAV_DK * (1.0 - t) + CAV_LT * t, cav)
    rgb, alpha = _composite(rgb, alpha, _lip_color(yy, cy - ry, cy + ry), lip)
    canvas = _empty()
    patch = canvas[y0:y1, x0:x1]
    patch[:, :, :3] = rgb
    patch[:, :, 3] = alpha
    return canvas


def _clip_to_belly(canvas, belly, core):
    alpha = canvas[:, :, 3]
    solid = alpha > 0.78
    fringe = alpha > 0.04
    outside_core = int((solid & ~core).sum())
    outside_belly = int((fringe & ~belly).sum())
    if outside_core or outside_belly:
        canvas = canvas.copy()
        canvas[:, :, 3] = np.where(belly, canvas[:, :, 3], 0.0)
        # Zeroing is only a backstop. Callers treat a non-zero count as a failed shape.
    return canvas, outside_core, outside_belly


def _to_uint8(canvas):
    alpha = np.clip(canvas[:, :, 3], 0.0, 1.0)
    rgb = np.clip(canvas[:, :, :3], 0.0, 255.0)
    # Straight alpha. Edge pixels keep the lip color, so the fringe is not pale.
    out = np.zeros((canvas.shape[0], canvas.shape[1], 4), np.uint8)
    visible = alpha > 0.004
    out[visible, :3] = np.round(rgb[visible]).astype(np.uint8)
    out[:, :, 3] = np.round(alpha * 255.0).astype(np.uint8)
    return out


def authored_shapes():
    """Parameter blocks for indices 1-6. Index 0 is the copied rest PNG."""
    return {
        1: {
            "kind": "band",
            "cavity": True,
            "lower": {"y_center": 999, "y_corner": 954, "width": 0.98, "radius_center": 8.5, "radius_end": 6.5},
            "upper": {"y_center": 922, "y_corner": 952, "width": 0.98, "radius_center": 8.0, "radius_end": 6.5},
        },
        2: {"kind": "oval", "cx": CENTER_X, "cy": 980, "rx": 46, "ry": 34, "thickness": 12},
        3: {
            "kind": "band",
            "cavity": True,
            "lower": {"y_center": 996, "y_corner": 954, "width": 0.92, "radius_center": 6.2, "radius_end": 4.5},
            "upper": {"y_center": 978, "y_corner": 952, "width": 0.92, "radius_center": 5.8, "radius_end": 4.5},
        },
        4: {
            "kind": "band",
            "cavity": False,
            "lower": {"y_center": 982, "y_corner": 958, "width": 0.56, "radius_center": 9.0, "radius_end": 5.5},
        },
        5: {
            "kind": "band",
            "cavity": True,
            "lower": {"y_center": 998, "y_corner": 954, "width": 0.94, "radius_center": 8.0, "radius_end": 6.0},
            "upper": {"y_center": 956, "y_corner": 952, "width": 0.94, "radius_center": 7.5, "radius_end": 6.0},
        },
        6: {"kind": "oval", "cx": CENTER_X, "cy": 970, "rx": 36, "ry": 50, "thickness": 11},
    }


def paint_authored(body):
    """Return uint8 RGBA canvases for indices 1-6, plus clip counts."""
    if body.shape[0] != CANVAS[0] or body.shape[1] != CANVAS[1]:
        raise ValueError("body canvas is %s, expected %s" % (body.shape, CANVAS))
    belly, core = belly_masks(body)
    painted = {}
    report = {}
    for index, spec in authored_shapes().items():
        if spec["kind"] == "oval":
            canvas = _paint_oval(spec)
        else:
            canvas = _paint_band(spec, spec["cavity"])
        canvas, outside_core, outside_belly = _clip_to_belly(canvas, belly, core)
        image = _to_uint8(canvas)
        painted[index] = image
        report[index] = {
            "outside_core": outside_core,
            "outside_belly": outside_belly,
            "opaque": int((image[:, :, 3] > 16).sum()),
            "pale": pale_count(image),
        }
    return painted, report


def pale_count(rgba):
    alpha = rgba[:, :, 3] > 16
    rgb = rgba[:, :, :3].astype(np.int16)
    pale = alpha & (rgb[:, :, 0] > 210) & (rgb[:, :, 1] > 200) & (rgb[:, :, 2] > 200)
    return int(pale.sum())


def mask_of(rgba, threshold=16):
    return rgba[:, :, 3] > threshold


def bbox_of(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]


def iou(a, b):
    inter = int((a & b).sum())
    union = int((a | b).sum())
    if union == 0:
        return 1.0
    return inter / float(union)


FPS = 30
DEMO_FRAMES = 450  # 15.0 seconds


def _add(keys, frame, value):
    if keys and keys[-1][0] == frame:
        keys[-1][1] = value
        return
    if keys and frame < keys[-1][0]:
        raise ValueError("keys must increase")
    keys.append([int(frame), value])


def demo_timeline():
    """Diagnostic holds, then a fast discrete rhythm with body and fin motion.

    Mouth keys are holds. Body and fin keys ease. Nothing here is a Baby Shark
    verse or a Blue B1 song transfer.
    """
    mouth = []
    visible = []
    for index in range(7):
        _add(mouth, index * 30, index)
    _add(visible, 0, 100)
    _add(visible, 210, 0)   # mouth off after the seven poses
    _add(mouth, 234, 0)
    _add(visible, 234, 100)  # rest restored before the rhythm
    pattern = [
        (0, 4), (5, 4), (1, 6), (6, 4), (2, 6), (3, 4), (4, 4), (0, 4),
        (1, 4), (5, 4), (6, 4), (2, 4), (0, 4), (3, 4), (1, 4), (6, 4),
        (5, 4), (2, 4), (4, 4), (0, 4), (1, 4), (6, 6), (3, 4), (5, 4),
        (0, 4), (2, 4), (6, 4), (1, 4), (4, 4), (5, 4), (3, 4), (0, 4),
        (6, 6), (2, 4), (1, 4), (5, 4), (0, 4), (3, 4), (6, 4), (2, 4),
        (1, 4), (0, 4), (4, 4), (5, 4),
    ]
    if sum(length for _index, length in pattern) != 184:
        raise RuntimeError("rhythm length %s" % sum(length for _index, length in pattern))
    frame = 250
    for index, length in pattern:
        _add(mouth, frame, index)
        frame += length
    if frame != 434:
        raise RuntimeError("rhythm ended at %s" % frame)
    _add(visible, 434, 0)
    _add(mouth, 442, 0)
    _add(visible, 442, 100)
    _add(mouth, 449, 0)
    _add(visible, 449, 100)

    def ease(pairs):
        keys = []
        for item in pairs:
            _add(keys, item[0], item[1])
        return keys

    keys = [
        {"layer": "FACIAL_CONTROL", "slider": "MOUTH_INDEX", "interpolation": "hold", "keys": mouth},
        {"layer": "FACIAL_CONTROL", "slider": "MOUTH_VISIBLE", "interpolation": "hold", "keys": visible},
        {"layer": "FIN_CONTROL", "slider": "FIN_L_ANGLE", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (292, 14), (332, 0), (372, 12), (428, 0), (449, 0),
        ])},
        {"layer": "FIN_CONTROL", "slider": "FIN_R_ANGLE", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (312, 16), (360, 0), (400, 10), (430, 0), (449, 0),
        ])},
        {"layer": "FIN_CONTROL", "slider": "DORSAL_SWAY", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (304, 8), (348, -6), (396, 4), (430, 0), (449, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_Y", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (296, -28), (336, 14), (376, -10), (428, 0), (449, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_X", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (324, 20), (388, -8), (430, 0), (449, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_ROTATION", "interpolation": "ease", "keys": ease([
            (0, 0), (250, 0), (316, 5), (372, -4), (428, 0), (449, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_SCALE", "interpolation": "ease", "keys": ease([
            (0, 100), (250, 100), (308, 102), (364, 98), (424, 100), (449, 100),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_SQUASH_AMOUNT", "interpolation": "ease", "keys": ease([
            (0, 0), (449, 0),
        ])},
    ]
    return {
        "fps": FPS,
        "demo_frames": DEMO_FRAMES,
        "diagnostic_end_frame": 250,
        "keys": keys,
    }


def validate_mapping(mapping):
    if mapping.get("character") != "yellow_baby_shark":
        raise ValueError("character")
    if mapping.get("stage") != "Y01-B1":
        raise ValueError("stage")
    mouths = mapping.get("mouths")
    if not isinstance(mouths, list) or len(mouths) != 7:
        raise ValueError("seven mouths required")
    for expected, mouth in enumerate(mouths):
        if int(mouth["index"]) != expected:
            raise ValueError("index order")
        if mouth["origin"] not in ("observed", "authored"):
            raise ValueError("origin")
        if expected == 0 and mouth["origin"] != "observed":
            raise ValueError("index 0 must be the observed rest smile")
        if expected != 0 and mouth["origin"] != "authored":
            raise ValueError("new mouths must be marked authored")
        if mouth.get("teeth") or mouth.get("tongue"):
            raise ValueError("teeth and tongue are not supported by the source")
        if not mouth.get("semantic") or not mouth.get("file"):
            raise ValueError("semantic and file")
    policy = mapping.get("invalid_index_policy") or ""
    if "Math.round" not in policy or "50" not in policy:
        raise ValueError("invalid index policy")
    return True


INVALID_INDEX_POLICY = (
    "MOUTH_VISIBLE below 50 hides every mouth and shows the R2 mouth-off belly. "
    "Otherwise MOUTH_INDEX is rounded with JavaScript Math.round, which sends halves toward +infinity "
    "(0.5 becomes 1, 6.5 becomes 7, -0.5 becomes 0). "
    "A rounded value outside 0..6 hides every mouth. "
    "Every other finite value shows exactly one mouth at opacity 100. "
    "Demo mouth keys are holds, so the rhythm does not blend indices."
)
