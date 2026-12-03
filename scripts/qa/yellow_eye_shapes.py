"""Gaze and blink geometry for the Yellow front rig.

The functions operate on any RGBA canvas. They do not read project artwork.
A pupil is the dark eye mass with its highlight hole filled. At rest the
extracted iris is opaque and the socket is hidden, so the composite matches
the input. Gaze is an integer pixel shift that stays off the surrounding
skin. A blink wipes a skin-colored cover down over that eye. Blink 0
contributes no pixels.
"""

from __future__ import annotations

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None


DARK_MAX = 45
MIN_PUPIL_AREA = 400
CLOSE_DIAMETER = 35
RIM_RADIUS = 8
SKIN_HIT_LIMIT = 20
MAX_SEARCH = 28
FPS = 30
DEMO_FRAMES = 420


def _cv():
    if cv2 is None:
        raise RuntimeError("OpenCV is required for eye geometry")
    return cv2


def _ellipse(diameter):
    size = int(diameter)
    if size % 2 == 0:
        size += 1
    if size < 1:
        size = 1
    return _cv().getStructuringElement(_cv().MORPH_ELLIPSE, (size, size))


def _shift_mask(mask, dx, dy):
    cv = _cv()
    height, width = mask.shape[:2]
    matrix = np.float32([[1, 0, int(dx)], [0, 1, int(dy)]])
    return cv.warpAffine(mask, matrix, (width, height), flags=cv.INTER_NEAREST, borderValue=0)


def shift_rgba(image, dx, dy):
    """Nearest-neighbor shift. Empty space stays transparent."""
    cv = _cv()
    height, width = image.shape[:2]
    matrix = np.float32([[1, 0, int(dx)], [0, 1, int(dy)]])
    return cv.warpAffine(image, matrix, (width, height), flags=cv.INTER_NEAREST, borderValue=0)


def skin_mask(image):
    rgb = image[:, :, :3].astype(np.int16)
    red, green, blue = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    return (image[:, :, 3] > 200) & (blue < 110) & (green > 150) & (red > 180) & ((red - blue) > 80)


def find_pupil_masks(image):
    """Return uint8 masks, image-left to image-right, for each large dark eye."""
    cv = _cv()
    if image.ndim != 3 or image.shape[2] != 4:
        raise ValueError("expected an RGBA image")
    rgb = image[:, :, :3].astype(np.int16)
    dark = ((image[:, :, 3] > 220) & (rgb.max(axis=2) < DARK_MAX)).astype(np.uint8)
    count, labels, stats, _centroids = cv.connectedComponentsWithStats(dark, 8)
    masks = []
    for index in range(1, count):
        if int(stats[index, cv.CC_STAT_AREA]) < MIN_PUPIL_AREA:
            continue
        mask = (labels == index).astype(np.uint8)
        mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, _ellipse(CLOSE_DIAMETER))
        masks.append(mask)
    masks.sort(key=lambda mask: float(np.where(mask > 0)[1].mean()) if np.any(mask) else 0.0)
    return masks


def _fill_color(image, mask):
    cv = _cv()
    ring = cv.dilate(mask, _ellipse(15))
    ring = (ring > 0) & (mask == 0)
    rgb = image[:, :, :3].astype(np.int16)
    white = ring & (image[:, :, 3] > 200) & (rgb.min(axis=2) > 165)
    if int(white.sum()) < 10:
        white = ring & (image[:, :, 3] > 200)
    if not np.any(white):
        raise ValueError("pupil has no surrounding eye color")
    median = np.median(image[white][:, :3], axis=0)
    return np.clip(np.round(median), 0, 255).astype(np.uint8)


def _axis_limit(mask, forbidden, dx, dy):
    last = 0
    for step in range(1, MAX_SEARCH + 1):
        moved = _shift_mask(mask, dx * step, dy * step)
        hit = int(np.count_nonzero((moved > 0) & forbidden))
        if hit > SKIN_HIT_LIMIT:
            return step - 1
        last = step
    return last


def measure_limits(image, masks):
    """Shared full-gaze travel, in working pixels. Y is negative-up in the slider."""
    if not masks:
        raise ValueError("no pupils")
    cv = _cv()
    skin = skin_mask(image)
    lefts, rights, ups, downs = [], [], [], []
    for mask in masks:
        zone = cv.dilate(mask, _ellipse(RIM_RADIUS * 2 + 1))
        forbidden = skin & (zone == 0)
        lefts.append(_axis_limit(mask, forbidden, -1, 0))
        rights.append(_axis_limit(mask, forbidden, 1, 0))
        ups.append(_axis_limit(mask, forbidden, 0, -1))
        downs.append(_axis_limit(mask, forbidden, 0, 1))
    limits = {
        "max_x": int(min(min(lefts), min(rights))),
        "max_up": int(min(ups)),
        "max_down": int(min(downs)),
        "per_eye": [
            {"left": int(lefts[i]), "right": int(rights[i]), "up": int(ups[i]), "down": int(downs[i])}
            for i in range(len(masks))
        ],
    }
    if limits["max_x"] < 1 or limits["max_up"] < 1 or limits["max_down"] < 1:
        raise ValueError("gaze travel is zero: %s" % limits)
    return limits


def gaze_pixels(look_x, look_y, amount, limits):
    """Map sliders to integer pixels. look_y is negative when the gaze is up."""
    x = float(look_x)
    y = float(look_y)
    scale = float(amount)
    if x < -1:
        x = -1
    elif x > 1:
        x = 1
    if y < -1:
        y = -1
    elif y > 1:
        y = 1
    if scale < 0:
        scale = 0
    elif scale > 100:
        scale = 100
    scale /= 100.0
    dx = int(round(x * scale * int(limits["max_x"])))
    y_limit = int(limits["max_up"] if y < 0 else limits["max_down"])
    dy = int(round(y * scale * y_limit))
    return dx, dy


def build_socket_and_iris(image, masks):
    """Socket hides under the opaque rest iris. The iris keeps the original pixels."""
    socket = image.copy()
    iris = np.zeros_like(image)
    colors = []
    for mask in masks:
        color = _fill_color(image, mask)
        colors.append([int(channel) for channel in color])
        selected = mask > 0
        socket[selected, :3] = color
        socket[selected, 3] = 255
        iris[selected] = image[selected]
        iris[selected, 3] = 255
    return socket, iris, colors


def composite_iris(socket, iris, dx, dy):
    moved = shift_rgba(iris, dx, dy)
    out = socket.copy()
    selected = moved[:, :, 3] > 0
    out[selected] = moved[selected]
    return out


def _opening(image, pupil):
    """Solid eye opening covering the pupil and the sclera ring around it."""
    cv = _cv()
    rgb = image[:, :, :3].astype(np.int16)
    opaque = image[:, :, 3] > 200
    neighborhood = cv.dilate(pupil, _ellipse(81))
    bright = opaque & (rgb.min(axis=2) > 160) & (neighborhood > 0)
    opening = np.where((pupil > 0) | bright, 255, 0).astype(np.uint8)
    opening = cv.morphologyEx(opening, cv.MORPH_CLOSE, _ellipse(21))
    opening = np.where(neighborhood > 0, opening, 0).astype(np.uint8)
    # Overlap the surrounding skin by a few pixels so the rim cannot peek out.
    opening = cv.dilate(opening, _ellipse(7))
    opening = np.where(image[:, :, 3] > 200, opening, 0).astype(np.uint8)
    return opening


def _lid_image(image, opening):
    """Skin-colored cover of the eye opening. A blink wipes it from top to bottom."""
    cv = _cv()
    ys, xs = np.where(opening > 0)
    if len(xs) == 0:
        raise ValueError("eye opening is empty")
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    skin = skin_mask(image).astype(np.float32)
    skin[opening > 0] = 0
    sigma = 14.0
    weight = cv.GaussianBlur(skin, (0, 0), sigma)
    weighted = image[:, :, :3].astype(np.float32) * skin[:, :, None]
    blurred_color = cv.GaussianBlur(weighted, (0, 0), sigma)
    safe = np.maximum(weight, 1e-4)[:, :, None]
    color = blurred_color / safe
    fallback = np.array([232, 210, 60], np.float32)
    if float(weight.max()) < 0.05:
        color[:] = fallback
    else:
        weak = weight < 0.05
        color[weak] = fallback
    lid = np.zeros_like(image)
    selected = opening > 0
    lid[selected, :3] = np.clip(np.round(color[selected]), 0, 255).astype(np.uint8)
    lid[selected, 3] = 255
    travel = int(y1 - y0 + 1)
    report = np.clip(np.round(np.median(color[opening > 0], axis=0)), 0, 255).astype(np.uint8)
    return lid, travel, [x0, y0, int(x1 - x0 + 1), int(y1 - y0 + 1)], [int(channel) for channel in report]


def build_eyelids(image, masks):
    lids = []
    travels = []
    boxes = []
    colors = []
    for mask in masks:
        opening = _opening(image, mask)
        lid, travel, box, color = _lid_image(image, opening)
        lids.append(lid)
        travels.append(int(travel))
        boxes.append(box)
        colors.append(color)
    return lids, travels, boxes, colors


def blink_shift(blink, travel):
    value = float(blink)
    if value < 0:
        value = 0
    elif value > 100:
        value = 100
    return int(round(-int(travel) * (100.0 - value) / 100.0))


def reveal_lid(lid, blink):
    """Show the top of the lid. 0 is hidden and 100 is the whole cover."""
    value = float(blink)
    if value <= 0:
        return np.zeros_like(lid)
    if value > 100:
        value = 100
    shown = lid.copy()
    if value >= 100:
        return shown
    opaque = np.where(shown[:, :, 3] > 8)[0]
    if len(opaque) == 0:
        return shown
    y0 = int(opaque.min())
    y1 = int(opaque.max())
    cutoff = y0 + (y1 - y0 + 1) * value / 100.0
    cut = int(np.floor(cutoff))
    if cut < shown.shape[0]:
        shown[max(cut, 0):, :, 3] = 0
    return shown


def composite_lids(base, lids, travels, blinks):
    """blinks is one value per lid, each 0-100. Zero leaves base unchanged.

    `travels` is accepted so callers can keep the measured eye height. The
    cover wipes downward across the eye instead of sliding onto the forehead.
    """
    del travels
    out = base
    for lid, blink in zip(lids, blinks):
        if float(blink) <= 0:
            continue
        out = _over(reveal_lid(lid, blink), out)
    return out


def _over(src, dst):
    alpha = src[:, :, 3:4].astype(np.float32) / 255.0
    if float(alpha.max()) <= 0:
        return dst.copy()
    out = dst.copy()
    src_rgb = src[:, :, :3].astype(np.float32)
    dst_rgb = dst[:, :, :3].astype(np.float32)
    mixed = src_rgb * alpha + dst_rgb * (1.0 - alpha)
    out[:, :, :3] = np.clip(np.round(mixed), 0, 255).astype(np.uint8)
    dst_alpha = dst[:, :, 3].astype(np.float32)
    out_alpha = src[:, :, 3].astype(np.float32) + dst_alpha * (1.0 - alpha[:, :, 0])
    out[:, :, 3] = np.clip(np.round(out_alpha), 0, 255).astype(np.uint8)
    return out


def effective_blink(both, side):
    both = float(both)
    side = float(side)
    if both < 0:
        both = 0
    elif both > 100:
        both = 100
    if side < 0:
        side = 0
    elif side > 100:
        side = 100
    return both if both > side else side


def prepare_eyes(image):
    """Split one RGBA character into socket, iris, and per-eye eyelids."""
    masks = find_pupil_masks(image)
    if len(masks) < 1:
        raise ValueError("no pupil found")
    limits = measure_limits(image, masks)
    socket, iris, fill_colors = build_socket_and_iris(image, masks)
    rest = composite_iris(socket, iris, 0, 0)
    if int(np.abs(rest.astype(np.int16) - image.astype(np.int16)).max()) != 0:
        raise RuntimeError("rest iris does not reconstruct the input")
    lids, travels, boxes, lid_colors = build_eyelids(image, masks)
    closed = composite_lids(rest, lids, travels, [100] * len(lids))
    areas = [int(np.count_nonzero(mask)) for mask in masks]
    return {
        "socket": socket,
        "iris": iris,
        "lids": lids,
        "masks": masks,
        "limits": limits,
        "travels": travels,
        "boxes": boxes,
        "fill_colors": fill_colors,
        "lid_colors": lid_colors,
        "areas": areas,
        "closed": closed,
    }


def _add(keys, frame, value):
    frame = int(frame)
    if keys and keys[-1][0] == frame:
        keys[-1][1] = value
        return
    if keys and frame < keys[-1][0]:
        raise ValueError("keys must increase")
    keys.append([frame, value])


def _block(start, length, value):
    if length < 2:
        raise ValueError("block is too short")
    return [(int(start), value), (int(start + length - 1), value)]


def demo_timeline():
    """14 seconds. Gaze holds, then blinks, then mouth, gaze, blink and fins together.

    The cues are synthetic. They are not a verse and they do not retarget Blue keys.
    """
    directions = (
        (0, 0, 0),
        (-1, 0, 100),
        (1, 0, 100),
        (0, -1, 100),
        (0, 1, 100),
        (-1, -1, 100),
        (1, -1, 100),
        (-1, 1, 100),
        (1, 1, 100),
    )
    look_x, look_y, amount = [], [], []
    for index, (x_value, y_value, amount_value) in enumerate(directions):
        start = index * 16
        for frame, value in _block(start, 16, x_value):
            _add(look_x, frame, value)
        for frame, value in _block(start, 16, y_value):
            _add(look_y, frame, value)
        for frame, value in _block(start, 16, amount_value):
            _add(amount, frame, value)
    _add(look_x, 144, 0)
    _add(look_y, 144, 0)
    _add(amount, 144, 0)
    _add(look_x, 255, 0)
    _add(look_y, 255, 0)
    _add(amount, 255, 0)
    _add(look_x, 280, -1)
    _add(look_y, 280, 0)
    _add(amount, 280, 100)
    _add(look_x, 360, 1)
    _add(look_y, 360, 0.4)
    _add(amount, 360, 100)
    _add(look_x, 419, 0)
    _add(look_y, 419, 0)
    _add(amount, 419, 0)

    both, left, right = [], [], []
    _add(both, 0, 0)
    _add(left, 0, 0)
    _add(right, 0, 0)
    _add(both, 152, 100)
    _add(both, 175, 100)
    _add(both, 176, 0)
    _add(left, 184, 100)
    _add(left, 207, 100)
    _add(left, 208, 0)
    _add(right, 216, 100)
    _add(right, 239, 100)
    _add(right, 240, 0)
    _add(both, 248, 50)
    _add(both, 255, 0)
    _add(both, 300, 100)
    _add(both, 315, 100)
    _add(both, 316, 0)
    _add(both, 419, 0)
    _add(left, 419, 0)
    _add(right, 419, 0)

    mouth, visible = [], []
    _add(mouth, 0, 0)
    _add(visible, 0, 100)
    rhythm = (1, 6, 2, 5, 0, 3, 4, 1)
    for index, shape in enumerate(rhythm):
        _add(mouth, 264 + index * 18, shape)
    _add(mouth, 419, 0)
    _add(visible, 419, 100)

    def ease(pairs):
        keys = []
        for frame, value in pairs:
            _add(keys, frame, value)
        return keys

    keys = [
        {"layer": "FACIAL_CONTROL", "slider": "EYE_LOOK_X", "interpolation": "ease", "keys": look_x},
        {"layer": "FACIAL_CONTROL", "slider": "EYE_LOOK_Y", "interpolation": "ease", "keys": look_y},
        {"layer": "FACIAL_CONTROL", "slider": "EYE_LOOK_AMOUNT", "interpolation": "ease", "keys": amount},
        {"layer": "FACIAL_CONTROL", "slider": "BLINK_BOTH", "interpolation": "hold", "keys": both},
        {"layer": "FACIAL_CONTROL", "slider": "BLINK_LEFT", "interpolation": "hold", "keys": left},
        {"layer": "FACIAL_CONTROL", "slider": "BLINK_RIGHT", "interpolation": "hold", "keys": right},
        {"layer": "FACIAL_CONTROL", "slider": "MOUTH_INDEX", "interpolation": "hold", "keys": mouth},
        {"layer": "FACIAL_CONTROL", "slider": "MOUTH_VISIBLE", "interpolation": "hold", "keys": visible},
        {"layer": "FIN_CONTROL", "slider": "FIN_L_ANGLE", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (300, 12), (360, 0), (419, 0),
        ])},
        {"layer": "FIN_CONTROL", "slider": "FIN_R_ANGLE", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (320, -8), (380, 0), (419, 0),
        ])},
        {"layer": "FIN_CONTROL", "slider": "DORSAL_SWAY", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (330, 6), (390, 0), (419, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_X", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (340, 12), (400, 0), (419, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_Y", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (310, -16), (370, 0), (419, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_ROTATION", "interpolation": "ease", "keys": ease([
            (0, 0), (264, 0), (340, 4), (400, 0), (419, 0),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_SCALE", "interpolation": "ease", "keys": ease([
            (0, 100), (419, 100),
        ])},
        {"layer": "BODY_CONTROL", "slider": "BODY_SQUASH_AMOUNT", "interpolation": "ease", "keys": ease([
            (0, 0), (419, 0),
        ])},
    ]
    return {
        "fps": FPS,
        "demo_frames": DEMO_FRAMES,
        "gaze_end_frame": 144,
        "blink_end_frame": 264,
        "keys": keys,
    }


def value_at(keys, frame):
    current = None
    for key_frame, value in keys:
        if key_frame > frame:
            break
        current = value
    if current is None:
        raise ValueError("no key at frame %s" % frame)
    return current


def channel_keys(timeline, slider):
    for row in timeline["keys"]:
        if row["slider"] == slider:
            return row["keys"]
    raise KeyError(slider)
