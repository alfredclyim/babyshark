"""Measure the front-view fin renders and write review sheets, encodes, and QA notes."""
from pathlib import Path
import hashlib
import subprocess
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/BS01-B01-R3"
PROBES = OUT / "probe_frames"
QA = OUT / "qa_frames"
BASELINE = ROOT / "output/BS01-B01-R2-R2C-R1/qa_frames/m0_g4_b0.png"
OLD_QA = ROOT / "output/BS01-B01-R2-R2C-R1/qa_frames"
BG = (233, 233, 230, 255)
SEQUENCES = {
    "FRONT_FIN_INDEPENDENT": 240,
    "FRONT_FIN_SWIM": 240,
    "FRONT_FIN_GREETING": 180,
    "FRONT_SINGING_WITH_FINS": 240,
    "FRONT_FIN_STRESS_TEST": 240,
}
# Review comp places the 2400x1600 art at 94% with its center at this point.
REVIEW_POS = np.array([993.4, 587.5])
REVIEW_SCALE = 0.94
ART_CENTER = np.array([1200.0, 800.0])


def read(path):
    return np.array(Image.open(path).convert("RGBA"))


def frame_path(name, index):
    return OUT / f"{name}_frames" / f"frame_{index:04d}.png"


def changed(a, b):
    return np.any(a != b, axis=2)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def composite(image, color=BG):
    base = Image.new("RGBA", image.size, color)
    base.alpha_composite(image)
    return base.convert("RGB")


def fit(image, box):
    copy = image.copy()
    copy.thumbnail(box, Image.Resampling.LANCZOS)
    return copy


def art_to_review_mask(mask):
    """Nearest-neighbour map of a 2400x1600 mask into the 1920x1080 review frame."""
    height, width = 1080, 1920
    ys, xs = np.mgrid[0:height, 0:width]
    ax = ART_CENTER[0] + (xs - REVIEW_POS[0]) / REVIEW_SCALE
    ay = ART_CENTER[1] + (ys - REVIEW_POS[1]) / REVIEW_SCALE
    valid = (ax >= 0) & (ay >= 0) & (ax < mask.shape[1] - 1) & (ay < mask.shape[0] - 1)
    ix = np.clip(np.rint(ax).astype(int), 0, mask.shape[1] - 1)
    iy = np.clip(np.rint(ay).astype(int), 0, mask.shape[0] - 1)
    return mask[iy, ix] & valid


def dilate(mask, radius):
    from scipy import ndimage
    return ndimage.binary_dilation(mask, iterations=radius)


def encode(name, frames, gif=True):
    folder = OUT / f"{name}_frames"
    mp4 = OUT / f"{name}.mp4"
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=0xE9E9E6:s=1920x1080:r=30",
        "-framerate", "30", "-i", str(folder / "frame_%04d.png"),
        "-filter_complex", "[0][1]overlay=format=auto:shortest=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        "-movflags", "+faststart", str(mp4),
    ])
    if gif:
        gif_path = OUT / f"{name}.gif"
        subprocess.check_call([
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=0xE9E9E6:s=960x540:r=15",
            "-framerate", "30", "-i", str(folder / "frame_%04d.png"),
            "-filter_complex",
            "[1:v]fps=15,scale=960:540:flags=lanczos,format=rgba[fg];"
            "[0:v][fg]overlay=format=auto:shortest=1,split[s0][s1];"
            "[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer",
            str(gif_path),
        ])


def crop_alpha(image, pad=24):
    arr = np.array(image)
    ys, xs = np.nonzero(arr[:, :, 3] > 12)
    if len(xs) == 0:
        return image
    box = (
        max(0, int(xs.min()) - pad),
        max(0, int(ys.min()) - pad),
        min(image.width, int(xs.max()) + pad),
        min(image.height, int(ys.max()) + pad),
    )
    return image.crop(box)


def label_sheet(rows, path, tile, thumb_box, crop=None, alpha_crop=False):
    width, height = tile
    canvas = Image.new("RGB", (width * len(rows[0]), height * len(rows)), "#e9e9e6")
    draw = ImageDraw.Draw(canvas)
    for y, row in enumerate(rows):
        for x, (label, source) in enumerate(row):
            image = Image.open(source).convert("RGBA")
            if crop:
                image = image.crop(crop)
            if alpha_crop:
                image = crop_alpha(image)
            placed = composite(fit(image, thumb_box))
            canvas.paste(placed, (x * width + (width - placed.width) // 2, y * height + 22))
            draw.text((x * width + 8, y * height + 4), label, fill="black")
    canvas.save(path)


def main():
    notes = []
    neutral = read(PROBES / "neutral.png")
    baseline = read(BASELINE)
    neutral_diff = int(changed(neutral, baseline).sum())
    notes.append(f"neutral_vs_r2c_r1_changed {neutral_diff} max {int(np.abs(neutral.astype(int) - baseline.astype(int)).max())}")

    missing = []
    blanks = []
    sizes = {}
    for name, count in SEQUENCES.items():
        for index in range(count):
            path = frame_path(name, index)
            if not path.exists() or path.stat().st_size < 1000:
                missing.append(str(path))
                continue
            if index in (0, count // 2, count - 1):
                image = read(path)
                sizes[f"{name}:{index}"] = image.shape
                if image.shape != (1080, 1920, 4):
                    notes.append(f"bad_size {name} {index} {image.shape}")
                if not np.any(image[:, :, 3]):
                    blanks.append(f"{name}:{index}")
        notes.append(f"sequence {name} expected {count}")
    notes.append(f"missing {len(missing)}")
    notes.append(f"blank_samples {blanks}")
    if missing[:8]:
        notes.append("missing_examples " + " ".join(missing[:8]))

    # Swim loop and stationary body. Body interior is the opaque torso away from fin sweeps.
    swim0 = read(frame_path("FRONT_FIN_SWIM", 0))
    swim_last = read(frame_path("FRONT_FIN_SWIM", 239))
    notes.append(f"swim_loop_changed {int(changed(swim0, swim_last).sum())}")
    ind0 = read(frame_path("FRONT_FIN_INDEPENDENT", 0))
    notes.append(f"independent_vs_swim_frame0_changed {int(changed(ind0, swim0).sum())}")

    # Tight facial boxes in art pixels, then mapped through the review transform.
    eye_mouth = np.zeros(neutral.shape[:2], bool)
    eye_mouth[700:980, 900:1150] = True
    eye_mouth[700:980, 1300:1550] = True
    eye_mouth[1000:1160, 1080:1420] = True
    review_face = art_to_review_mask(eye_mouth)
    for name in ("FRONT_FIN_INDEPENDENT", "FRONT_FIN_SWIM"):
        count = SEQUENCES[name]
        worst = 0
        worst_frame = 0
        for index in range(0, count, 10):
            diff = changed(read(frame_path(name, index)), ind0 if name.startswith("FRONT_FIN_I") else swim0)
            # Compare each sequence to its own first frame.
            ref = ind0 if name == "FRONT_FIN_INDEPENDENT" else swim0
            diff = changed(read(frame_path(name, index)), ref)
            hit = int((diff & review_face).sum())
            if hit > worst:
                worst = hit
                worst_frame = index
        notes.append(f"face_pixels_changed {name} worst {worst} frame {worst_frame}")

    # Swept-fin mask from master poses. Intermediate review motion must stay inside it.
    pose_names = [
        "L_angle", "R_angle", "L_bend", "R_bend", "dorsal", "lower",
        "L_mid", "L_neg", "R_mid", "R_neg",
    ]
    sweep = np.zeros(neutral.shape[:2], bool)
    for pose_name in pose_names:
        path = PROBES / f"{pose_name}.png"
        if not path.exists():
            path = QA / f"{pose_name}.png"
        if not path.exists():
            notes.append(f"missing_pose {pose_name}")
            continue
        sweep |= changed(read(path), neutral)
    sweep = dilate(sweep, 8)
    review_sweep = dilate(art_to_review_mask(sweep), 3)
    for name in ("FRONT_FIN_INDEPENDENT", "FRONT_FIN_SWIM"):
        ref = read(frame_path(name, 0))
        outside_worst = 0
        outside_frame = 0
        for index in range(0, SEQUENCES[name], 8):
            diff = changed(read(frame_path(name, index)), ref)
            outside = int((diff & ~review_sweep).sum())
            if outside > outside_worst:
                outside_worst = outside
                outside_frame = index
        notes.append(f"outside_sweep {name} worst {outside_worst} frame {outside_frame}")

    # Facial regression against the accepted candidate where the controls match.
    pairs = [("mouth_%d" % m, "m%d_g4_b0.png" % m) for m in range(7)]
    pairs += [("gaze_%d" % g, "m0_g%d_b0.png" % g) for g in range(9)]
    pairs += [("blink_mid", "m0_g4_b1.png"), ("blink_both", "m0_g4_b2.png")]
    distinct_mouths = set()
    distinct_gazes = set()
    for local, old in pairs:
        local_path = QA / f"{local}.png"
        old_path = OLD_QA / old
        if not local_path.exists():
            notes.append(f"missing_qa {local}")
            continue
        diff = int(changed(read(local_path), read(old_path)).sum())
        notes.append(f"regression {local} vs {old} changed {diff}")
        digest = sha256(local_path)
        if local.startswith("mouth_"):
            distinct_mouths.add(digest)
        if local.startswith("gaze_"):
            distinct_gazes.add(digest)
    notes.append(f"distinct_mouths {len(distinct_mouths)} distinct_gazes {len(distinct_gazes)}")

    left = read(QA / "blink_left.png")
    right = read(QA / "blink_right.png")
    both = read(QA / "blink_both.png")
    notes.append(f"blink_left_vs_right {int(changed(left, right).sum())}")
    notes.append(f"blink_left_vs_neutral {int(changed(left, neutral).sum())}")
    notes.append(f"blink_right_vs_neutral {int(changed(right, neutral).sum())}")
    reopen = read(QA / "gaze_reopen.png")
    direct = read(QA / "gaze_8.png")
    notes.append(f"reopen_vs_direct_gaze {int(changed(reopen, direct).sum())}")
    closed = read(QA / "gaze_closed.png")
    notes.append(f"closed_vs_blink_both {int(changed(closed, both).sum())}")

    # Character width on the neutral review frame.
    alpha = ind0[:, :, 3] > 16
    ys, xs = np.nonzero(alpha)
    width_ratio = (xs.max() - xs.min() + 1) / 1920
    notes.append(f"review_alpha_bbox x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()} width_ratio {width_ratio:.3f}")

    from scipy import ndimage
    body = read(OUT / "footage/body_plate.png")
    interior = ndimage.binary_erosion(body[:, :, 3] == 255, iterations=18)
    review_interior = art_to_review_mask(interior)
    for name in ("FRONT_FIN_INDEPENDENT", "FRONT_FIN_SWIM"):
        ref = read(frame_path(name, 0))
        worst = 0
        worst_frame = 0
        for index in range(0, SEQUENCES[name], 5):
            diff = changed(read(frame_path(name, index)), ref)
            hit = int((diff & review_interior).sum())
            if hit > worst:
                worst = hit
                worst_frame = index
        notes.append(f"body_interior_changed {name} worst {worst} frame {worst_frame}")

    # Sheets.
    breakdown_sources = [
        ("body plate", OUT / "footage/body_plate.png"),
        ("image-left pectoral", OUT / "footage/FIN_L.png"),
        ("image-right pectoral", OUT / "footage/FIN_R.png"),
        ("image-left lower", OUT / "footage/LOWER_FIN_L.png"),
        ("image-right lower", OUT / "footage/LOWER_FIN_R.png"),
        ("dorsal", OUT / "footage/DORSAL.png"),
    ]
    label_sheet([breakdown_sources[:3], breakdown_sources[3:]], OUT / "fin_artwork_breakdown.png", (760, 520), (740, 470), alpha_crop=True)

    def pose(name):
        path = QA / f"{name}.png"
        return path if path.exists() else PROBES / f"{name}.png"

    root_crop_l = (680, 800, 980, 1100)
    root_crop_r = (1480, 820, 1780, 1120)
    root_rows = []
    for title, crop in (("image-left root", root_crop_l), ("image-right root", root_crop_r)):
        row = []
        for label, source in (
            ("neutral", PROBES / "neutral.png"),
            ("angle +14", pose("L_angle" if "left" in title else "R_angle")),
            ("bend +18", pose("L_bend" if "left" in title else "R_bend")),
            ("negative extreme", pose("L_neg" if "left" in title else "R_neg")),
        ):
            row.append((f"{title} {label}", source))
        root_rows.append(row)
    # Draw each root crop on white and on dark by baking two contact strips.
    white = Image.new("RGB", (1680, 980), "white")
    dark = Image.new("RGB", (1680, 980), (18, 22, 28))
    draw_w = ImageDraw.Draw(white)
    draw_d = ImageDraw.Draw(dark)
    root_states = [
        ("neutral", PROBES / "neutral.png", PROBES / "neutral.png"),
        ("mid", pose("L_mid"), pose("R_mid")),
        ("angle +14", pose("L_angle"), pose("R_angle")),
        ("bend +18", pose("L_bend"), pose("R_bend")),
        ("negative", pose("L_neg"), pose("R_neg")),
    ]
    for index, (label, left_path, right_path) in enumerate(root_states):
        for side, path, crop in ((0, left_path, root_crop_l), (1, right_path, root_crop_r)):
            image = Image.open(path).convert("RGBA").crop(crop).resize((300, 300), Image.Resampling.NEAREST)
            x = 20 + index * 330
            y = 40 + side * 470
            for canvas in (white, dark):
                plate = Image.new("RGBA", image.size, (255, 255, 255, 255) if canvas is white else (18, 22, 28, 255))
                plate.alpha_composite(image)
                canvas.paste(plate.convert("RGB"), (x, y))
            draw_w.text((x, 16 + side * 470), f"{'L' if side == 0 else 'R'} {label}", fill="black")
            draw_d.text((x, 16 + side * 470), f"{'L' if side == 0 else 'R'} {label}", fill="white")
    root = Image.new("RGB", (1680, 1980), "#e9e9e6")
    root.paste(white, (0, 0))
    root.paste(dark, (0, 1000))
    root.save(OUT / "fin_root_comparison.png")

    contact = [
        [("independent neutral", frame_path("FRONT_FIN_INDEPENDENT", 0)),
         ("left only", frame_path("FRONT_FIN_INDEPENDENT", 50)),
         ("right only", frame_path("FRONT_FIN_INDEPENDENT", 142)),
         ("opposite", frame_path("FRONT_FIN_INDEPENDENT", 228))],
        [("swim 0", frame_path("FRONT_FIN_SWIM", 0)),
         ("swim 60", frame_path("FRONT_FIN_SWIM", 60)),
         ("swim 120", frame_path("FRONT_FIN_SWIM", 120)),
         ("swim 239", frame_path("FRONT_FIN_SWIM", 239))],
        [("greeting", frame_path("FRONT_FIN_GREETING", 50)),
         ("singing", frame_path("FRONT_SINGING_WITH_FINS", 72)),
         ("stress asymmetric", frame_path("FRONT_FIN_STRESS_TEST", 180)),
         ("stress recover", frame_path("FRONT_FIN_STRESS_TEST", 234))],
    ]
    label_sheet(contact, OUT / "fin_pose_contact_sheet.png", (480, 300), (460, 250))

    neutral_sheet = Image.new("RGB", (960, 560), "#e9e9e6")
    draw = ImageDraw.Draw(neutral_sheet)
    for index, (label, image) in enumerate((("R2C-R1 neutral", baseline), ("fin rig zero controls", neutral))):
        thumb = composite(fit(Image.fromarray(image).crop((700, 400, 1800, 1300)), (440, 480)))
        neutral_sheet.paste(thumb, (20 + index * 480, 40))
        draw.text((20 + index * 480, 12), f"{label}  diff {neutral_diff}", fill="black")
    neutral_sheet.save(OUT / "original_neutral_comparison.png")

    import os
    if os.environ.get("SKIP_ENCODE") != "1":
        for name, count in SEQUENCES.items():
            encode(name, count, gif=name != "FRONT_FIN_STRESS_TEST")
            notes.append(f"encoded {name}")

    report = OUT / "qa_metrics.txt"
    report.write_text("\n".join(notes) + "\n")
    print("\n".join(notes))


if __name__ == "__main__":
    main()
