"""Refined Yellow mouth art for indices 1, 2, 5 and 6.

Y01-B1-R1 repaints only those four mouths. Index 0 is still the observed
R2 rest smile. Indices 3 and 4 stay the Y01-B1 drawings. Nothing here is
traced from the source clips: those clips have no open mouth, no teeth and
no tongue. The new drawings are local curves with straight-alpha coverage.

Shading follows the rest smile. The closed smile is lighter along its top
edge and darker along its bottom edge. Open lips keep that top-to-bottom
pink and add a soft roundness from an upper light. The interior is a darker
recess, not a second flat pink outline.
"""

from __future__ import annotations

import numpy as np
import cv2

import yellow_mouth_shapes as mouths


CANVAS = mouths.CANVAS
CENTER_X = mouths.CENTER_X
SCALE = 3
REVISED = (1, 2, 5, 6)
PRESERVED = (0, 3, 4)

# Observed rest-smile pink, top highlight to lower edge.
LIP_HI = np.array([212.0, 124.0, 156.0], np.float32)
LIP_LO = np.array([190.0, 69.0, 106.0], np.float32)
# Recessed interior. Darker than the lip, still the same pink family.
CAV_UPPER = np.array([92.0, 26.0, 44.0], np.float32)
CAV_LOWER = np.array([158.0, 62.0, 90.0], np.float32)

LIGHT = np.array([-0.18, -1.0], np.float32)
LIGHT = LIGHT / np.linalg.norm(LIGHT)

# Local window. The rest of the canvas stays clear.
WINDOW = (860, 880, 1260, 1100)  # x0, y0, x1, y1


def revised_shapes():
    """Authored geometry for the four revised mouths.

    Coordinates are working-canvas pixels. The smile anchor is the same
    center used by the rest smile. Thickness is the lip ribbon, not a
    stroke stacked on a flat fill.
    """
    return {
        1: {
            "kind": "smile",
            "half": 114.0,
            "upper_inner": {"y_center": 966.0, "y_corner": 952.0},
            "lower_inner": {"y_center": 1042.0, "y_corner": 960.0},
            "upper_thick": {"center": 7.8, "end": 3.4},
            "lower_thick": {"center": 10.0, "end": 3.6},
        },
        2: {
            "kind": "rounded",
            "cx": CENTER_X,
            "cy": 996.0,
            "outer_rx": 57.0,
            "outer_ry": 51.0,
            "inner_rx": 49.5,
            "inner_ry": 44.0,
            "inner_dy": -1.4,
            "n_outer": 2.35,
            "n_inner": 2.08,
            "outer_wave": 0.04,
            "inner_wave": 0.01,
        },
        5: {
            "kind": "smile",
            "half": 112.0,
            "upper_inner": {"y_center": 986.0, "y_corner": 952.0},
            "lower_inner": {"y_center": 1034.0, "y_corner": 960.0},
            "upper_thick": {"center": 7.4, "end": 3.3},
            "lower_thick": {"center": 9.0, "end": 3.5},
        },
        6: {
            "kind": "rounded",
            "cx": CENTER_X,
            "cy": 998.0,
            "outer_rx": 48.0,
            "outer_ry": 70.0,
            "inner_rx": 40.5,
            "inner_ry": 60.0,
            "inner_dy": -2.5,
            "n_outer": 2.12,
            "n_inner": 2.04,
            "outer_wave": 0.025,
            "inner_wave": 0.008,
        },
    }


REFINED_EVIDENCE = {
    1: (
        "Authored wide smile opening. No open mouth appears in the source clips. "
        "The aperture is taller than the Y01-B1 lens and the interior is a shaded recess, not a flat pink fill. No teeth."
    ),
    2: (
        "Authored rounded O. The source has no rounded mouth. "
        "The rim is thinner than the Y01-B1 ring, the hole is rounder, and the lip thickness varies instead of forming a concentric outline."
    ),
    5: (
        "Authored medium cheerful opening. The upper edge follows the upturned rest smile with a soft curve. "
        "The Y01-B1 upper contour was nearly straight. No teeth."
    ),
    6: (
        "Authored tall open A. The source does not show this shape. "
        "The useful aperture is larger than the Y01-B1 vertical oval and taller than the rounded O. No teeth or tongue."
    ),
}


def _empty():
    return np.zeros((CANVAS[0], CANVAS[1], 4), np.float32)


def _curve(half, y_center, y_corner, power=1.55, samples=241):
    u = np.linspace(-1.0, 1.0, samples).astype(np.float32)
    x = CENTER_X + u * float(half)
    y = float(y_center) + (float(y_corner) - float(y_center)) * (np.abs(u) ** float(power))
    return np.stack([x, y], axis=1), u


def _thick(u, center, end):
    return float(end) + (float(center) - float(end)) * (1.0 - u * u)


def _semicircle(start, end, outward_sign, steps=17):
    """Half-circle from start to end, bulging toward outward_sign on x."""
    mid = (np.asarray(start, np.float32) + np.asarray(end, np.float32)) * 0.5
    radius = float(np.hypot(end[0] - start[0], end[1] - start[1])) * 0.5
    radius = max(radius, 0.5)
    a0 = np.arctan2(start[1] - mid[1], start[0] - mid[0])
    best = None
    best_score = -1e9
    for direction in (1.0, -1.0):
        ang = a0 + direction * np.pi * np.linspace(0.0, 1.0, steps, dtype=np.float32)
        pts = np.stack([mid[0] + radius * np.cos(ang), mid[1] + radius * np.sin(ang)], axis=1)
        score = float(pts[len(pts) // 2, 0]) * float(outward_sign)
        if score > best_score:
            best_score = score
            best = pts
    return best


def _fill(height, width, poly, origin, scale):
    mask = np.zeros((height, width), np.uint8)
    local = np.round((poly - np.array(origin, np.float32)) * float(scale)).astype(np.int32)
    if len(local) >= 3:
        cv2.fillPoly(mask, [local], 255)
    return mask


def _shade_lip(lip, yy, y0, y1):
    soft = cv2.GaussianBlur(lip.astype(np.float32), (0, 0), 2.4)
    gx = cv2.Sobel(soft, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(soft, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.maximum(np.hypot(gx, gy), 1e-6)
    # Gradient points into the ribbon. The outward normal faces the light on the top.
    ndotl = np.clip(((-gx / mag) * LIGHT[0]) + ((-gy / mag) * LIGHT[1]), 0.0, 1.0)
    span = max(1.0, float(y1) - float(y0))
    vert = np.clip((yy - float(y0)) / span, 0.0, 1.0)
    base = LIP_HI * (1.0 - vert[..., None]) + LIP_LO * vert[..., None]
    gain = 0.86 + 0.20 * ndotl
    color = base * gain[..., None]
    spec = np.clip((ndotl - 0.62) / 0.38, 0.0, 1.0) ** 2
    # Highlight stays on the upper lip, where the rest smile is lightest.
    spec = spec * np.clip(1.0 - vert * 1.35, 0.0, 1.0)
    color = color + spec[..., None] * np.array([12.0, 8.0, 8.0], np.float32)
    return np.clip(color, 0.0, 255.0)


def _shade_cavity(cavity, yy, y0, y1, scale):
    span = max(1.0, float(y1) - float(y0))
    vert = np.clip((yy - float(y0)) / span, 0.0, 1.0)
    color = CAV_UPPER * (1.0 - vert[..., None]) + CAV_LOWER * vert[..., None]
    dist = cv2.distanceTransform((cavity > 0).astype(np.uint8), cv2.DIST_L2, 3) / float(scale)
    deep = np.clip(dist / 18.0, 0.0, 1.0)
    # The middle of the opening sits farther back than the lip edge.
    color = color * (1.0 - 0.16 * deep[..., None])
    return np.clip(color, 0.0, 255.0)


def _composite(rgb, alpha, color, cover):
    cover3 = cover[..., None]
    out_rgb = color * cover3 + rgb * (1.0 - cover3)
    out_a = cover + alpha * (1.0 - cover)
    return out_rgb, out_a


def _raster_window():
    x0, y0, x1, y1 = WINDOW
    height = (y1 - y0) * SCALE
    width = (x1 - x0) * SCALE
    xs = x0 + (np.arange(width, dtype=np.float32) + 0.5) / SCALE
    ys = y0 + (np.arange(height, dtype=np.float32) + 0.5) / SCALE
    xx, yy = np.meshgrid(xs, ys)
    return (x0, y0), (height, width), yy


def _downsample(rgb, alpha):
    height, width = alpha.shape
    out_h = height // SCALE
    out_w = width // SCALE
    rgb = rgb[: out_h * SCALE, : out_w * SCALE]
    alpha = alpha[: out_h * SCALE, : out_w * SCALE]
    premul = rgb * alpha[..., None]
    premul_ds = cv2.resize(premul, (out_w, out_h), interpolation=cv2.INTER_AREA)
    alpha_ds = cv2.resize(alpha, (out_w, out_h), interpolation=cv2.INTER_AREA)
    out = np.zeros_like(premul_ds)
    visible = alpha_ds > 1e-4
    out[visible] = premul_ds[visible] / alpha_ds[visible, None]
    return out, alpha_ds


def _paint_smile(spec, origin, shape, yy):
    """Offset the opening with a distance field so the upper lip keeps its curve.

    A polygon offset of a shallow crescent drops the side of the upper lip.
    Distance from the opening keeps a continuous ribbon on both curves and
    rounds the corners with the end caps.
    """
    upper_s = spec["upper_inner"]
    lower_s = spec["lower_inner"]
    power = float(spec.get("power", 1.55))
    upper, _u = _curve(spec["half"], upper_s["y_center"], upper_s["y_corner"], power)
    lower, _v = _curve(spec["half"], lower_s["y_center"], lower_s["y_corner"], power)
    right_cap = _semicircle(upper[-1], lower[-1], 1.0)
    left_cap = _semicircle(lower[0], upper[0], -1.0)
    inner = np.vstack([upper, right_cap[1:], lower[::-1], left_cap[1:]])
    hole = _fill(shape[0], shape[1], inner, origin, SCALE)
    outside = np.where(hole > 0, np.uint8(0), np.uint8(255))
    dist = cv2.distanceTransform(outside, cv2.DIST_L2, 5)
    height, width = shape
    xs = WINDOW[0] + (np.arange(width, dtype=np.float32) + 0.5) / SCALE
    uu = np.clip((xs - CENTER_X) / float(spec["half"]), -1.0, 1.0)
    up_t = _thick(uu, spec["upper_thick"]["center"], spec["upper_thick"]["end"]) * SCALE
    lo_t = _thick(uu, spec["lower_thick"]["center"], spec["lower_thick"]["end"]) * SCALE
    present = hole.any(axis=0)
    top_idx = np.argmax(hole > 0, axis=0)
    bot_idx = height - 1 - np.argmax((hole > 0)[::-1], axis=0)
    rows = np.arange(height, dtype=np.int32)[:, None]
    below = (rows > bot_idx[None, :]) & present[None, :]
    thick = np.where(below, lo_t[None, :], up_t[None, :]).astype(np.float32)
    thick[:, ~present] = np.maximum(up_t, lo_t)[~present]
    lip = ((hole == 0) & (dist <= (thick + 0.75))).astype(np.uint8) * 255
    ys, xs_hit = np.where((lip > 0) | (hole > 0))
    if len(ys) == 0:
        raise RuntimeError("smile raster is empty")
    y0 = float(WINDOW[1] + ys.min() / SCALE)
    y1 = float(WINDOW[1] + ys.max() / SCALE)
    return lip, hole, y0, y1


def _field(dx, dy, rx, ry, power, wave):
    theta = np.arctan2(dy, dx)
    warp = 1.0 + float(wave) * np.cos(2.0 * theta)
    # A little extra fullness on the lower lip, not a second outline.
    lower = np.clip(dy, 0.0, None)
    ry_map = np.maximum(ry * warp + 0.045 * lower, 1.0)
    rx_map = np.maximum(rx * warp, 1.0)
    ax = np.abs(dx) / rx_map
    ay = np.abs(dy) / ry_map
    return (ax ** power) + (ay ** power)


def _paint_rounded(spec, origin, shape, yy):
    _origin_x, origin_y = origin
    height, width = shape
    xs = WINDOW[0] + (np.arange(width, dtype=np.float32) + 0.5) / SCALE
    ys = origin_y + (np.arange(height, dtype=np.float32) + 0.5) / SCALE
    xx, grid_y = np.meshgrid(xs, ys)
    dx = xx - float(spec["cx"])
    dy = grid_y - float(spec["cy"])
    outer = _field(dx, dy, spec["outer_rx"], spec["outer_ry"], spec["n_outer"], spec["outer_wave"])
    inner = _field(
        dx,
        grid_y - (float(spec["cy"]) + float(spec["inner_dy"])),
        spec["inner_rx"],
        spec["inner_ry"],
        spec["n_inner"],
        spec["inner_wave"],
    )
    lip = ((outer <= 1.0) & (inner > 1.0)).astype(np.uint8) * 255
    hole = (inner <= 1.0).astype(np.uint8) * 255
    lip_y = grid_y[lip > 0]
    if len(lip_y) == 0:
        y0, y1 = float(spec["cy"]) - 1.0, float(spec["cy"]) + 1.0
    else:
        y0, y1 = float(lip_y.min()), float(lip_y.max())
    return lip, hole, y0, y1


def _paint_spec(spec):
    origin, shape, yy = _raster_window()
    if spec["kind"] == "smile":
        lip, hole, y0, y1 = _paint_smile(spec, origin, shape, yy)
    elif spec["kind"] == "rounded":
        lip, hole, y0, y1 = _paint_rounded(spec, origin, shape, yy)
    else:
        raise ValueError("unknown mouth kind %s" % spec["kind"])
    rgb = np.zeros(shape + (3,), np.float32)
    alpha = np.zeros(shape, np.float32)
    if int((lip > 0).sum()) == 0 or int((hole > 0).sum()) == 0:
        raise RuntimeError("mouth raster is empty")
    lip_color = _shade_lip(lip, yy, y0, y1)
    cav_color = _shade_cavity(hole, yy, y0, y1, SCALE)
    rgb, alpha = _composite(rgb, alpha, lip_color, (lip > 0).astype(np.float32))
    rgb, alpha = _composite(rgb, alpha, cav_color, (hole > 0).astype(np.float32))
    rgb_ds, alpha_ds = _downsample(rgb, alpha)
    canvas = _empty()
    x0, y0w, x1, y1w = WINDOW
    canvas[y0w:y1w, x0:x1, :3] = rgb_ds
    canvas[y0w:y1w, x0:x1, 3] = alpha_ds
    return canvas


def paint_revised(body):
    """Return uint8 RGBA canvases for indices 1, 2, 5 and 6, plus clip counts."""
    if body.shape[0] != CANVAS[0] or body.shape[1] != CANVAS[1]:
        raise ValueError("body canvas is %s, expected %s" % (body.shape, CANVAS))
    belly, core = mouths.belly_masks(body)
    painted = {}
    report = {}
    for index, spec in revised_shapes().items():
        canvas = _paint_spec(spec)
        canvas, outside_core, outside_belly = mouths._clip_to_belly(canvas, belly, core)
        image = mouths._to_uint8(canvas)
        painted[index] = image
        aperture = measure_aperture(image)
        report[index] = {
            "outside_core": outside_core,
            "outside_belly": outside_belly,
            "opaque": int((image[:, :, 3] > 16).sum()),
            "pale": mouths.pale_count(image),
            "aperture": aperture,
            "shading": shading_stats(image),
            "upper_rise": upper_contour_rise(image),
            "centroid_x": centroid_x(image),
        }
    return painted, report


def measure_aperture(rgba):
    """Dark recessed interior, not the lip ribbon.

    Lips stay near the rest-smile luminance. The opening is the darker region.
    """
    alpha = rgba[:, :, 3]
    rgb = rgba[:, :, :3].astype(np.float32)
    lum = 0.30 * rgb[:, :, 0] + 0.50 * rgb[:, :, 1] + 0.20 * rgb[:, :, 2]
    # Shaded lip stays redder than the recess. A dark lower lip is not the opening.
    interior = (alpha > 200) & (rgb[:, :, 0] < 156.0) & (rgb[:, :, 1] < 68.0)
    ys, xs = np.where(interior)
    if len(xs) == 0:
        return {"width": 0, "height": 0, "area": 0, "bbox": None}
    return {
        "width": int(xs.max() - xs.min() + 1),
        "height": int(ys.max() - ys.min() + 1),
        "area": int(interior.sum()),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
    }


def shading_stats(rgba):
    alpha = rgba[:, :, 3]
    rgb = rgba[:, :, :3].astype(np.float32)
    lum = 0.30 * rgb[:, :, 0] + 0.50 * rgb[:, :, 1] + 0.20 * rgb[:, :, 2]
    # Shaded lip stays redder than the recess. A dark lower lip is not the opening.
    interior = (alpha > 200) & (rgb[:, :, 0] < 156.0) & (rgb[:, :, 1] < 68.0)
    lip = (alpha > 200) & ~interior
    if int(lip.sum()) < 20 or int(interior.sum()) < 20:
        return {"lip_lum": 0.0, "cavity_lum": 0.0, "lip_std": 0.0, "cavity_std": 0.0, "top_minus_bottom": 0.0}
    lip_lum = lum[lip]
    # Top and bottom thirds of the lip, so a flat fill fails this check.
    ys = np.where(lip)[0]
    y0, y1 = int(ys.min()), int(ys.max())
    span = max(1, y1 - y0)
    top = lip.copy()
    bottom = lip.copy()
    top[y0 + span // 3 :, :] = False
    bottom[: y0 + (2 * span) // 3, :] = False
    top_mean = float(lum[top].mean()) if int(top.sum()) else float(lip_lum.mean())
    bottom_mean = float(lum[bottom].mean()) if int(bottom.sum()) else float(lip_lum.mean())
    return {
        "lip_lum": round(float(lip_lum.mean()), 2),
        "cavity_lum": round(float(lum[interior].mean()), 2),
        "lip_std": round(float(lip_lum.std()), 2),
        "cavity_std": round(float(lum[interior].std()), 2),
        "top_minus_bottom": round(top_mean - bottom_mean, 2),
    }


def upper_contour_rise(rgba):
    """How many pixels the upper silhouette rises from center to the side.

    Positive means the side is higher on screen than the center, which is the
    upturned rest-smile direction.
    """
    mask = rgba[:, :, 3] > 128
    cx = int(round(CENTER_X))
    if not mask[:, cx].any():
        return 0
    center_y = int(np.where(mask[:, cx])[0].min())
    side_x = cx - 70
    if side_x < 0 or not mask[:, side_x].any():
        return 0
    side_y = int(np.where(mask[:, side_x])[0].min())
    return int(center_y - side_y)


def centroid_x(rgba):
    mask = rgba[:, :, 3] > 128
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return 0.0
    return round(float(xs.mean()), 2)


def validate_mapping(mapping):
    if mapping.get("character") != "yellow_baby_shark":
        raise ValueError("character")
    if mapping.get("view") != "front":
        raise ValueError("view")
    if mapping.get("stage") != "Y01-B1-R1":
        raise ValueError("stage")
    if list(mapping.get("revised_indices") or []) != [1, 2, 5, 6]:
        raise ValueError("revised indices")
    rows = mapping.get("mouths")
    if not isinstance(rows, list) or len(rows) != 7:
        raise ValueError("seven mouths required")
    for expected, mouth in enumerate(rows):
        if int(mouth["index"]) != expected:
            raise ValueError("index order")
        if expected == 0 and mouth["origin"] != "observed":
            raise ValueError("index 0 must stay the observed rest smile")
        if expected != 0 and mouth["origin"] != "authored":
            raise ValueError("authored mouth")
        if mouth.get("teeth") or mouth.get("tongue"):
            raise ValueError("teeth and tongue are not part of this revision")
        if expected in REVISED and "Y01-B1" not in mouth.get("evidence", "") and "Authored" not in mouth.get("evidence", ""):
            raise ValueError("revised mouth needs an authored evidence note")
    policy = mapping.get("invalid_index_policy") or ""
    if "Math.round" not in policy or "50" not in policy:
        raise ValueError("invalid index policy")
    return True


def rim_thickness(rgba, cx=None):
    """Lip pixels above the dark opening on the center column."""
    if cx is None:
        cx = int(round(CENTER_X))
    alpha = rgba[:, :, 3]
    rgb = rgba[:, :, :3].astype(np.float32)
    column_open = (alpha[:, cx] > 200) & (rgb[:, cx, 0] < 156.0) & (rgb[:, cx, 1] < 68.0)
    column_lip = (alpha[:, cx] > 200) & ~((rgb[:, cx, 0] < 156.0) & (rgb[:, cx, 1] < 68.0))
    if not column_open.any() or not column_lip.any():
        return 0
    open_top = int(np.where(column_open)[0].min())
    lip_above = np.where(column_lip[:open_top])[0]
    if len(lip_above) == 0:
        return 0
    return int(open_top - lip_above.min())
