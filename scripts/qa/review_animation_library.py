"""Check the Blue Shark library renders and write the review package notes."""
from pathlib import Path
import hashlib
import json
import subprocess
import shutil

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "BS01-B02"
STILLS = OUT / "stills"
BG = np.array([233, 233, 230], dtype=np.int16)
RANGES = {
    "BODY_X": (-80, 80),
    "BODY_Y": (-90, 40),
    "BODY_ROTATION": (-12, 12),
    "BODY_SCALE": (96, 104),
    "BODY_SQUASH_AMOUNT": (-2, 2),
    "MOUTH_INDEX": (0, 6),
    "EYE_LOOK_X": (-1, 1),
    "EYE_LOOK_Y": (-1, 1),
    "EYE_LOOK_AMOUNT": (0, 100),
    "BLINK_BOTH": (0, 100),
    "FIN_L_ANGLE": (-12, 16),
    "FIN_R_ANGLE": (-12, 16),
    "CHEERFUL_EYES": (0, 100),
    "DANCE_INTENSITY": (0, 100),
}
BASELINE_AEP = {
    "output/BS01-B01-R4/BlueShark_DancePerformance.aep": "df71e4e16e462d8fbfcba6cd34bbe3b63a397e1d5107eaaa3d7e26186b547d03",
    "output/BS01-B01-R3/BlueShark_FinPerformance.aep": "7eef395f66a164ecf16de67f608c895a858bb2cec5e81abf920109fa4fc300da",
    "output/BS01-A02-R3/BS01-A02-R3_BlueShark.aep": "7117d3e246c55356b661913e3edbb616a77f92508383e1ec5d9700981a75304a",
    "output/BS01-B01-R2-R2C-R1/BlueShark_FacialPerformance.aep": "f7ed7a26d4065480ffbe281df1b9279d4b90ef3098a981bfd47cfc46658bcbdb",
    "output/BS01-B01-R2-R2A/BlueShark_EyeRig.aep": "167400b2002e6aa2ccaf0d718d59d1f7fd894ef7f47685419a0c324c239426b8",
    "output/BS01-B01-R1/BS01-B01-R1_BlueShark_Front.aep": "0305d47685d88eee7442944385f2e0c545761cef62a1fb4ab2dbbcbbf80892c6",
    "output/BS01-B01-R2-R2B-R1/BlueShark_BlinkRig_Refined.aep": "58146b7fcbf12212f7fbc92469f6681023d2a6d0651e8e18c85671b04ec8fc1d",
}
MOVIES = [
    ("LIBRARY_SHOWCASE.mp4", 870),
    ("FRONT_CONTINUOUS_PERFORMANCE.mp4", 960),
    ("INDEPENDENT_CHANNELS_DEMO.mp4", 480),
    ("TEMPO_COMPARISON.mp4", 367),
    ("FRONT_SIDE_SHOWCASE.mp4", 360),
]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_image(path):
    return np.array(Image.open(path).convert("RGBA"))


def changed_count(a, b):
    if a.shape != b.shape:
        return None
    return int(np.any(a != b, axis=2).sum())


def alpha_box(image, threshold=16):
    ys, xs = np.nonzero(image[:, :, 3] > threshold)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def content_box(image):
    rgb = image[:, :, :3].astype(np.int16)
    mask = np.any(np.abs(rgb - BG) > 12, axis=2) | (image[:, :, 3] < 250)
    if image[:, :, 3].min() > 250:
        mask = np.any(np.abs(rgb - BG) > 12, axis=2)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def margins(box, width, height):
    if box is None:
        return None
    left, top, right, bottom = box
    return {
        "box": box,
        "left": left,
        "top": top,
        "right": width - 1 - right,
        "bottom": height - 1 - bottom,
        "width_fraction": round((right - left + 1) / float(width), 3),
    }


def ffprobe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,nb_frames,r_frame_rate,duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    stream = json.loads(result.stdout)["streams"][0]
    rate = stream.get("r_frame_rate", "0/1")
    num, den = rate.split("/")
    frames = stream.get("nb_frames")
    if frames in (None, "N/A"):
        frames = int(round(float(stream["duration"]) * float(num) / float(den)))
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "frames": int(frames),
        "fps": round(float(num) / float(den), 3),
        "duration": float(stream.get("duration", 0) or 0),
    }


def font():
    return None


def sheet(items, path, columns, tile=(320, 220)):
    if not items:
        return
    rows = (len(items) + columns - 1) // columns
    canvas = Image.new("RGB", (tile[0] * columns, tile[1] * rows), "#e9e9e6")
    draw = ImageDraw.Draw(canvas)
    for index, (label, source) in enumerate(items):
        image = Image.open(source).convert("RGBA")
        fitted = image.copy()
        fitted.thumbnail((tile[0] - 16, tile[1] - 36), Image.Resampling.LANCZOS)
        plate = Image.new("RGBA", fitted.size, (233, 233, 230, 255))
        plate.alpha_composite(fitted)
        x = (index % columns) * tile[0] + (tile[0] - plate.width) // 2
        y = (index // columns) * tile[1] + 28
        canvas.paste(plate.convert("RGB"), (x, y))
        draw.text(((index % columns) * tile[0] + 8, (index // columns) * tile[1] + 6), label, fill="black")
    canvas.save(path)


def timeline_png(report, path):
    performances = report.get("performances", [])
    target = next((item for item in performances if item["id"] == "FRONT_CONTINUOUS_PERFORMANCE"), None)
    width, height = 1600, 420
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 16), "Front continuous performance, 120 BPM, 64 beats, 960 frames", fill="black")
    if not target:
        canvas.save(path)
        return
    events = [
        (0, 8, "Idle"),
        (8, 16, "Greeting"),
        (16, 32, "Basic dance"),
        (32, 48, "Singing dance"),
        (48, 56, "Cheerful"),
        (56, 64, "Settle"),
    ]
    left, top, span = 40, 80, 1480
    draw.rectangle((left, top, left + span, top + 70), outline=(40, 90, 140), width=2)
    for beat in range(0, 65, 4):
        x = left + int(span * beat / 64.0)
        draw.line((x, top, x, top + 70), fill=(180, 190, 200))
        draw.text((x + 2, top + 76), str(beat), fill=(60, 60, 60))
    colors = ["#d7e6f5", "#f6e3bf", "#d9f0d3", "#f3d6e4", "#e6ddf7", "#e8e8e8"]
    for index, (start, end, label) in enumerate(events):
        x0 = left + int(span * start / 64.0)
        x1 = left + int(span * end / 64.0)
        draw.rectangle((x0 + 1, top + 8, x1 - 1, top + 62), fill=colors[index])
        draw.text((x0 + 8, top + 24), label, fill="black")
    transitions = target.get("transitions") or []
    y = 190
    draw.text((24, y), "Control blends are on the rig sliders. Mouth changes stay on hold keys.", fill="black")
    for item in transitions:
        y += 28
        draw.text((40, y), "frame %s  %s -> %s  %s" % (item.get("frame"), item.get("from"), item.get("to"), item.get("type")), fill=(30, 30, 30))
    canvas.save(path)


def click_track(source, dest):
    # Visual beat pips are already in the review comp. This adds an audible click
    # for the three tempo sections: 144, 120, then 103 frames.
    beats = []
    cursor = 0
    for bpm, frames in ((100, 144), (120, 120), (140, 103)):
        beat = 0
        while True:
            frame = int(round(beat * 30.0 * 60.0 / float(bpm)))
            if frame >= frames:
                break
            beats.append((cursor + frame) / 30.0)
            beat += 1
        cursor += frames
    duration = cursor / 30.0 + 0.1
    filters = []
    for index, beat_time in enumerate(beats):
        filters.append("aevalsrc=0.4*between(t\\,%0.4f\\,%0.4f):s=44100:d=%0.3f[c%s]" % (
            beat_time, beat_time + 0.035, duration, index))
    mix = "".join("[c%s]" % i for i in range(len(beats)))
    graph = ";".join(filters) + ";" + mix + "amix=inputs=%s:normalize=0[a]" % len(beats)
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-i", str(source),
        "-filter_complex", graph,
        "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-shortest",
        str(dest),
    ])


def main():
    notes = []
    failures = []

    def add(ok, text):
        notes.append(("PASS" if ok else "FAIL") + " " + text)
        if not ok:
            failures.append(text)

    manifest_path = OUT / "action_library.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    add(manifest is not None and len(manifest.get("actions", [])) == 23, "catalog has 23 actions")

    source_list = ROOT / "output" / "source_sha256.txt"
    if source_list.exists():
        art_bad = []
        checked = 0
        for line in source_list.read_text().splitlines():
            if not line.strip():
                continue
            digest, rel = line.split(None, 1)
            rel = rel.strip()
            checked += 1
            path = ROOT / rel
            if not path.exists():
                art_bad.append(rel + " missing")
            elif sha256(path) != digest:
                art_bad.append(rel + " changed")
        add(checked == 11 and not art_bad, "illustrator hashes %s/11 unchanged%s" % (
            checked, "" if not art_bad else " " + "; ".join(art_bad)))
    else:
        add(False, "source_sha256.txt missing")

    aep_bad = []
    for rel, digest in BASELINE_AEP.items():
        path = ROOT / rel
        if not path.exists() or sha256(path) != digest:
            aep_bad.append(rel)
    add(not aep_bad, "baseline AEP hashes unchanged" + ("" if not aep_bad else " " + ", ".join(aep_bad)))

    neutral_a = STILLS / "neutral_match.png"
    neutral_b = ROOT / "output" / "BS01-B01-R4" / "qa_neutral_match.png"
    if neutral_a.exists() and neutral_b.exists():
        count = changed_count(read_image(neutral_a), read_image(neutral_b))
        add(count == 0, "neutral front render changed pixels: %s" % count)
    else:
        add(False, "neutral comparison frames missing")

    side_pairs = [
        (STILLS / "side_gentle_0000.png", ROOT / "output/BS01-A02-R3/FINAL_GENTLE_frames/frame_0000.png"),
        (STILLS / "side_gentle_0030.png", ROOT / "output/BS01-A02-R3/FINAL_GENTLE_frames/frame_0030.png"),
        (STILLS / "side_gentle_0059.png", ROOT / "output/BS01-A02-R3/FINAL_GENTLE_frames/frame_0059.png"),
    ]
    for left, right in side_pairs:
        if left.exists() and right.exists():
            count = changed_count(read_image(left), read_image(right))
            add(count == 0, "%s vs accepted side changed pixels: %s" % (left.name, count))
        else:
            add(False, "missing side frame %s" % left.name)

    original = STILLS / "QA_INSTANCE_ORIGINAL.png"
    inst_a = STILLS / "QA_INSTANCE_A.png"
    inst_b = STILLS / "QA_INSTANCE_B.png"
    if original.exists() and inst_a.exists() and inst_b.exists():
        a_count = changed_count(read_image(original), read_image(inst_a))
        b_count = changed_count(read_image(original), read_image(inst_b))
        add(a_count not in (None, 0), "instance A differs from the original (%s px)" % a_count)
        add(b_count == 0, "instance B matches the original (%s px)" % b_count)
    else:
        add(False, "instance stills missing")

    report_path = OUT / "sequence_report.json"
    if report_path.exists():
        report = json.loads(report_path.read_text())
        expected = {
            "LIBRARY_SHOWCASE": 870,
            "FRONT_CONTINUOUS_PERFORMANCE": 960,
            "INDEPENDENT_CHANNELS_DEMO": 480,
            "TEMPO_COMPARISON": 367,
            "FRONT_SIDE_SHOWCASE": 360,
            "TRANSITION_REVIEW": 420,
        }
        by_id = {item["id"]: item for item in report.get("performances", [])}
        for ident, frames in expected.items():
            got = by_id.get(ident, {}).get("frames")
            add(got == frames, "%s frames %s expected %s" % (ident, got, frames))
        bad_ranges = []
        mouths = []
        for item in report.get("performances", []):
            for sample in item.get("samples") or []:
                for name, (low, high) in RANGES.items():
                    if name not in sample:
                        continue
                    value = sample[name]
                    if value < low - 0.05 or value > high + 0.05:
                        bad_ranges.append("%s %s frame %s = %s" % (item["id"], name, sample.get("frame"), value))
                if "MOUTH_INDEX" in sample:
                    mouth = sample["MOUTH_INDEX"]
                    mouths.append(mouth)
                    if abs(mouth - round(mouth)) > 0.01:
                        bad_ranges.append("%s mouth not discrete frame %s = %s" % (item["id"], sample.get("frame"), mouth))
        add(not bad_ranges, "controller samples stay in range" + ("" if not bad_ranges else " " + "; ".join(bad_ranges[:8])))
        add(len(set(int(round(m)) for m in mouths)) >= 2, "mouth samples use %s indexes" % sorted(set(int(round(m)) for m in mouths)))
        timeline_png(report, OUT / "choreography_timeline.png")
    else:
        add(False, "sequence_report.json missing")

    for name in ("probe_neutral.png", "probe_lift.png", "probe_sway.png"):
        path = STILLS / name
        if not path.exists():
            add(False, name + " missing")
            continue
        image = read_image(path)
        box = margins(content_box(image), image.shape[1], image.shape[0])
        if box is None:
            add(False, name + " has no character pixels")
            continue
        clipped = min(box["left"], box["top"], box["right"], box["bottom"]) < 8
        add(not clipped, "%s margins L%s T%s R%s B%s width %s" % (
            name, box["left"], box["top"], box["right"], box["bottom"], box["width_fraction"]))

    loop_dir = STILLS / "loops"
    if loop_dir.exists():
        for ident in ("DANCE_BASIC_LOOP", "DANCE_SINGING_LOOP", "FRONT_SWIM_GENTLE", "GENTLE_SWIM"):
            first = loop_dir / (ident + "_0000.png")
            last = loop_dir / (ident + "_last.png")
            if first.exists() and last.exists():
                count = changed_count(read_image(first), read_image(last))
                if ident == "FRONT_SWIM_GENTLE":
                    add(count == 0, "FRONT_SWIM_GENTLE frame 239 matches frame 0 (%s px); the accepted sine closes on the last frame" % count)
                else:
                    add(count not in (None, 0), "%s last frame is not a copy of frame 0 (%s px)" % (ident, count))
            else:
                notes.append("SKIP loop stills for " + ident)

    movie_notes = []
    for name, frames in MOVIES:
        path = OUT / name
        if not path.exists():
            add(False, name + " missing")
            continue
        info = ffprobe(path)
        ok = info["width"] == 1920 and info["height"] == 1080 and abs(info["fps"] - 30) < 0.1 and abs(info["frames"] - frames) <= 1
        add(ok, "%s %sx%s %s fps %s frames (expected %s)" % (name, info["width"], info["height"], info["fps"], info["frames"], frames))
        movie_notes.append(info)

    action_dir = STILLS / "actions"
    if action_dir.exists():
        items = sorted((path.stem, path) for path in action_dir.glob("*.png"))
        sheet(items, OUT / "action_contact_sheet.png", 6)
    showcase = OUT / "LIBRARY_SHOWCASE.mp4"
    if showcase.exists() and not (OUT / "action_contact_sheet.png").exists():
        grab = STILLS / "showcase_grabs"
        grab.mkdir(exist_ok=True)
        # One frame from each labeled section of the 870-frame montage.
        times = [0.4, 1.2, 2.2, 3.4, 3.9, 4.4, 4.9, 6.2, 7.6, 9.5, 12.5, 15.2, 16.8, 18.6, 20.4, 22.2, 24.2, 26.6]
        items = []
        for index, seconds in enumerate(times):
            dest = grab / ("grab_%02d.png" % index)
            subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-ss", str(seconds), "-i", str(showcase), "-frames:v", "1", str(dest)])
            items.append(("t%0.1f" % seconds, dest))
        sheet(items, OUT / "action_contact_sheet.png", 6)

    transition = OUT / "staging" / "TRANSITION_REVIEW.mp4"
    if transition.exists():
        grab = STILLS / "transition_grabs"
        grab.mkdir(exist_ok=True)
        cuts = [30, 90, 150, 210, 270, 330, 390]
        items = []
        for cut in cuts:
            for offset in (-2, 0, 8):
                frame = cut + offset
                dest = grab / ("cut_%s_%s.png" % (cut, frame))
                subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(transition), "-vf", "select=eq(n\\,%s)" % frame, "-frames:v", "1", str(dest)])
                items.append(("%s %+d" % (cut, offset), dest))
        sheet(items, OUT / "transition_contact_sheet.png", 6)
        blank = 0
        for label, source in items:
            image = read_image(source)
            if content_box(image) is None:
                blank += 1
        add(blank == 0, "transition neighborhood blanks: %s of %s" % (blank, len(items)))

    if showcase.exists():
        gif = OUT / "LIBRARY_SHOWCASE.gif"
        subprocess.check_call([
            "ffmpeg", "-y", "-v", "error", "-i", str(showcase),
            "-vf", "fps=12,scale=640:-1:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer",
            str(gif),
        ])
        add(gif.exists() and gif.stat().st_size > 1000, "showcase gif bytes %s" % (gif.stat().st_size if gif.exists() else 0))

    tempo = OUT / "TEMPO_COMPARISON.mp4"
    if tempo.exists():
        clicked = OUT / "staging" / "TEMPO_COMPARISON_click.mp4"
        try:
            click_track(tempo, clicked)
            notes.append("PASS tempo click-track review " + str(clicked.name))
        except subprocess.CalledProcessError as err:
            notes.append("SKIP click track " + str(err))

    lines = ["# BS01-B02 QA", "", "Failures: %s" % len(failures), ""]
    lines.extend("- " + note for note in notes)
    (OUT / "QA_REPORT.md").write_text("\n".join(lines) + "\n")
    manifest_lines = []
    for path in sorted(OUT.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".aep", ".ai"} or "footage" in path.parts:
            continue
        if path.name == "SHA256_MANIFEST.txt":
            continue
        manifest_lines.append(sha256(path) + "  " + str(path.relative_to(OUT)))
    (OUT / "SHA256_MANIFEST.txt").write_text("\n".join(manifest_lines) + "\n")
    print("\n".join(lines[:40]))
    print("failures", len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
