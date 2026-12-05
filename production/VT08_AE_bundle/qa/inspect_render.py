"""Decode the AE render, verify alpha, and document handoff and shot boundaries."""
from pathlib import Path
import json
import subprocess

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "qa"
W, H, FPS = 1280, 720, 24
MOMMY_START = 384
RENDER = QA / "VT08_AE01_alpha_validation.mov"
MUTED = QA / "VT08_AE01_mouth_muted_frame_574.mov"
HANDOFF_MOMMY = QA / "VT08_AE01_mommy_only_handoff.mov"
F2 = ROOT / "source/reference/VT07F2_preview.mp4"
PROXY = ROOT / "media/yellow_VT06_PROXY_alpha.mov"


def frames(path, pixel_format="bgra", channels=4):
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
               "-f", "rawvideo", "-pix_fmt", pixel_format, "-"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    frame_bytes = W * H * channels
    with process.stdout as stream:
        for index in range(10000):
            raw = stream.read(frame_bytes)
            if not raw:
                break
            assert len(raw) == frame_bytes, (path, index)
            yield index, np.frombuffer(raw, dtype=np.uint8).reshape(H, W, channels)
    assert process.wait() == 0, path


def media_info(path):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))


def proof(frame):
    y, x = np.indices((H, W))
    grid = np.where((x//32+y//32)%2, 173, 109).astype(np.float32)
    alpha = frame[:, :, 3:4].astype(np.float32) / 255
    # AE's High Quality with Alpha template exports premultiplied RGB.
    return np.clip(frame[:, :, :3].astype(np.float32) + grid[:, :, None]*(1-alpha), 0, 255).astype(np.uint8)


def tile(image, label, size=(360, 203)):
    pane = cv.resize(image, size, interpolation=cv.INTER_AREA)
    cv.rectangle(pane, (0, 0), (size[0], 22), (25, 25, 25), -1)
    cv.putText(pane, label, (7, 15), cv.FONT_HERSHEY_SIMPLEX, .46, (255, 255, 255), 1, cv.LINE_AA)
    return pane


def sheet(tiles, cols, path):
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    output = np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)])
    assert cv.imwrite(str(path), output)


manifest = json.loads((ROOT / "data/ae_manifest.json").read_text())
boundaries = [MOMMY_START+s["start_frame"] for s in manifest["shots"][1:]]
selected = [440, 503, 574, 644, 708, 762]
handoff_samples = list(range(372, 445, 6))
comparison = sorted(set([n for b in boundaries for n in (b-1, b)] + selected))
needed = set(handoff_samples + comparison)

codec = media_info(RENDER)
video = next(stream for stream in codec["streams"] if stream["codec_type"] == "video")
assert (video["codec_name"], video["profile"], video["width"], video["height"],
        video["r_frame_rate"], int(video["nb_frames"])) == ("prores", "4444", W, H, "24/1", 783)
assert "yuva" in video["pix_fmt"]

proxy_masks = {i: frame[:, :, 3] >= 128 for i, frame in frames(PROXY) if 372 <= i <= 426}
overlaps = []
for frame_number, frame in frames(HANDOFF_MOMMY):
    i = frame_number+372
    if i in proxy_masks:
        crossing = int(np.count_nonzero((frame[:, :, 3] >= 128) & proxy_masks[i]))
        if crossing:
            overlaps.append({"frame": i, "seconds": i/FPS, "silhouette_intersection_pixels": crossing})
assert frame_number == 72 and overlaps
visual, actual = {}, {}
transparent_frames = []
total_zero = 0
alpha_min, alpha_max, mixed = 255, 0, 0
for i, frame in frames(RENDER):
    alpha = frame[:, :, 3]
    lo, hi = int(alpha.min()), int(alpha.max())
    alpha_min, alpha_max = min(alpha_min, lo), max(alpha_max, hi)
    mixed += (lo != hi)
    total_zero += int(np.count_nonzero(alpha == 0))
    if hi == 0:
        transparent_frames.append(i)
    if i in needed:
        visual[i] = proof(frame)
    if i in comparison:
        actual[i] = frame.copy()
assert i == 782 and alpha_min == 0 and alpha_max == 255 and mixed > 0
assert all(i in transparent_frames for i in range(10))
assert all(i in transparent_frames for i in range(779, 783))
sheet([tile(visual[i], f"{i/FPS:.3f}s | frame {i}") for i in handoff_samples], 4, QA/"ae_handoff_review.jpg")

reference = {i+MOMMY_START: frame for i,frame in frames(F2,"bgr24",3) if i+MOMMY_START in comparison}
tiles, color_stats = [], []
for i in comparison:
    image, f2 = actual[i], reference[i]
    roi = image[:, :, 3] >= 254
    # Yellow is present in the first boundary's reference interval.
    if i >= 427 and np.any(roi):
        delta = image[:, :, :3].astype(np.int16)[roi] - f2.astype(np.int16)[roi]
        color_stats.append({"frame":i, "mean_absolute_opaque_rgb_delta":float(np.abs(delta).mean()),
                            "mean_signed_opaque_bgr_delta": delta.mean(axis=0).tolist()})
    tiles.extend([tile(visual[i], f"AE   {i/FPS:.3f}s | {i}"), tile(f2, f"F2   {i/FPS:.3f}s | {i-MOMMY_START}")])
sheet(tiles, 4, QA/"ae_f2_boundary_review.jpg")

muted = list(frames(MUTED))
assert len(muted) == 1
on = actual[574]
off = muted[0][1]
diff = np.max(np.abs(on[:,:,:3].astype(np.int16)-off[:,:,:3].astype(np.int16)), axis=2)
ys, xs = np.where(diff > 20)
assert len(xs) > 100
bounds = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
assert bounds[2]-bounds[0] < 100 and bounds[3]-bounds[1] < 100, bounds
alpha_delta = np.abs(on[:,:,3].astype(np.int16)-off[:,:,3].astype(np.int16))
mask_differences = int(np.count_nonzero(alpha_delta))
max_mask_delta = int(alpha_delta.max())
assert max_mask_delta <= 1, max_mask_delta
mouth_tiles = [
    tile(proof(on)[240:500, 510:770], "23.917s | Mouth layers enabled"),
    tile(proof(off)[240:500, 510:770], "23.917s | Mouth layers hidden"),
]
sheet(mouth_tiles,2,QA/"ae_mouth_independence_review.jpg")

report = {
    "render_video": {k:video[k] for k in ("codec_name","profile","pix_fmt","width","height","r_frame_rate","nb_frames","duration")},
    "alpha_min_max":[alpha_min,alpha_max],
    "nonconstant_alpha_frames":mixed,
    "transparent_pixel_fraction":total_zero/(783*W*H),
    "fully_transparent_frames":transparent_frames,
    "boundaries_frames":boundaries,
    "boundary_times_seconds":[i/FPS for i in boundaries],
    "f2_opaque_color_comparison":color_stats,
    "handoff_render_overlap":overlaps,
    "mouth_mute":{"frame":574,"changed_pixels_above_20":len(xs),"change_bounds_xyxy":bounds,
                  "changed_alpha_pixels":mask_differences,"max_8bit_alpha_delta":max_mask_delta},
}
(QA/"ae_render_audit.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps({k:v for k,v in report.items() if k not in ("handoff_render_overlap", "f2_opaque_color_comparison")},indent=2))
print("Handoff overlap frames:",len(overlaps),"first:",overlaps[:1],"last:",overlaps[-1:])
