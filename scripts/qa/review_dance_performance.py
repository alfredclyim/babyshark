"""Measure the dance rig renders, encode review movies, and write the QA notes."""
from pathlib import Path
import hashlib
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/BS01-B01-R4"
R3 = ROOT / "output/BS01-B01-R3"
OLD_QA = ROOT / "output/BS01-B01-R2-R2C-R1/qa_frames"
BG = (233, 233, 230, 255)
DARK = (18, 22, 28, 255)
SEQUENCES = {
    "FRONT_BODY_TEST": 240,
    "FRONT_DANCE_BASIC": 240,
    "FRONT_DANCE_SINGING": 240,
    "FRONT_DANCE_CHEERFUL": 240,
    "FRONT_DANCE_STRESS_TEST": 240,
    "QA_FIN_CROSS": 32,
}
GIF = {"FRONT_DANCE_BASIC", "FRONT_DANCE_SINGING", "FRONT_DANCE_CHEERFUL"}
# Body comp places the 2400x1600 art at this pad. Anchor is the body centre.
PAD = np.array([600.0, 400.0])
ANCHOR = np.array([1204.0, 932.0])
CHAR_W = 1450.0
CHAR_H = 1100.0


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


def ae_warp(image, x, y, rotation, scale, squash):
    """Replay the body-comp transform. Positive rotation is clockwise, y down."""
    sc = scale / 100.0
    sq = squash / 100.0
    sx = sc * (1.0 - sq)
    sy = sc * (1.0 + sq)
    position = PAD + ANCHOR + np.array([x, y])
    rad = np.deg2rad(rotation)
    c, s = np.cos(rad), np.sin(rad)
    height, width = image.shape[:2]
    ys, xs = np.mgrid[0:height, 0:width]
    dx = xs - position[0]
    dy = ys - position[1]
    # AE positive rotation is clockwise in y-down: dx = lx*c - ly*s, dy = lx*s + ly*c.
    lx = (c * dx + s * dy) / sx + ANCHOR[0]
    ly = (-s * dx + c * dy) / sy + ANCHOR[1]
    src_x = PAD[0] + lx
    src_y = PAD[1] + ly
    samples = []
    for channel in range(4):
        samples.append(ndimage.map_coordinates(
            image[:, :, channel], [src_y, src_x], order=1, mode="constant", cval=0
        ))
    return np.stack(samples, axis=2)


def motion(a, b):
    diff = changed(a, b)
    return int(diff.sum())


def centroid(image, threshold=16):
    ys, xs = np.nonzero(image[:, :, 3] > threshold)
    if len(xs) == 0:
        return None
    return np.array([xs.mean(), ys.mean()])


def expected_centroid(ident_c, x, y, rotation, scale, squash):
    sc = scale / 100.0
    sq = squash / 100.0
    sx = sc * (1.0 - sq)
    sy = sc * (1.0 + sq)
    position = PAD + ANCHOR + np.array([x, y], dtype=float)
    local = ident_c - PAD - ANCHOR
    rad = np.deg2rad(rotation)
    c, s = np.cos(rad), np.sin(rad)
    lx, ly = local[0] * sx, local[1] * sy
    return position + np.array([lx * c - ly * s, lx * s + ly * c])


def alpha_box(image, threshold=16):
    ys, xs = np.nonzero(image[:, :, 3] > threshold)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def encode(name):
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
    if name in GIF:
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


def label_sheet(rows, path, tile, thumb_box):
    width, height = tile
    canvas = Image.new("RGB", (width * len(rows[0]), height * len(rows)), "#e9e9e6")
    draw = ImageDraw.Draw(canvas)
    for y, row in enumerate(rows):
        for x, (label, source) in enumerate(row):
            image = Image.open(source).convert("RGBA")
            placed = composite(fit(image, thumb_box))
            canvas.paste(placed, (x * width + (width - placed.width) // 2, y * height + 28))
            draw.text((x * width + 8, y * height + 6), label, fill="black")
    canvas.save(path)


def timing_chart(path):
    width, height = 1600, 860
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 16), "Dance timing at 120 BPM, 30 fps, 15 frames per beat", fill="black")
    rows = [
        ("Body bounce", "up on the beat, settle between beats"),
        ("Body lean", "slower 80-frame sway, offset from the bounce"),
        ("Body sway", "horizontal follow, different phase"),
        ("Pectoral fins", "follow the bounce with 3–14 frame delays"),
        ("Lower / dorsal", "smaller, later secondary motion"),
        ("Blink", "two closures, off the accents"),
        ("Mouth", "hold keys on the beat in the singing loop"),
    ]
    left, top = 40, 70
    for index, (name, note) in enumerate(rows):
        y = top + index * 90
        draw.text((left, y), name, fill="black")
        draw.text((left + 220, y), note, fill=(60, 60, 60))
        for beat in range(16):
            x = left + 220 + beat * 80
            draw.rectangle((x, y + 28, x + 70, y + 58), outline=(40, 90, 140), width=2)
            if index == 0 and beat % 2 == 0:
                draw.rectangle((x + 4, y + 32, x + 66, y + 54), fill=(180, 210, 230))
            if index == 5 and beat in (4, 11):
                draw.rectangle((x + 20, y + 32, x + 50, y + 54), fill=(40, 40, 40))
            if index == 6:
                draw.text((x + 24, y + 36), str(beat % 7), fill=(20, 70, 110))
        draw.text((left + 220, y + 64), "beats 0–15, then the loop returns", fill=(90, 90, 90))
    draw.text((40, 800), "Markers in the compositions are named beat 0 through beat 16. Beat 16 is the loop point at 8.0 seconds and is not a displayed frame.", fill="black")
    canvas.save(path)


def main():
    notes = []
    missing = []
    for name, count in SEQUENCES.items():
        for index in (0, count // 2, count - 1):
            path = frame_path(name, index)
            if not path.exists() or path.stat().st_size < 1000:
                missing.append(f"{name}:{index}")
                continue
            image = read(path)
            if image.shape != (1080, 1920, 4):
                notes.append(f"bad_size {name} {index} {image.shape}")
            if not np.any(image[:, :, 3]):
                notes.append(f"blank {name}:{index}")
        notes.append(f"sequence {name} expected {count}")
    notes.append(f"missing_samples {missing}")

    neutral = OUT / "qa_neutral_match.png"
    baseline = R3 / "FRONT_FIN_INDEPENDENT_frames/frame_0000.png"
    if neutral.exists() and baseline.exists():
        a, b = read(neutral), read(baseline)
        diff = changed(a, b)
        notes.append(f"neutral_match_changed {int(diff.sum())} max {int(np.abs(a.astype(int) - b.astype(int)).max()) if a.shape == b.shape else 'shape'}")
    else:
        notes.append("neutral_match_missing")

    swim_notes = []
    for index in (0, 40, 88, 120, 200, 239):
        local = OUT / "qa_swim_match" / f"frame_{index:04d}.png"
        old = R3 / "FRONT_FIN_SWIM_frames" / f"frame_{index:04d}.png"
        if not local.exists() or not old.exists():
            swim_notes.append(f"{index}:missing")
            continue
        a, b = read(local), read(old)
        swim_notes.append(f"{index}:{int(changed(a, b).sum())}")
    notes.append("swim_nest " + " ".join(swim_notes))

    qa = OUT / "qa_frames"
    r3_qa = R3 / "qa_frames"
    pairs = [(f"mouth_{m}", f"mouth_{m}.png") for m in range(7)]
    pairs += [(f"gaze_{g}", f"gaze_{g}.png") for g in range(9)]
    pairs += [("blink_mid", "blink_mid.png"), ("blink_both", "blink_both.png"),
              ("blink_left", "blink_left.png"), ("blink_right", "blink_right.png"),
              ("gaze_reopen", "gaze_reopen.png"), ("gaze_closed", "gaze_closed.png")]
    distinct_mouths = set()
    distinct_gazes = set()
    for local, old_name in pairs:
        local_path = qa / f"{local}.png"
        old_path = r3_qa / old_name
        if not local_path.exists() or not old_path.exists():
            notes.append(f"missing_qa {local}")
            continue
        diff = int(changed(read(local_path), read(old_path)).sum())
        notes.append(f"regression {local} changed {diff}")
        if local.startswith("mouth_"):
            distinct_mouths.add(sha256(local_path))
        if local.startswith("gaze_") and local[5:6].isdigit() and "closed" not in local and "reopen" not in local:
            distinct_gazes.add(sha256(local_path))
    notes.append(f"distinct_mouths {len(distinct_mouths)} distinct_gazes {len(distinct_gazes)}")
    if (qa / "gaze_reopen.png").exists() and (qa / "gaze_8.png").exists():
        notes.append(f"reopen_vs_direct {int(changed(read(qa / 'gaze_reopen.png'), read(qa / 'gaze_8.png')).sum())}")
    if (qa / "gaze_closed.png").exists() and (qa / "blink_both.png").exists():
        closed = read(qa / "gaze_closed.png")
        both = read(qa / "blink_both.png")
        notes.append(f"closed_vs_blink {int(changed(closed, both).sum())} max {int(np.abs(closed.astype(int) - both.astype(int)).max())}")

    # Registration against an equivalent transform of the identity body render.
    reg = OUT / "qa_reg"
    ident_path = reg / "QA_REG_IDENT.png"
    cases = {
        "QA_REG_MOVE": (40, -30, 0, 100, 0),
        "QA_REG_ROT": (0, 0, 8, 100, 0),
        "QA_REG_SCALE": (0, 0, 0, 101, 0),
        "QA_REG_SQUASH": (0, 0, 0, 100, 2),
        "QA_REG_COMBO": (36, -24, -6, 99, 0),
    }
    if ident_path.exists():
        ident = read(ident_path)
        for name, params in cases.items():
            path = reg / f"{name}.png"
            if not path.exists():
                notes.append(f"missing_reg {name}")
                continue
            rendered = read(path)
            warped = np.clip(np.rint(ae_warp(ident, *params)), 0, 255).astype(np.uint8)
            diff = changed(rendered, warped)
            box = alpha_box(rendered)
            ident_c = centroid(ident)
            rendered_c = centroid(rendered)
            expected_c = expected_centroid(ident_c, *params)
            drift = float(np.hypot(*(rendered_c - expected_c))) if rendered_c is not None else None
            notes.append(
                f"registration {name} resample_changed {int(diff.sum())} centroid_drift {None if drift is None else round(drift, 2)} bbox {box}"
            )
    else:
        notes.append("registration_identity_missing")

    # Loop continuity: seam step versus the same step one cycle earlier.
    for name, settle in (("FRONT_DANCE_BASIC", 15), ("FRONT_DANCE_SINGING", 15)):
        frames = [read(frame_path(name, i)) for i in (0, 1, settle - 1, settle, 238, 239)]
        seam = motion(frames[5], frames[0])
        into_settle = motion(frames[2], frames[3])
        leave = motion(frames[0], frames[1])
        duplicate = motion(frames[5], frames[0]) == 0
        notes.append(f"loop {name} seam {seam} into_settle {into_settle} leave {leave} duplicate {duplicate}")

    # Cheerful and stress end on the neutral pose, and the last frame is that pose.
    for name in ("FRONT_DANCE_CHEERFUL", "FRONT_DANCE_STRESS_TEST", "FRONT_BODY_TEST"):
        start = read(frame_path(name, 0))
        end = read(frame_path(name, 239))
        notes.append(f"endpoint {name} {int(changed(start, end).sum())}")

    # Margins. The character must stay inside the review frame.
    worst = None
    for name in ("FRONT_DANCE_STRESS_TEST", "FRONT_DANCE_BASIC", "FRONT_BODY_TEST"):
        for index in range(0, 240, 8):
            box = alpha_box(read(frame_path(name, index)))
            if box is None:
                notes.append(f"empty {name} {index}")
                continue
            margin = min(box[0], box[1], 1919 - box[2], 1079 - box[3])
            if worst is None or margin < worst[0]:
                worst = (margin, name, index, box)
    notes.append(f"min_margin {worst}")

    # Fin zero crossing. Root crops should not jump by a large fraction of the fin.
    cross = [read(frame_path("QA_FIN_CROSS", i)) for i in range(32)]
    jumps = []
    for i in range(1, 32):
        jumps.append(motion(cross[i], cross[i - 1]))
    notes.append(f"fin_cross_max_step {max(jumps)} at {int(np.argmax(jumps)) + 1} median {int(np.median(jumps))}")

    # Swept mask from interpolated poses plus the cross frames mapped... poses are master resolution.
    neutral_art = read(qa / "mouth_0.png") if (qa / "mouth_0.png").exists() else None
    if neutral_art is not None:
        sweep = np.zeros(neutral_art.shape[:2], bool)
        for path in sorted(qa.glob("sweep_*.png")):
            sweep |= changed(read(path), neutral_art)
        for path in (qa / "L_mid.png", qa / "R_mid.png", qa / "L_neg.png", qa / "R_neg.png"):
            if path.exists():
                sweep |= changed(read(path), neutral_art)
        sweep = ndimage.binary_dilation(sweep, iterations=6)
        # The cross review is framed, so this mask is reported from the art stills only.
        notes.append(f"sweep_pixels {int(sweep.sum())}")

    # Sheets.
    timing_chart(OUT / "dance_timing_chart.png")
    label_sheet([
        [("body neutral", frame_path("FRONT_BODY_TEST", 0)),
         ("sway", frame_path("FRONT_BODY_TEST", 45)),
         ("bounce", frame_path("FRONT_BODY_TEST", 87)),
         ("lean left", frame_path("FRONT_BODY_TEST", 127))],
        [("lean right", frame_path("FRONT_BODY_TEST", 170)),
         ("scale", frame_path("FRONT_BODY_TEST", 215)),
         ("basic loop", frame_path("FRONT_DANCE_BASIC", 40)),
         ("singing", frame_path("FRONT_DANCE_SINGING", 45))],
        [("cheerful greet", frame_path("FRONT_DANCE_CHEERFUL", 90)),
         ("cheerful dance", frame_path("FRONT_DANCE_CHEERFUL", 155)),
         ("stress", frame_path("FRONT_DANCE_STRESS_TEST", 80)),
         ("stress recover", frame_path("FRONT_DANCE_STRESS_TEST", 235))],
    ], OUT / "dance_pose_contact_sheet.png", (480, 310), (460, 250))

    if ident_path.exists() and (reg / "QA_REG_COMBO.png").exists():
        sheet = Image.new("RGB", (1680, 640), "#e9e9e6")
        draw = ImageDraw.Draw(sheet)
        combo = read(reg / "QA_REG_COMBO.png")
        warped = np.clip(np.rint(ae_warp(read(ident_path), 36, -24, -6, 99, 0)), 0, 255).astype(np.uint8)
        diff = np.zeros_like(combo)
        mask = changed(combo, warped)
        diff[mask] = (255, 40, 40, 255)
        for index, (label, image) in enumerate((
            ("rendered combo", combo),
            ("reference transform", warped),
            ("difference", diff),
        )):
            thumb = composite(fit(Image.fromarray(image), (520, 420)))
            sheet.paste(thumb, (30 + index * 550, 50))
            draw.text((30 + index * 550, 20), label, fill="black")
        sheet.save(OUT / "body_registration_comparison.png")

    # Review framing of the image-left root and tip, enlarged in the sheet.
    root_l = (660, 560, 880, 790)
    tip_l = (500, 660, 760, 880)
    fin_sheet = Image.new("RGB", (1400, 1040), "#111418")
    draw = ImageDraw.Draw(fin_sheet)
    draw.text((16, 8), "Fin bend through zero. Root, then tip. Each pose is on white and on dark.", fill="white")
    for index, frame_index in enumerate((0, 12, 15, 16, 20, 31)):
        image = Image.fromarray(cross[frame_index])
        draw.text((20 + index * 230, 32), f"frame {frame_index}", fill="white")
        for row, crop in enumerate((root_l, tip_l)):
            crop_img = image.crop(crop).resize((200, 200), Image.Resampling.NEAREST)
            x = 20 + index * 230
            y = 56 + row * 480
            for band, color in ((0, (255, 255, 255, 255)), (220, DARK)):
                plate = Image.new("RGBA", crop_img.size, color)
                plate.alpha_composite(crop_img)
                fin_sheet.paste(plate.convert("RGB"), (x, y + band))
    fin_sheet.save(OUT / "fin_transition_comparison.png")

    import os
    if os.environ.get("SKIP_ENCODE") != "1":
        for name in ("FRONT_BODY_TEST", "FRONT_DANCE_BASIC", "FRONT_DANCE_SINGING", "FRONT_DANCE_CHEERFUL", "FRONT_DANCE_STRESS_TEST"):
            encode(name)
            notes.append(f"encoded {name}")

    (OUT / "qa_metrics.txt").write_text("\n".join(notes) + "\n")
    print("\n".join(notes))


if __name__ == "__main__":
    main()
