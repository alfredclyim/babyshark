"""Register a moving front-view shark back to the rest pose.

Screen pixels are mapped through the character placement and the shark
transform. The mouth crop can then be compared with a rest-pose still.
"""

from __future__ import annotations

import math

import numpy as np


REST_CHARACTER = {
    "anchor": (1800.0, 1200.0),
    "position": (960.0, 616.0),
    "scale": (86.0, 86.0),
    "rotation": 0.0,
}
REST_SHARK = {
    "anchor": (1204.0, 932.0),
    "position": (1804.0, 1332.0),
    "scale": (100.0, 100.0),
    "rotation": 0.0,
}


def _parts(pose):
    anchor = pose["anchor"]
    position = pose["position"]
    scale = pose["scale"]
    theta = math.radians(float(pose["rotation"]))
    return (
        float(anchor[0]), float(anchor[1]),
        float(position[0]), float(position[1]),
        float(scale[0]) / 100.0, float(scale[1]) / 100.0,
        math.cos(theta), math.sin(theta),
    )


def layer_to_parent(point, pose):
    ax, ay, px, py, sx, sy, cos, sin = _parts(pose)
    dx = (point[0] - ax) * sx
    dy = (point[1] - ay) * sy
    return (px + dx * cos - dy * sin, py + dx * sin + dy * cos)


def parent_to_layer(point, pose):
    ax, ay, px, py, sx, sy, cos, sin = _parts(pose)
    rx = point[0] - px
    ry = point[1] - py
    dx = rx * cos + ry * sin
    dy = -rx * sin + ry * cos
    return (ax + dx / sx, ay + dy / sy)


def screen_to_art(point, character, shark):
    return parent_to_layer(parent_to_layer(point, character), shark)


def art_to_screen(point, character, shark):
    return layer_to_parent(layer_to_parent(point, shark), character)


def rest_to_current(point, character, shark, rest_character=None, rest_shark=None):
    rest_character = rest_character or REST_CHARACTER
    rest_shark = rest_shark or REST_SHARK
    art = screen_to_art(point, rest_character, rest_shark)
    return art_to_screen(art, character, shark)


def _parent_to_layer_arrays(xs, ys, pose):
    ax, ay, px, py, sx, sy, cos, sin = _parts(pose)
    rx = xs - px
    ry = ys - py
    dx = rx * cos + ry * sin
    dy = -rx * sin + ry * cos
    return ax + dx / sx, ay + dy / sy


def _layer_to_parent_arrays(xs, ys, pose):
    ax, ay, px, py, sx, sy, cos, sin = _parts(pose)
    dx = (xs - ax) * sx
    dy = (ys - ay) * sy
    return px + dx * cos - dy * sin, py + dx * sin + dy * cos


def sample_registered(image, box, character, shark, rest_character=None, rest_shark=None):
    """Pull the rest-pose crop out of a frame that has the current pose."""
    rest_character = rest_character or REST_CHARACTER
    rest_shark = rest_shark or REST_SHARK
    x0, y0, x1, y1 = [int(value) for value in box]
    ys, xs = np.mgrid[y0:y1, x0:x1]
    xs = xs.astype(np.float64)
    ys = ys.astype(np.float64)
    art_x, art_y = _parent_to_layer_arrays(*_parent_to_layer_arrays(xs, ys, rest_character), rest_shark)
    current_x, current_y = _layer_to_parent_arrays(*_layer_to_parent_arrays(art_x, art_y, shark), character)
    return _bilinear(image, current_x, current_y)


def _bilinear(image, xs, ys):
    height, width = image.shape[:2]
    x0 = np.floor(xs).astype(np.int32)
    y0 = np.floor(ys).astype(np.int32)
    x1 = x0 + 1
    y1 = y0 + 1
    valid = (x0 >= 0) & (y0 >= 0) & (x1 < width) & (y1 < height)
    x0c = np.clip(x0, 0, width - 1)
    x1c = np.clip(x1, 0, width - 1)
    y0c = np.clip(y0, 0, height - 1)
    y1c = np.clip(y1, 0, height - 1)
    wx = (xs - np.floor(xs)).astype(np.float32)[..., None]
    wy = (ys - np.floor(ys)).astype(np.float32)[..., None]
    top = image[y0c, x0c].astype(np.float32) * (1.0 - wx) + image[y0c, x1c].astype(np.float32) * wx
    bottom = image[y1c, x0c].astype(np.float32) * (1.0 - wx) + image[y1c, x1c].astype(np.float32) * wx
    sampled = top * (1.0 - wy) + bottom * wy
    return sampled, valid
