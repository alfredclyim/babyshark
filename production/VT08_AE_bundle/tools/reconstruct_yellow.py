"""Recover a source-level VT06 Yellow track and prepare local AE02 footage.

The approved flattened clip is used to identify original frames and recover
the small mouth overlays on mouthless sources. Color and alpha for the body
are generated exclusively from the originals.
"""
from dataclasses import dataclass
import csv
from itertools import islice
import json
from pathlib import Path
import subprocess

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ORIGINALS = ROOT.parents[1] / "assets/source/yellow-video"
MEDIA = ROOT / "media"
QA = ROOT / "qa/ae02"
REFERENCE = ROOT / "source/reference/VT06D8R1_preview.mp4"
GUIDE = MEDIA / "yellow_VT06_PROXY_alpha.mov"
NAMES = ("YS03", "YT05", "YV01", "YV02", "YV03", "YV04", "YV05", "YT06", "YS04")
FPS, W, H, LENGTH = 24, 1280, 720, 432
MOUTH_W, MOUTH_H = 128, 96


@dataclass(frozen=True)
class Segment:
    source: str
    start: int
    stop: int
    first: int
    last: int
    fit_start: int
    fit_stop: int

    def mapping(self, first=None, last=None):
        return np.rint(np.linspace(self.first if first is None else first,
                                   self.last if last is None else last,
                                   self.stop - self.start)).astype(int)


# Clip cuts and candidate endpoints were identified by comparing every original
# against VT06. recover() checks the alternatives and measures fit confidence.
SEGMENTS = (
    Segment("YS03", 0, 55, 0, 51, 38, 55),
    Segment("YT05", 55, 152, 27, 120, 55, 152),
    Segment("YV01", 152, 230, 0, 77, 152, 230),
    Segment("YV05", 230, 258, 116, 143, 230, 258),
    Segment("YV02", 258, 362, 27, 130, 258, 362),
    Segment("YT06", 362, 393, 46, 103, 362, 393),
    Segment("YS04", 393, 432, 6, 44, 393, 404),
)


def read_video(path):
    cap = cv.VideoCapture(str(path), cv.CAP_FFMPEG)
    if not cap.isOpened() or abs(cap.get(cv.CAP_PROP_FPS) - FPS) > .01:
        raise ValueError(f"Expected a readable 24 fps video at {path}")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield frame
    finally:
        cap.release()


def alpha_planes(path, width, height):
    args = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
            "-vf", "alphaextract,format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as process:
        while raw := process.stdout.read(width * height):
            yield np.frombuffer(raw, dtype=np.uint8).reshape(height, width)
        if process.wait():
            raise RuntimeError(f"Could not decode alpha from {path}")


def encode(path, width, height, frames):
    args = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
            "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-", "-an", "-c:v",
            "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
            "-alpha_bits", "16", "-threads", "2", str(path)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as process:
        count = 0
        try:
            for frame in frames:
                assert frame.shape == (height, width, 4), (path, frame.shape)
                process.stdin.write(np.ascontiguousarray(frame).tobytes())
                count += 1
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError(f"Failed to write {path}")
    return count


def key(frame):
    b, g, r = cv.split(frame.astype(np.int16))
    alpha = np.clip((44 - g + np.maximum(b, r))/37, 0, 1).astype(np.float32)
    _, labels, stats, _ = cv.connectedComponentsWithStats((alpha > .55).astype(np.uint8))
    if len(stats) < 2:
        raise ValueError("Yellow source frame has no foreground")
    foreground = labels == 1 + stats[1:, cv.CC_STAT_AREA].argmax()
    alpha *= cv.dilate(foreground.astype(np.uint8), np.ones((5, 5), np.uint8))
    return alpha


def keyed_frame(frame, alpha):
    rgb = frame.copy()
    b, g, r = cv.split(rgb)
    rgb[:, :, 1] = np.where(alpha < .99, np.minimum(g, np.maximum(b, r)), g)
    rgb[alpha == 0] = 0
    return np.dstack([rgb, np.rint(alpha * 255).astype(np.uint8)])


def box(alpha):
    return cv.boundingRect((alpha > .5).astype(np.uint8))


def descriptor(frame, alpha):
    x, y, w, h = box(alpha)
    if not w:
        return np.zeros(40 * 40 * 4, np.float32)
    rgb = cv.resize(frame[y:y+h, x:x+w], (40, 40), interpolation=cv.INTER_AREA).astype(np.float32)/255
    mask = cv.resize(alpha[y:y+h, x:x+w], (40, 40), interpolation=cv.INTER_AREA)
    return np.dstack([rgb * mask[:, :, None], .75 * mask]).ravel()


def discover():
    """Score every local original frame against the reference foreground."""
    original = {}
    all_descriptors = []
    offset = 0
    for name in NAMES:
        desc = []
        for frame in read_video(ORIGINALS / f"{name}.mp4"):
            height, width = frame.shape[:2]
            desc.append(descriptor(frame, key(frame)))
        original[name] = {"width": width, "height": height, "frames": len(desc), "column": offset}
        offset += len(desc)
        all_descriptors.extend(desc)
        print(f"Scanned {name}: {len(desc)} source frames", flush=True)

    guide = list(alpha_planes(GUIDE, W, H))
    assert len(guide) == LENGTH
    ref = [descriptor(frame, guide[i].astype(np.float32)/255)
           for i, frame in enumerate(islice(read_video(REFERENCE), LENGTH))]
    a, b = np.array(ref), np.array(all_descriptors)
    distances = np.maximum(0, ((a*a).sum(1)[:, None] + (b*b).sum(1)[None, :] - 2*a@b.T)/a.shape[1])
    return guide, original, distances


def recover(segment, original, distances):
    """Verify the coherent rate against competing endpoint fits and shot IDs."""
    clip = original[segment.source]
    t = np.arange(segment.fit_start, segment.fit_stop)
    columns = slice(clip["column"], clip["column"] + clip["frames"])
    local = distances[t, columns]
    candidates = []
    for first in range(max(0, segment.first-4), segment.first+5):
        for last in range(segment.last-4, segment.last+5):
            guessed = segment.mapping(first, last)[t-segment.start]
            score = float(np.mean(np.minimum(.04, local[np.arange(len(t)), guessed])))
            candidates.append((score, first, last, guessed.tolist()))
    # The edge-clipped exit has several indistinguishable fits. Favor the
    # observed consecutive cadence rather than choosing an arbitrary tied rate.
    candidates.sort(key=lambda row: (row[0], abs(row[1]-segment.first)+abs(row[2]-segment.last)))
    best = candidates[0]
    chosen = segment.mapping()
    idx = chosen[t-segment.start]
    score = local[np.arange(len(t)), idx]
    chosen_score = float(np.mean(np.minimum(.04, score)))
    assert chosen_score <= best[0]+.00012 and chosen_score < .006, (segment, best, chosen_score)
    coherent = int(np.count_nonzero(score <= local.min(axis=1)+.0007))
    clip_votes = int(np.count_nonzero(local.min(axis=1) <= distances[t].min(axis=1)+.0007))
    straight = [row for row in candidates if row[3] != idx.tolist()]
    return chosen, {"source": segment.source, "start_frame": segment.start, "end_frame_exclusive": segment.stop,
                    "source_first": int(chosen[0]), "source_last": int(chosen[-1]),
                    "unclipped_scored_frames": len(t), "coherent_nearest_matches": coherent,
                    "source_clip_votes": clip_votes, "mean_descriptor_mse": chosen_score,
                    "median_descriptor_mse": float(np.median(score)),
                    "next_distinct_rate_mean_mse": straight[0][0],
                    "edge_clipped_inference": segment.source in ("YS03", "YS04")}


def fit(frame, alpha, reference, target, scale_hint, vertical_hint, previous):
    """Fit uniform scale and translation in the visible reference area."""
    sx, sy, sw, sh = box(alpha)
    x, y, w, h = box(target)
    if not w:
        return None
    clipped = x == 0 or x+w >= W or y == 0 or y+h >= H
    scale = scale_hint if clipped else (w/sw+h/sh)/2
    tx = (x+w if x == 0 else x) - scale*(sx+sw if x == 0 else sx)
    ty = y - scale*sy
    if clipped:
        prior_y = previous[2] if previous is not None else vertical_hint
        if w < 380 or abs(prior_y-ty) > 22:
            ty = prior_y
    if w < 74:
        return scale, tx, ty

    x0, x1 = max(0, x-8), min(W, x+w+8)
    y0, y1 = max(0, y-8), min(H, y+h+8)
    ow, oh = (x1-x0)//2, (y1-y0)//2
    r = reference[y0:y1, x0:x1].astype(np.float32)/255
    a = target[y0:y1, x0:x1]
    ref = cv.resize(np.dstack((r*a[:, :, None], a)), (ow, oh), interpolation=cv.INTER_AREA)
    source = np.dstack((frame.astype(np.float32)/255*alpha[:, :, None], alpha))
    source = cv.resize(source, (frame.shape[1]//2, frame.shape[0]//2), interpolation=cv.INTER_AREA)
    norm = max(1, float((ref[:, :, 3] > .25).sum()))

    def score(p):
        s, px, py = p
        transform = np.float32([[s, 0, (px-x0)/2], [0, s, (py-y0)/2]])
        image = cv.warpAffine(source, transform, (ow, oh))
        delta = abs(image-ref)
        error = np.minimum(delta[:, :, :3], .22).sum()/3 + .72*delta[:, :, 3].sum()
        prior = abs(s-scale)*.16 if clipped else 0
        return error/norm + prior

    best = (scale, tx, ty)
    value = score(best)
    for steps in ((.012, 7, 7), (.004, 2, 2), (.0012, .65, .65)):
        for _ in range(2):
            for axis, step in enumerate(steps):
                for change in (-step, step):
                    trial = list(best)
                    trial[axis] += change
                    candidate = score(trial)
                    if candidate < value:
                        best, value = tuple(trial), candidate
    return best


def smoothstep(x):
    x = min(1., max(0., x))
    return x*x*(3-2*x)


def exit_offset(frame):
    """Route the leftward swim below Mommy while preserving source timing."""
    departure = smoothstep((frame-378)/23)
    return (-42*departure, 316*departure*(1-smoothstep((frame-414)/13)))


def mouth_patch(reference, transformed, alpha, pose_box):
    """Find the VT06 mouth inside the source belly and return a local RGBA patch."""
    x, y, w, h = pose_box
    if not w:
        return np.zeros((MOUTH_H, MOUTH_W, 4), np.uint8), [0, 0], 0
    x0, x1 = max(0, int(x+w*.20)), min(W, int(x+w*.80))
    y0, y1 = max(0, int(y+h*.29)), min(H, int(y+h*.94))
    r = reference[y0:y1, x0:x1].astype(np.int16)
    body = transformed[y0:y1, x0:x1].astype(np.int16)
    interior = cv.erode((alpha[y0:y1, x0:x1] > .95).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    b, g, red = cv.split(r)
    # The unmodified sources have a bright pale belly. VT06 mouths are rose to
    # maroon, including the closed smile. Dark fin edges and eye pupils are excluded.
    seed = ((red-g > 17) & (b-g > 7) & (body.min(2) > 110)
            & ((body-r).mean(2) > 9) & interior).astype(np.uint8)
    n, labels, stats, centroids = cv.connectedComponentsWithStats(seed)
    valid = [(i, int(v[cv.CC_STAT_AREA])) for i, v in enumerate(stats[1:], 1)
             if v[cv.CC_STAT_WIDTH] > 4 and v[cv.CC_STAT_HEIGHT] > 2
             and 12 <= v[cv.CC_STAT_AREA] < 9000]
    patch = np.zeros((MOUTH_H, MOUTH_W, 4), np.uint8)
    if not valid:
        return patch, [0, 0], 0
    component, pixels = max(valid, key=lambda row: row[1])
    cx, cy = centroids[component]
    ox = max(0, min(W-MOUTH_W, round(cx+x0)-MOUTH_W//2))
    oy = max(0, min(H-MOUTH_H, round(cy+y0)-MOUTH_H//2))
    shape = np.uint8(labels == component)
    contours, _ = cv.findContours(shape, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    cv.drawContours(shape, contours, -1, 1, thickness=cv.FILLED)
    matte = cv.GaussianBlur(cv.dilate(shape, np.ones((3, 3), np.uint8))*255, (5, 5), .8)
    Y, X = np.where(matte > 0)
    px, py = X+x0-ox, Y+y0-oy
    use = (px >= 0) & (px < MOUTH_W) & (py >= 0) & (py < MOUTH_H)
    px, py, X, Y = px[use], py[use], X[use], Y[use]
    patch[py, px, :3] = reference[Y+y0, X+x0]
    patch[py, px, 3] = matte[Y, X]
    return patch, [int(ox), int(oy)], int(pixels)


def compose_tile(source, a, mouth, at):
    bg = np.full_like(source, 128)
    proof = np.uint8(np.rint(source*a[:, :, None]+bg*(1-a[:, :, None])))
    x, y = at
    w, h = MOUTH_W, MOUTH_H
    if np.any(mouth[:, :, 3]):
        opacity = mouth[:, :, 3:4].astype(np.float32)/255
        proof[y:y+h, x:x+w] = np.uint8(np.rint(mouth[:, :, :3]*opacity+proof[y:y+h, x:x+w]*(1-opacity)))
    return proof


def tile(frame, label):
    pane = cv.resize(frame, (426, 240), interpolation=cv.INTER_AREA)
    cv.rectangle(pane, (0, 0), (425, 20), (24, 24, 24), -1)
    cv.putText(pane, label, (5, 15), cv.FONT_HERSHEY_SIMPLEX, .44, (255,255,255), 1, cv.LINE_AA)
    return pane


def prepare():
    cv.setNumThreads(2)
    QA.mkdir(parents=True, exist_ok=True)
    guide, original, distances = discover()
    ref_stream = read_video(REFERENCE)
    patches = []
    results, metrics, tiles = [], [], []
    source_alpha = {}
    for spec in SEGMENTS:
        mapping, evidence = recover(spec, original, distances)
        metrics.append(evidence)
        clip = original[spec.source]
        selected = set(mapping)
        frames = {}
        name = f"media/ae02_{spec.source}_alpha.mov"

        def key_source():
            for frame_no, frame in enumerate(read_video(ORIGINALS / f"{spec.source}.mp4")):
                alpha = key(frame)
                rgba = keyed_frame(frame, alpha)
                if frame_no in selected:
                    frames[frame_no] = rgba
                yield rgba

        n = encode(ROOT/name, clip["width"], clip["height"], key_source())
        assert n == clip["frames"]
        amin, amax, mixed = 255, 0, 0
        for plane in alpha_planes(ROOT/name, clip["width"], clip["height"]):
            lo, hi = int(plane.min()), int(plane.max())
            amin, amax = min(amin,lo), max(amax,hi)
            mixed += lo != hi
        assert amin == 0 and amax == 255 and mixed == n
        source_alpha[spec.source] = {"path":name, "decoded_frames":n, "mixed":mixed, "range":[amin,amax]}

        # Derive an unclipped scale for the left-edge entry/exit.
        estimates, vertical_estimates = [], []
        for t in range(spec.fit_start, spec.fit_stop):
            a = frames[mapping[t-spec.start]][:, :, 3] / 255
            ref_box = box(guide[t]/255)
            src_box = box(a)
            if ref_box[0] > 1 and ref_box[0]+ref_box[2] < W-1:
                observed_scale = ref_box[3] / src_box[3]
                estimates.append(observed_scale)
                vertical_estimates.append(ref_box[1] - observed_scale*src_box[1])
        scale_hint = float(np.median(estimates))
        vertical_hint = float(np.median(vertical_estimates))
        rows = []
        previous = None
        singing = spec.source.startswith("YV")
        for local, source_idx in enumerate(mapping):
            t = spec.start + local
            reference = next(ref_stream)
            image = frames[source_idx]
            frame, alpha = image[:, :, :3].copy(), image[:, :, 3].astype(np.float32)/255
            target = guide[t].astype(np.float32)/255
            geometry = fit(frame, alpha, reference, target, scale_hint, vertical_hint, previous)
            visible = geometry is not None
            if visible:
                previous = geometry
            else:
                _, _, sw, _ = box(alpha)
                geometry = previous or (scale_hint, -scale_hint*(box(alpha)[0]+sw)-5, 0)
            scale, tx, ty = geometry
            transform = np.float32([[scale, 0, tx], [0, scale, ty]])
            patch = np.zeros((MOUTH_H, MOUTH_W, 4), np.uint8)
            mouth_pos = [0, 0]
            mouth_pixels = 0
            iou, mae = None, None
            if visible:
                transformed_a = cv.warpAffine(alpha, transform, (W,H))
                transformed = cv.warpAffine(frame, transform, (W,H))
                v, r = transformed_a >= .5, target >= .5
                iou = float(np.count_nonzero(v&r)/max(1,np.count_nonzero(v|r)))
                core = (transformed_a > .98) & (target > .98)
                if np.any(core):
                    mae = float(np.abs(transformed.astype(np.int16)-reference.astype(np.int16))[core].mean())
                if singing:
                    patch, mouth_pos, mouth_pixels = mouth_patch(reference, transformed, transformed_a, box(target))
                if local in (0,len(mapping)//2,len(mapping)-1) or t in (10,38,170,245,301,358,395,404,414):
                    compare = compose_tile(transformed, transformed_a, patch, mouth_pos)
                    label = f"{t/FPS:05.2f}s | {spec.source} src {source_idx}"
                    tiles.append(np.hstack([tile(reference, "VT06 | "+label), tile(compare, "Recovered | "+label)]))
            patches.append(patch)
            offset_x, offset_y = exit_offset(t)
            rows.append({"frame": t, "source_frame": int(source_idx),
                         "position": [round(tx,5),round(ty,5)], "scale": round(100*scale,6),
                         "exit_offset_x": round(offset_x,5), "exit_offset_y": round(offset_y,5), "visible": visible,
                         "mouth_position":mouth_pos, "mouth_visible":mouth_pixels > 0,
                         "matte_iou":iou,"opaque_rgb_mae":mae})
        results.append({"source":spec.source,"start_frame":spec.start,"end_frame":spec.stop,
                        "source_count":n,"width":clip["width"],"height":clip["height"],
                        "media":name,"singing":singing,"frames":rows})
        print(f"Recovered {spec.source}: {spec.start}-{spec.stop-1}", flush=True)
    ref_stream.close()
    assert encode(MEDIA/"ae02_yellow_mouth_alpha.mov", MOUTH_W, MOUTH_H, patches) == LENGTH
    mouth_alpha = list(alpha_planes(MEDIA/"ae02_yellow_mouth_alpha.mov", MOUTH_W, MOUTH_H))
    mouth_count = sum(bool(np.any(p)) for p in mouth_alpha)
    assert len(mouth_alpha) == LENGTH and mouth_count == sum(f["mouth_visible"] for s in results for f in s["frames"])
    all_rows = [(s["source"], f) for s in results for f in s["frames"]]
    assert [f["frame"] for _, f in all_rows] == list(range(LENGTH))
    assert np.median([f["matte_iou"] for _, f in all_rows if f["matte_iou"] is not None]) > .95
    assert mouth_count == sum(len(s["frames"]) for s in results if s["singing"])
    manifest = {"version":"VT08-AE-02", "fps":FPS,"width":W,"height":H,"yellow_frames":LENGTH,
                "mouth_media":"media/ae02_yellow_mouth_alpha.mov","segments":results}
    (ROOT/"data/ae02_yellow_manifest.json").write_text(json.dumps(manifest,separators=(",",":"))+"\n")
    fields = ["source","frame","source_frame","x","y","scale","exit_offset_x","exit_offset_y","visible","mouth_visible","matte_iou","opaque_rgb_mae"]
    with (ROOT/"data/ae02_yellow_frames.csv").open("w",newline="") as output:
        writer = csv.writer(output,lineterminator="\n")
        writer.writerow(fields)
        for source, row in all_rows:
            writer.writerow([source,row["frame"],row["source_frame"],*row["position"],row["scale"],
                             row["exit_offset_x"],row["exit_offset_y"],row["visible"],row["mouth_visible"],row["matte_iou"],row["opaque_rgb_mae"]])
    summary = {"analyzed_originals":original,"candidate_original_frame_count":sum(c["frames"] for c in original.values()),
               "segments":metrics,"used_source_alpha":source_alpha,"detected_mouth_frames":mouth_count,
               "eligible_mouth_frames":sum(len(s["frames"]) for s in results if s["singing"]),
               "median_matte_iou":float(np.median([f["matte_iou"] for _,f in all_rows if f["matte_iou"] is not None])),
               "unmatched_originals":[name for name in NAMES if name not in source_alpha],
               "method":"Nearest 40x40 foreground image against nine originals with coherent rate fitting, then per-frame uniform-scale silhouette and color alignment."}
    (QA/"source_reconstruction_metrics.json").write_text(json.dumps(summary,indent=2)+"\n")
    for first in range(0,len(tiles),8):
        assert cv.imwrite(str(QA/f"source_comparison_{first//8+1}.jpg"),np.vstack(tiles[first:first+8]))
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    prepare()
