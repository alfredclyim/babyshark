"""Key and separate a yellow front-view character on a saturated green screen.

The key keeps opaque interior pixels identical to the source. Green despill and
edge-color extension run only on partial-alpha fringe pixels. Layer separation
keeps a rest-pose composite made of observed pixels. Hidden fin underlap and the
mouth-off belly fill are marked reconstructed and are not treated as recovered
camera detail.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt


# Positive slider degrees. Image-left fin lifts counterclockwise, which is a
# negative After Effects rotation (AE positive rotation is clockwise).
FIN_LIFT_AE_SIGN = {"left": -1.0, "right": 1.0}
# Positive dorsal sway moves the tip toward image-right (clockwise).
DORSAL_SWAY_AE_SIGN = 1.0


def ae_rotation_for_fin_lift(side, degrees):
    if side not in FIN_LIFT_AE_SIGN:
        raise ValueError("side must be left or right")
    return float(FIN_LIFT_AE_SIGN[side] * degrees)


def ae_rotation_for_dorsal_sway(degrees):
    return float(DORSAL_SWAY_AE_SIGN * degrees)


def mouth_opacity(visible, mouth_index):
    """Rest mouth only. Any other index is a placeholder with no artwork."""
    if float(visible) >= 50.0 and abs(float(mouth_index)) < 0.5:
        return 100
    return 0


def body_scale_percent(scale, squash):
    """Uniform scale plus a small opposing squash. Both are percent controls."""
    scale = float(scale)
    squash = float(squash)
    return [scale * (100.0 + squash) / 100.0, scale * (100.0 - squash) / 100.0]


def load_rgb(path):
    return np.array(Image.open(path).convert("RGB"))


def save_png(path, rgba_or_rgb):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.fromarray(rgba_or_rgb)
    image.save(path, format="PNG")


def _smoothstep(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _largest_component(binary):
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary.astype(np.uint8), 8)
    if count <= 1:
        return binary.astype(bool), labels, stats
    areas = stats[1:, cv2.CC_STAT_AREA]
    index = 1 + int(np.argmax(areas))
    return labels == index, labels, stats


def _fit_circle(xs, ys):
    matrix = np.c_[2.0 * xs, 2.0 * ys, np.ones(len(xs))]
    target = xs * xs + ys * ys
    coeff, _, _, _ = np.linalg.lstsq(matrix, target, rcond=None)
    cx, cy = float(coeff[0]), float(coeff[1])
    radius = float(np.sqrt(coeff[2] + cx * cx + cy * cy))
    return cx, cy, radius


def _circle_from_core(core):
    """Fit the round body. Protruding fins are outside the circle and get dropped."""
    contours, _ = cv2.findContours(core.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        raise RuntimeError("no contour for circle fit")
    contour = max(contours, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    points = contour.copy()
    cx = cy = radius = None
    for _ in range(8):
        cx, cy, radius = _fit_circle(points[:, 0], points[:, 1])
        dist = np.hypot(points[:, 0] - cx, points[:, 1] - cy)
        keep = (dist - radius) < 2.0
        if int(keep.sum()) < 80 or int(keep.sum()) == len(points):
            break
        points = points[keep]
    dist = np.hypot(points[:, 0] - cx, points[:, 1] - cy)
    residual = float(np.median(np.abs(dist - radius)))
    return {
        "cx": float(cx),
        "cy": float(cy),
        "r": float(radius),
        "median_residual": residual,
        "inliers": int(len(points)),
    }


def _adaptive_thresholds(excess, rough_fg):
    interior = cv2.erode(rough_fg.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if int(interior.sum()) < 50:
        interior = rough_fg
    background = excess > 100
    if int(background.sum()) < 50:
        background = ~rough_fg
    interior_hi = float(np.percentile(excess[interior], 99.9))
    background_lo = float(np.percentile(excess[background], 0.2))
    t0 = max(interior_hi + 4.0, 8.0)
    t1 = background_lo - 8.0
    if t1 < t0 + 15.0:
        raise RuntimeError(
            "green key gap is too small: interior_hi=%s background_lo=%s" % (interior_hi, background_lo)
        )
    return {
        "t0": t0,
        "t1": t1,
        "interior_excess_p999": interior_hi,
        "background_excess_p02": background_lo,
    }


def key_green(rgb):
    """Soft green key. Opaque character pixels keep their source RGB."""
    src = np.asarray(rgb)
    if src.dtype != np.uint8 or src.ndim != 3 or src.shape[2] != 3:
        raise ValueError("rgb must be uint8 HxWx3")
    red = src[:, :, 0].astype(np.float32)
    green = src[:, :, 1].astype(np.float32)
    blue = src[:, :, 2].astype(np.float32)
    excess = green - np.maximum(red, blue)
    rough = excess < 40.0
    core, _, _ = _largest_component(rough)
    # Drop green specks. Keep only the character and pixels touching it.
    thresholds = _adaptive_thresholds(excess, core)
    t0 = thresholds["t0"]
    t1 = thresholds["t1"]
    alpha = 1.0 - _smoothstep((excess - t0) / (t1 - t0))
    opaque = alpha >= 0.999
    # Remove isolated opaque specks that are not the character.
    opaque_core, _, _ = _largest_component(opaque)
    kernel = np.ones((3, 3), np.uint8)
    keep = cv2.dilate(opaque_core.astype(np.uint8), kernel, iterations=3) > 0
    alpha = np.where(keep | opaque_core, alpha, 0.0)
    opaque = alpha >= 0.999
    color = src.astype(np.float32)
    if int((~opaque).sum()) and int(opaque.sum()):
        indices = distance_transform_edt(~opaque, return_indices=True)[1]
        extended = color[indices[0], indices[1]]
        partial = (alpha > 0.004) & (~opaque)
        color[partial] = extended[partial]
    color[alpha <= 0.004] = 0.0
    alpha = np.where(alpha <= 0.004, 0.0, alpha)
    rgba = np.dstack([np.clip(np.round(color), 0, 255).astype(np.uint8), np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)])
    # Guarantee bitwise interior: opaque pixels are the original RGB.
    opaque_now = rgba[:, :, 3] == 255
    rgba[opaque_now, :3] = src[opaque_now]
    report = dict(thresholds)
    report["opaque_pixels"] = int(opaque_now.sum())
    changed = opaque_now & np.any(rgba[:, :, :3] != src, axis=2)
    report["opaque_rgb_changed"] = int(changed.sum())
    solid_source = excess <= t0
    report["solid_source_lost"] = int((solid_source & (rgba[:, :, 3] < 255)).sum())
    return rgba, report


def _component_mask(labels, index):
    return labels == index


def _nearest_label(label_image, active):
    """Give every active pixel the label of the nearest labeled pixel."""
    known = label_image > 0
    if not np.any(known):
        return label_image
    indices = distance_transform_edt(~known, return_indices=True)[1]
    out = label_image.copy()
    assign = active & (~known)
    out[assign] = label_image[indices[0][assign], indices[1][assign]]
    return out


def _bbox(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return [0, 0, 0, 0]
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    return [x0, y0, x1 - x0 + 1, y1 - y0 + 1]


def _centroid(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return [0.0, 0.0]
    return [float(xs.mean()), float(ys.mean())]


def _empty_rgba(shape):
    return np.zeros((shape[0], shape[1], 4), np.uint8)


def _paint(rgba_src, mask):
    out = _empty_rgba(rgba_src.shape[:2])
    out[mask] = rgba_src[mask]
    return out


def _inpaint_mouth(rgb, mouth):
    """Fill the smile with Navier-Stokes inpaint from the surrounding belly.

    Only mouth-mask pixels change. The sample is the observed image outside the
    mask. This is local filtering, not a generated texture.
    """
    if int(np.count_nonzero(mouth)) == 0:
        return rgb.copy()
    filled = cv2.inpaint(rgb, mouth.astype(np.uint8) * 255, 5, cv2.INPAINT_NS)
    out = rgb.copy()
    out[mouth] = filled[mouth]
    return out


def separate_keyed(rgba, underlap_px=26, seam_px=2):
    """Split a keyed front character into registered full-canvas layers.

    Returns layers, masks, and a report. `composite_mouth_on` uses observed
    pixels only. Reconstructed pixels are hidden at rest or sit under the mouth.
    """
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError("rgba must be HxWx4")
    height, width = rgba.shape[:2]
    alpha = rgba[:, :, 3]
    core = alpha > 127
    character, _, _ = _largest_component(core)
    circle = _circle_from_core(character.astype(np.uint8))
    if circle["median_residual"] > 3.0:
        raise RuntimeError("body circle residual is too high: %s" % circle["median_residual"])
    yy, xx = np.ogrid[:height, :width]
    dist = np.hypot(xx - circle["cx"], yy - circle["cy"])
    outside = character & (dist > circle["r"] + 1.0)
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(outside.astype(np.uint8), 8)
    dorsal_id = left_id = right_id = None
    ignored = []
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        cx_i, cy_i = float(centroids[index][0]), float(centroids[index][1])
        if area < 40:
            ignored.append(index)
            continue
        if cy_i < circle["cy"] - 0.55 * circle["r"]:
            dorsal_id = index if dorsal_id is None else dorsal_id
            if cy_i < centroids[dorsal_id][1]:
                dorsal_id = index
            continue
        if cy_i > circle["cy"] + 0.75 * circle["r"] and abs(cx_i - circle["cx"]) < 0.45 * circle["r"]:
            ignored.append(index)
            continue
        if cx_i < circle["cx"]:
            left_id = index if left_id is None or area > stats[left_id, cv2.CC_STAT_AREA] else left_id
        else:
            right_id = index if right_id is None or area > stats[right_id, cv2.CC_STAT_AREA] else right_id
    if dorsal_id is None or left_id is None or right_id is None:
        raise RuntimeError("could not find dorsal and both pectoral fins")

    named = {"dorsal": dorsal_id, "pectoral_left": left_id, "pectoral_right": right_id}
    fin_core = {name: _component_mask(labels, index) for name, index in named.items()}
    # Partial-alpha silhouette pixels outside the circle join the nearest fin.
    partial = (alpha > 4) & (~character) & (dist > circle["r"] - 0.5)
    label_image = np.zeros((height, width), np.int32)
    for number, name in enumerate(("dorsal", "pectoral_left", "pectoral_right"), start=1):
        label_image[fin_core[name]] = number
    near = cv2.dilate((label_image > 0).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    label_image = _nearest_label(label_image, partial & near)
    fins = {name: label_image == number for number, name in enumerate(("dorsal", "pectoral_left", "pectoral_right"), start=1)}

    foreground = alpha > 0
    # Body owns the disk, including soft edge pixels that are not fins.
    body = foreground & (~fins["dorsal"]) & (~fins["pectoral_left"]) & (~fins["pectoral_right"])
    # Any leftover foreground speck outside the fins returns to the body.
    body = body | (foreground & (label_image == 0) & (~fins["dorsal"]) & (~fins["pectoral_left"]) & (~fins["pectoral_right"]))

    red = rgba[:, :, 0].astype(np.int16)
    green = rgba[:, :, 1].astype(np.int16)
    blue = rgba[:, :, 2].astype(np.int16)
    # The smile sits on the lower belly. Its core is pink (red well above green),
    # which is darker than the white belly and must not be selected with a white threshold.
    smile_roi = (
        (yy > circle["cy"] + 0.50 * circle["r"])
        & (yy < circle["cy"] + 0.92 * circle["r"])
        & (np.abs(xx - circle["cx"]) < 0.70 * circle["r"])
    )
    pink_core = smile_roi & (alpha > 200) & (red > green + 40) & (red > 160) & (green < 150) & (blue > 70) & (blue < 190)
    if int(pink_core.sum()) < 20:
        raise RuntimeError("mouth core is too small")
    fringe_roi = (
        (yy > circle["cy"] + 0.46 * circle["r"])
        & (yy < circle["cy"] + 0.96 * circle["r"])
        & (np.abs(xx - circle["cx"]) < 0.78 * circle["r"])
        & foreground
        & body
    )
    fringe = cv2.dilate(pink_core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    near_core = cv2.dilate(pink_core.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    mouth = pink_core | (fringe & fringe_roi & (near_core | (red > green + 8)))
    mouth = mouth & foreground & body
    if int(mouth.sum()) < 20:
        raise RuntimeError("mouth mask is too small")
    body_visible = body & (~mouth)
    # Dust-level fringe (alpha 1-4) must stay on the same layer partition.
    owned = fins["dorsal"] | fins["pectoral_left"] | fins["pectoral_right"] | body_visible | mouth
    leftover = (alpha > 0) & (~owned)
    if np.any(leftover):
        label_image = np.zeros((height, width), np.int32)
        label_image[fins["dorsal"]] = 1
        label_image[fins["pectoral_left"]] = 2
        label_image[fins["pectoral_right"]] = 3
        label_image[body_visible | mouth] = 4
        assigned = _nearest_label(label_image, leftover)
        distance = cv2.distanceTransform((~owned).astype(np.uint8), cv2.DIST_L2, 3)
        close = leftover & (distance <= 3.0)
        fins["dorsal"] = fins["dorsal"] | (close & (assigned == 1))
        fins["pectoral_left"] = fins["pectoral_left"] | (close & (assigned == 2))
        fins["pectoral_right"] = fins["pectoral_right"] | (close & (assigned == 3))
        body_visible = body_visible | (close & (assigned == 4))

    def boundary_pivot(fin_mask):
        touch = fin_mask & (cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
        if int(touch.sum()) < 5:
            touch = fin_mask
        return _centroid(touch)

    def dorsal_pivot(fin_mask):
        ys, xs = np.where(fin_mask)
        if len(xs) == 0:
            return [circle["cx"], circle["cy"] - circle["r"]]
        base_y = np.percentile(ys, 80)
        base = fin_mask & (yy >= base_y)
        if int(base.sum()) < 5:
            base = fin_mask
        return _centroid(base)

    pivots = {
        "body": [circle["cx"], circle["cy"]],
        "mouth_rest": [circle["cx"], circle["cy"]],
        "dorsal": dorsal_pivot(fins["dorsal"]),
        "pectoral_left": boundary_pivot(fins["pectoral_left"]),
        "pectoral_right": boundary_pivot(fins["pectoral_right"]),
    }

    solid = alpha == 255

    def underlap_for(fin_mask, depth):
        kernel_size = int(depth) * 2 + 1
        dilated = cv2.dilate(fin_mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))) > 0
        hidden = dilated & body_visible & solid
        dist_px = cv2.distanceTransform((~fin_mask).astype(np.uint8), cv2.DIST_L2, 5)
        hidden = hidden & (dist_px <= float(depth))
        return hidden

    def seam_for(fin_mask):
        near_body = cv2.dilate(body.astype(np.uint8), np.ones((seam_px * 2 + 1, seam_px * 2 + 1), np.uint8)) > 0
        # Opaque copies only, so the rest composite is not a blend of two partial pixels.
        return fin_mask & near_body & solid

    unders = {name: underlap_for(fins[name], underlap_px) for name in fins}
    seams = {name: seam_for(fins[name]) for name in fins}

    body_rgb = rgba[:, :, :3].copy()
    body_rgb = _inpaint_mouth(body_rgb, mouth)
    body_layer = _empty_rgba((height, width))
    body_layer[body_visible] = rgba[body_visible]
    reconstructed_mouth = mouth & (alpha > 4)
    body_layer[reconstructed_mouth, :3] = body_rgb[reconstructed_mouth]
    body_layer[reconstructed_mouth, 3] = alpha[reconstructed_mouth]

    layers = {
        "body": body_layer,
        "mouth_rest": _paint(rgba, mouth),
        "dorsal_front": _paint(rgba, fins["dorsal"]),
        "pectoral_left_front": _paint(rgba, fins["pectoral_left"]),
        "pectoral_right_front": _paint(rgba, fins["pectoral_right"]),
    }
    for name in ("dorsal", "pectoral_left", "pectoral_right"):
        under = _empty_rgba((height, width))
        # Seam copies observed fin pixels so a small rotation cannot open a crack.
        under[seams[name]] = rgba[seams[name]]
        hidden = unders[name]
        if int(hidden.sum()):
            donor = fins[name]
            indices = distance_transform_edt(~donor, return_indices=True)[1]
            sampled = rgba[indices[0], indices[1]]
            under[hidden, :3] = sampled[hidden, :3]
            under[hidden, 3] = 255
        layers[name + "_under"] = under

    masks = {
        "dorsal_observed": fins["dorsal"],
        "pectoral_left_observed": fins["pectoral_left"],
        "pectoral_right_observed": fins["pectoral_right"],
        "mouth_observed": mouth,
        "body_observed": body_visible,
        "body_reconstructed": reconstructed_mouth,
        "dorsal_reconstructed": unders["dorsal"],
        "pectoral_left_reconstructed": unders["pectoral_left"],
        "pectoral_right_reconstructed": unders["pectoral_right"],
        "dorsal_seam": seams["dorsal"],
        "pectoral_left_seam": seams["pectoral_left"],
        "pectoral_right_seam": seams["pectoral_right"],
    }
    order = [
        "dorsal_under",
        "pectoral_left_under",
        "pectoral_right_under",
        "dorsal_front",
        "pectoral_left_front",
        "pectoral_right_front",
        "body",
        "mouth_rest",
    ]
    composite = composite_layers(layers, order)
    report = {
        "circle": circle,
        "pivots_native": pivots,
        "ignored_outside_components": len(ignored),
        "pixels": {name: int(mask.sum()) for name, mask in masks.items()},
        "bounds": {name: _bbox(layers[name][:, :, 3] > 0) for name in layers},
    }
    return {
        "layers": layers,
        "masks": masks,
        "composite": composite,
        "order": order,
        "report": report,
        "circle": circle,
        "pivots": pivots,
    }


def composite_layers(layers, order):
    canvas = None
    for name in order:
        layer = layers[name]
        if canvas is None:
            canvas = np.zeros_like(layer)
        canvas = over_rgba(canvas, layer)
    return canvas


def over_rgba(bottom, top):
    src_a = top[:, :, 3:4].astype(np.float32) / 255.0
    dst_a = bottom[:, :, 3:4].astype(np.float32) / 255.0
    out_a = src_a + dst_a * (1.0 - src_a)
    out_rgb = top[:, :, :3].astype(np.float32) * src_a + bottom[:, :, :3].astype(np.float32) * dst_a * (1.0 - src_a)
    safe = np.clip(out_a, 1e-6, 1.0)
    rgb = np.where(out_a > 1e-6, out_rgb / safe, 0.0)
    rgba = np.zeros_like(bottom)
    rgba[:, :, :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(np.round(out_a[:, :, 0] * 255.0), 0, 255).astype(np.uint8)
    return rgba


def over_bg(rgba, color):
    background = np.zeros(rgba.shape[:2] + (3,), np.uint8)
    background[:, :] = np.array(color, np.uint8)
    alpha = rgba[:, :, 3:4].astype(np.float32) / 255.0
    out = rgba[:, :, :3].astype(np.float32) * alpha + background.astype(np.float32) * (1.0 - alpha)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def silhouette_iou(a_rgba, b_rgba, thresh=128):
    a = a_rgba[:, :, 3] >= thresh
    b = b_rgba[:, :, 3] >= thresh
    union = int((a | b).sum())
    if union == 0:
        return 1.0
    return float((a & b).sum()) / float(union)


def rgb_error_stats(comp, ref, mask):
    if int(mask.sum()) == 0:
        return {"count": 0, "mean_abs": None, "max_abs": None}
    delta = np.abs(comp.astype(np.int16) - ref.astype(np.int16))
    values = delta[mask]
    return {
        "count": int(mask.sum()),
        "mean_abs": float(values.mean()),
        "max_abs": int(values.max()),
    }


def neutral_metrics(keyed, composite, reconstructed_visible):
    """Metrics of a mouth-on composite against the keyed reference."""
    both_interior = (keyed[:, :, 3] >= 252) & (composite[:, :, 3] >= 252)
    strict = both_interior & (~reconstructed_visible)
    ref_rgb = keyed[:, :, :3]
    comp_rgb = composite[:, :, :3]
    anywhere = (keyed[:, :, 3] > 0) | (composite[:, :, 3] > 0)
    return {
        "silhouette_iou_alpha_128": silhouette_iou(composite, keyed, 128),
        "silhouette_iou_alpha_252": silhouette_iou(composite, keyed, 252),
        "interior_excluding_reconstructed": rgb_error_stats(comp_rgb, ref_rgb, strict),
        "interior_all_opaque": rgb_error_stats(comp_rgb, ref_rgb, both_interior),
        "full_image_rgb_where_either_visible": rgb_error_stats(comp_rgb, ref_rgb, anywhere),
        "alpha_mean_abs_full": float(np.abs(composite[:, :, 3].astype(np.int16) - keyed[:, :, 3].astype(np.int16)).mean()),
    }


def upscale_rgba(rgba, scale):
    """Premultiplied Lanczos upscale. This does not recover source detail."""
    if scale == 1:
        return rgba.copy()
    height, width = rgba.shape[:2]
    arr = rgba.astype(np.float32) / 255.0
    alpha = arr[:, :, 3]
    premul = arr[:, :, :3] * alpha[:, :, None]
    premul_img = Image.fromarray(np.clip(np.round(premul * 255.0), 0, 255).astype(np.uint8), "RGB")
    alpha_img = Image.fromarray(np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8), "L")
    premul_u = np.array(premul_img.resize((width * scale, height * scale), Image.Resampling.LANCZOS)).astype(np.float32) / 255.0
    alpha_u = np.array(alpha_img.resize((width * scale, height * scale), Image.Resampling.LANCZOS)).astype(np.float32) / 255.0
    alpha_u = np.clip(alpha_u, 0.0, 1.0)
    rgb = np.zeros_like(premul_u)
    np.divide(premul_u, alpha_u[:, :, None], out=rgb, where=alpha_u[:, :, None] > 1.0 / 255.0)
    rgb = np.clip(rgb, 0.0, 1.0)
    rgb[alpha_u <= 1.0 / 255.0] = 0.0
    alpha_u = np.where(alpha_u <= 1.0 / 255.0, 0.0, alpha_u)
    out = np.zeros((height * scale, width * scale, 4), np.uint8)
    out[:, :, :3] = np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(np.round(alpha_u * 255.0), 0, 255).astype(np.uint8)
    return out


def scale_point(point, scale):
    return [int(round(float(point[0]) * scale)), int(round(float(point[1]) * scale))]


def checkerboard(height, width, cell=16, dark=170, light=210):
    yy, xx = np.ogrid[:height, :width]
    board = np.where(((yy // cell) + (xx // cell)) % 2 == 0, light, dark).astype(np.uint8)
    return np.dstack([board, board, board])


def fit_preview(rgba, max_side):
    height, width = rgba.shape[:2]
    scale = min(1.0, float(max_side) / max(height, width))
    if scale >= 0.999:
        return rgba
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return np.array(Image.fromarray(rgba).resize(size, Image.Resampling.BOX))


def masked_crop(rgba, box, pad=8):
    x, y, w, h = box
    height, width = rgba.shape[:2]
    x0 = max(0, x - pad)
    y0 = max(0, y - pad)
    x1 = min(width, x + w + pad)
    y1 = min(height, y + h + pad)
    return rgba[y0:y1, x0:x1]


def magnify(rgba, factor):
    height, width = rgba.shape[:2]
    return np.array(Image.fromarray(rgba).resize((width * factor, height * factor), Image.Resampling.NEAREST))


def pink_residual_count(rgba, region):
    red = rgba[:, :, 0].astype(np.int16)
    green = rgba[:, :, 1].astype(np.int16)
    blue = rgba[:, :, 2].astype(np.int16)
    pink = region & (rgba[:, :, 3] > 200) & (red > green + 30) & (red > 150) & (blue > 100)
    return int(pink.sum())


def warp_layer(rgba, pivot, degrees):
    height, width = rgba.shape[:2]
    matrix = cv2.getRotationMatrix2D((float(pivot[0]), float(pivot[1])), float(degrees), 1.0)
    return cv2.warpAffine(
        rgba,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def crack_pixels(posed, body_rgba, pivot, radius):
    """Transparent pixels near the pivot that still sit between body and fin."""
    alpha = posed[:, :, 3]
    height, width = alpha.shape
    yy, xx = np.ogrid[:height, :width]
    near = (xx - pivot[0]) ** 2 + (yy - pivot[1]) ** 2 <= radius ** 2
    transparent = near & (alpha < 16)
    body_near = cv2.dilate(((body_rgba[:, :, 3] > 200) & near).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    fin_near = cv2.dilate(((posed[:, :, 3] > 200) & near).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    # A crack touches the still body and some remaining posed opacity, but is itself clear.
    return transparent & body_near & fin_near & (body_rgba[:, :, 3] < 16)


# Fixed root plus a feathered free section. The broad rotating dilation used by
# separate_keyed is not the rig geometry for Y01-A-R1.
FIN_PIECE_NAMES = ("dorsal", "pectoral_left", "pectoral_right")
REPAIR_DEFAULTS = {
    "root_depth": 14.0,
    "overlap": 10.0,
    "feather": 5.0,
    "inset": 6.0,
    "under_dilate": 4,
    "under_erode": 8,
}


def _inward_point(origin, circle, inset):
    vx = float(circle["cx"]) - float(origin[0])
    vy = float(circle["cy"]) - float(origin[1])
    norm = float(np.hypot(vx, vy)) or 1.0
    return [float(origin[0]) + vx / norm * float(inset), float(origin[1]) + vy / norm * float(inset)]


def repair_fin_layers(separated, root_depth=14.0, overlap=10.0, feather=5.0, inset=6.0, under_dilate=4, under_erode=8):
    """Split each fin into a fixed observed root and a feathered free section.

    The free section rotates about a pivot inset into the body. Opaque overlap
    pixels stay on the root at full alpha and are feathered on the free layer,
    so the rest composite is unchanged. The hidden underlap is a short fixed
    fill eroded inside the opaque body. It does not rotate.
    """
    if float(overlap) > float(root_depth):
        raise ValueError("overlap must be <= root_depth")
    if float(feather) < 0 or float(inset) < 0:
        raise ValueError("feather and inset must be >= 0")
    source_layers = separated["layers"]
    source_pivots = separated["pivots"]
    circle = separated["circle"]
    body = source_layers["body"]
    height, width = body.shape[:2]
    body_solid = body[:, :, 3] >= 250
    dist = cv2.distanceTransform((~body_solid).astype(np.uint8), cv2.DIST_L2, 5)
    cut = float(root_depth) - float(overlap)
    layers = {
        "body": body,
        "mouth_rest": source_layers["mouth_rest"],
    }
    pivots = {
        "body": [float(source_pivots["body"][0]), float(source_pivots["body"][1])],
        "mouth_rest": [float(source_pivots["mouth_rest"][0]), float(source_pivots["mouth_rest"][1])],
    }
    masks = {}
    for key in ("mouth_observed", "body_observed", "body_reconstructed"):
        if key in separated["masks"]:
            masks[key] = separated["masks"][key]
    for name in FIN_PIECE_NAMES:
        fin = source_layers[name + "_front"]
        fin_on = fin[:, :, 3] > 0
        pivot = _inward_point(source_pivots[name], circle, inset)
        pivots[name] = pivot
        root_m = fin_on & (dist <= float(root_depth))
        free_m = fin_on & (dist >= cut)
        partial = fin_on & (fin[:, :, 3] < 255)
        # Partials in the overlap stay on the root only. Two partial copies do not composite back to one.
        free_draw = free_m & ~(partial & root_m)
        root = _empty_rgba((height, width))
        root[root_m] = fin[root_m]
        free = _empty_rgba((height, width))
        free[free_draw] = fin[free_draw]
        if float(feather) > 0:
            band = free_draw & root_m & (fin[:, :, 3] == 255)
            scale = _smoothstep((dist - cut) / float(feather))
            free[band, 3] = np.clip(np.round(scale[band] * 255.0), 0, 255).astype(np.uint8)
        erode_k = int(under_erode) * 2 + 1
        inner = cv2.erode(body_solid.astype(np.uint8), np.ones((erode_k, erode_k), np.uint8)) > 0
        dil_k = max(1, int(under_dilate) * 2 + 1)
        dilated = cv2.dilate(root_m.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dil_k, dil_k))) > 0
        hidden = dilated & inner
        under = _empty_rgba((height, width))
        if int(hidden.sum()) and int(root_m.sum()):
            indices = distance_transform_edt(~root_m, return_indices=True)[1]
            under[hidden, :3] = fin[indices[0][hidden], indices[1][hidden], :3]
            under[hidden, 3] = 255
        layers[name + "_root"] = root
        layers[name + "_front"] = free
        layers[name + "_under"] = under
        masks[name + "_observed"] = fin_on
        masks[name + "_root"] = root_m
        masks[name + "_free"] = free_draw
        masks[name + "_feather"] = free_draw & root_m & (fin[:, :, 3] == 255)
        masks[name + "_reconstructed"] = hidden
    order = [name + "_under" for name in FIN_PIECE_NAMES]
    order += [name + "_root" for name in FIN_PIECE_NAMES]
    order += [name + "_front" for name in FIN_PIECE_NAMES]
    order += ["body", "mouth_rest"]
    composite = composite_layers(layers, order)
    delta = np.abs(composite.astype(np.int16) - separated["composite"].astype(np.int16))
    if int(delta.max()) != 0:
        raise RuntimeError("repair changed the rest composite by %s" % int(delta.max()))
    return {
        "layers": layers,
        "masks": masks,
        "composite": composite,
        "order": order,
        "pivots": pivots,
        "circle": circle,
        "source_pivots": source_pivots,
        "repair": {
            "root_depth": float(root_depth),
            "overlap": float(overlap),
            "feather": float(feather),
            "inset": float(inset),
            "under_dilate": int(under_dilate),
            "under_erode": int(under_erode),
            "model": "fixed observed root, feathered free section, fixed interior underlap",
        },
    }


def upscale_rgba_clean(rgba, scale):
    """Premultiplied Lanczos upscale, then extend edge RGB from opaque pixels.

    Partial-alpha RGB from an unpremultiply can ring lighter or darker than the
    nearby opaque color. The alpha envelope is kept. This does not add detail.
    """
    up = upscale_rgba(rgba, scale)
    opaque = up[:, :, 3] >= 250
    partial = (up[:, :, 3] > 0) & (~opaque)
    if (not np.any(partial)) or (not np.any(opaque)):
        return up
    indices = distance_transform_edt(~opaque, return_indices=True)[1]
    cleaned = up.copy()
    cleaned[partial, :3] = up[indices[0][partial], indices[1][partial], :3]
    return cleaned


def warp_layer_clean(rgba, pivot, degrees):
    """Rotate straight RGBA. `degrees` matches warp_layer: OpenCV counter-clockwise.

    After Effects positive rotation is clockwise, so pass the negated AE angle.
    Filtering is done in premultiplied space. Partial RGB is then replaced with
    the nearest opaque color so the fringe does not go pale or dark.
    """
    if abs(float(degrees)) < 1e-8:
        return rgba.copy()
    height, width = rgba.shape[:2]
    src = rgba.astype(np.float32)
    alpha = src[:, :, 3:4] / 255.0
    premul = src.copy()
    premul[:, :, :3] *= alpha
    matrix = cv2.getRotationMatrix2D((float(pivot[0]), float(pivot[1])), float(degrees), 1.0)
    warped = cv2.warpAffine(
        premul,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    coverage = warped[:, :, 3]
    straight = np.zeros_like(warped[:, :, :3])
    np.divide(warped[:, :, :3], (coverage[:, :, None] / 255.0), out=straight, where=coverage[:, :, None] > 1.0)
    out = np.zeros_like(rgba)
    out[:, :, :3] = np.clip(np.round(straight), 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(np.round(coverage), 0, 255).astype(np.uint8)
    opaque = out[:, :, 3] >= 250
    partial = (out[:, :, 3] > 0) & (~opaque)
    if np.any(partial) and np.any(opaque):
        indices = distance_transform_edt(~opaque, return_indices=True)[1]
        out[partial, :3] = out[indices[0][partial], indices[1][partial], :3]
    return out


def pose_repaired(repaired, left=0.0, right=0.0, dorsal=0.0, mouth=True):
    """Composite one pose. Fin sliders are degrees. Positive pectoral raises that fin."""
    layers = {name: layer.copy() for name, layer in repaired["layers"].items()}
    angles = {
        "pectoral_left": ae_rotation_for_fin_lift("left", left),
        "pectoral_right": ae_rotation_for_fin_lift("right", right),
        "dorsal": ae_rotation_for_dorsal_sway(dorsal),
    }
    for name, ae_degrees in angles.items():
        if abs(ae_degrees) < 1e-8:
            continue
        layers[name + "_front"] = warp_layer_clean(layers[name + "_front"], repaired["pivots"][name], -ae_degrees)
    if not mouth:
        layers["mouth_rest"] = np.zeros_like(layers["mouth_rest"])
    return composite_layers(layers, repaired["order"]), layers


def root_exposure(layers):
    """Hidden underlap pixels that sit outside the opaque body."""
    body = layers["body"][:, :, 3] >= 250
    exposed = 0
    for name in FIN_PIECE_NAMES:
        under = layers.get(name + "_under")
        if under is None:
            continue
        exposed += int(((under[:, :, 3] > 8) & (~body)).sum())
    return exposed


def _shift_bool(mask, dy, dx):
    """Copy `mask` so result[y, x] is mask[y - dy, x - dx]. Out of range is false."""
    out = np.zeros_like(mask)
    height, width = mask.shape
    src_y0 = max(0, -dy)
    src_y1 = min(height, height - dy)
    src_x0 = max(0, -dx)
    src_x1 = min(width, width - dx)
    if src_y1 <= src_y0 or src_x1 <= src_x0:
        return out
    dst_y0 = src_y0 + dy
    dst_x0 = src_x0 + dx
    out[dst_y0:dst_y0 + (src_y1 - src_y0), dst_x0:dst_x0 + (src_x1 - src_x0)] = mask[src_y0:src_y1, src_x0:src_x1]
    return out


def joint_holes(composite, pivots, body_rgba=None, radius=42):
    """Clear pixels near a hinge with the body on one side and the fin on the other.

    A stair on the outer silhouette is not a joint gap. `body_rgba` is required.
    The old close-based count filled ordinary concave corners and is not used.
    """
    if body_rgba is None:
        raise ValueError("body_rgba is required")
    alpha = composite[:, :, 3]
    body = body_rgba[:, :, 3] > 200
    fin = (alpha > 200) & (~body)
    clear = alpha < 32
    sandwiched = np.zeros(alpha.shape, bool)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
        sandwiched |= _shift_bool(fin, dy, dx) & _shift_bool(body, -dy, -dx)
    holes = clear & sandwiched
    height, width = alpha.shape
    yy, xx = np.ogrid[:height, :width]
    per_pivot = {}
    total = 0
    for name, pivot in pivots.items():
        if name in ("body", "mouth_rest"):
            continue
        near = (xx - float(pivot[0])) ** 2 + (yy - float(pivot[1])) ** 2 <= float(radius) ** 2
        count = int((holes & near).sum())
        per_pivot[name] = count
        total += count
    return {"total": total, "per_pivot": per_pivot}


def outer_tip_centroid(layer, side):
    """Mean of the opaque outer end. `side` is left, right, or dorsal."""
    mask = layer[:, :, 3] > 200
    ys, xs = np.where(mask)
    if len(xs) < 5:
        raise RuntimeError("tip sample is too small for %s" % side)
    if side == "left":
        selected = xs <= np.percentile(xs, 15)
    elif side == "right":
        selected = xs >= np.percentile(xs, 85)
    elif side == "dorsal":
        selected = ys <= np.percentile(ys, 15)
    else:
        raise ValueError("side must be left, right, or dorsal")
    return [float(xs[selected].mean()), float(ys[selected].mean())]


def pose_shared_pivot(separated, left=0.0, right=0.0, dorsal=0.0):
    """Y01-A motion. The visible fin and the dilated underlap rotate together."""
    layers = {name: layer.copy() for name, layer in separated["layers"].items()}
    degrees = {
        "pectoral_left": -ae_rotation_for_fin_lift("left", left),
        "pectoral_right": -ae_rotation_for_fin_lift("right", right),
        "dorsal": -ae_rotation_for_dorsal_sway(dorsal),
    }
    for name, angle in degrees.items():
        if abs(angle) < 1e-8:
            continue
        pivot = separated["pivots"][name]
        layers[name + "_front"] = warp_layer(layers[name + "_front"], pivot, angle)
        layers[name + "_under"] = warp_layer(layers[name + "_under"], pivot, angle)
    return composite_layers(layers, separated["order"]), layers


def upscale_rig(repaired, scale):
    """Clean working enlargement. Pivots use the same rounding as the AE rig."""
    scale = int(scale)
    if scale < 1:
        raise ValueError("scale must be >= 1")
    layers = {name: upscale_rgba_clean(layer, scale) for name, layer in repaired["layers"].items()}
    pivots = {name: [float(value) for value in scale_point(point, scale)] for name, point in repaired["pivots"].items()}
    order = list(repaired["order"])
    return {
        "layers": layers,
        "masks": repaired["masks"],
        "composite": composite_layers(layers, order),
        "order": order,
        "pivots": pivots,
        "circle": repaired["circle"],
        "source_pivots": repaired.get("source_pivots", {}),
        "repair": dict(repaired["repair"], working_scale=scale),
    }


def detached_free_pixels(layers):
    """Opaque free-fin pixels that do not touch the fixed root or the body."""
    body = layers["body"][:, :, 3] > 128
    detached = {}
    for name in FIN_PIECE_NAMES:
        free = layers[name + "_front"][:, :, 3] > 128
        root = layers[name + "_root"][:, :, 3] > 128
        anchor = cv2.dilate((root | body).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        count, labels, stats, _ = cv2.connectedComponentsWithStats(free.astype(np.uint8), 8)
        lost = 0
        for index in range(1, count):
            if int(stats[index, cv2.CC_STAT_AREA]) < 8:
                continue
            if not np.any((labels == index) & anchor):
                lost += int(stats[index, cv2.CC_STAT_AREA])
        detached[name] = lost
    return detached


def exterior_underlap_components(layers, composite):
    """Connected pixels that disappear when the fixed underlaps are removed.

    A soft fin edge is not a tab: it remains after the underlaps are cleared.
    A rotating dilated root shows up here because its color is only on the under layer.
    """
    order = [name + "_under" for name in FIN_PIECE_NAMES]
    order += [name + "_root" for name in FIN_PIECE_NAMES]
    order += [name + "_front" for name in FIN_PIECE_NAMES]
    order += ["body", "mouth_rest"]
    stripped = dict(layers)
    for name in FIN_PIECE_NAMES:
        stripped[name + "_under"] = np.zeros_like(layers[name + "_under"])
    bare = composite_layers(stripped, order)
    extra = (composite[:, :, 3] > 32) & (bare[:, :, 3] <= 8)
    count, _labels, stats, _ = cv2.connectedComponentsWithStats(extra.astype(np.uint8), 8)
    areas = []
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        if area >= 8:
            areas.append(area)
    return areas


def sweep_repaired(repaired, fin_step=1, dorsal_step=1, combo_fins=None, combo_dorsal=None, radius=42):
    """Pose sweep. Single axes use the requested step. Combos use the given samples."""
    if combo_fins is None:
        combo_fins = [-12, -6, 0, 8, 16, 18]
    if combo_dorsal is None:
        combo_dorsal = [-10, -5, 0, 5, 10]
    fin_angles = list(range(-12, 19, int(fin_step)))
    if 18 not in fin_angles:
        fin_angles.append(18)
    dorsal_angles = list(range(-10, 11, int(dorsal_step)))
    if 10 not in dorsal_angles:
        dorsal_angles.append(10)
    rows = []

    def record(left, right, dorsal):
        composite, layers = pose_repaired(repaired, left, right, dorsal)
        holes = joint_holes(composite, repaired["pivots"], layers["body"], radius=radius)
        exposed = root_exposure(layers)
        detached = detached_free_pixels(layers)
        tabs = exterior_underlap_components(layers, composite)
        rows.append({
            "left": int(left),
            "right": int(right),
            "dorsal": int(dorsal),
            "holes": holes["total"],
            "exposed_under": exposed,
            "detached": detached,
            "exterior_tabs": tabs,
        })

    for angle in fin_angles:
        record(angle, 0, 0)
        record(0, angle, 0)
    for angle in dorsal_angles:
        record(0, 0, angle)
    for left in combo_fins:
        for right in combo_fins:
            for dorsal in combo_dorsal:
                if left == 0 and right == 0:
                    continue
                if left == 0 or right == 0:
                    continue
                record(left, right, dorsal)
    worst_holes = max(row["holes"] for row in rows)
    worst_exposed = max(row["exposed_under"] for row in rows)
    worst_detached = max(sum(row["detached"].values()) for row in rows)
    worst_tabs = max((sum(row["exterior_tabs"]) for row in rows), default=0)
    return {
        "samples": len(rows),
        "fin_angles": fin_angles,
        "dorsal_angles": dorsal_angles,
        "combo_fins": combo_fins,
        "combo_dorsal": combo_dorsal,
        "worst_holes": worst_holes,
        "worst_exposed_under": worst_exposed,
        "worst_detached": worst_detached,
        "worst_exterior_tabs": worst_tabs,
        "failing": [row for row in rows if row["holes"] or row["exposed_under"] or sum(row["detached"].values()) or row["exterior_tabs"]],
    }


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
