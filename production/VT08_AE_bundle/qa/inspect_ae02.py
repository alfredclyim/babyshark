"""Verify isolated character mattes, visible boundaries, and the AE02 review movie."""
from itertools import islice
import json
from pathlib import Path
import subprocess

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "qa/ae02"
VIDEO = QA / "VT08_AE02_alpha.mov"
YELLOW = QA / "VT08_AE02_yellow_alpha.mov"
MOMMY = QA / "VT08_AE02_mommy_alpha.mov"
REVIEW = QA / "VT08_AE02_review.mp4"
REFERENCE = ROOT / "source/reference/VT06D8R1_preview.mp4"
GUIDE = ROOT / "media/yellow_VT06_PROXY_alpha.mov"
SONG = ROOT / "source/audio/Baby_shark_extended_2.mp3"
FPS, W, H, MOMMY_START = 24, 1280, 720, 384


def probe(path):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "fatal", "-show_streams", "-of", "json", str(path)]))["streams"]


def decoded(path, pixel_format="bgra"):
    channels = {"bgra":4, "bgr24":3, "gray":1}[pixel_format]
    cmd = ["ffmpeg", "-v", "fatal", "-i", str(path), "-map", "0:v:0"]
    if pixel_format == "gray":
        cmd += ["-vf", "alphaextract,format=gray"]
    cmd += ["-f", "rawvideo", "-pix_fmt", pixel_format, "-"]
    size = W * H * channels
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        while raw := process.stdout.read(size):
            yield np.frombuffer(raw, np.uint8).reshape(H,W,channels)
        assert process.wait() == 0, path


def stats(path, count):
    stream = next(s for s in probe(path) if s["codec_type"] == "video")
    assert (stream['codec_name'],stream['profile'],stream['width'],stream['height'],
            stream['r_frame_rate'],int(stream['nb_frames'])) == ("prores","4444",W,H,"24/1",count)
    assert "yuva" in stream["pix_fmt"]
    return {k:stream[k] for k in ("codec_name","profile","pix_fmt","width","height","r_frame_rate","nb_frames","duration")}


def audio_samples(path, rate):
    command = ["ffmpeg","-v","fatal","-i",str(path),"-map","0:a:0","-ac","1",
               "-ar",str(rate),"-f","f32le","-"]
    return np.frombuffer(subprocess.check_output(command),dtype=np.float32)


def audio_alignment():
    rate = 8000
    source = audio_samples(SONG,rate)
    results = {}
    for label, path in (("vt06_reference",REFERENCE),("review",REVIEW)):
        target = audio_samples(path,rate)
        offsets = []
        for second in (2,6,10,14,16):
            start = (second-1)*rate
            search = source[start:(second+3)*rate].astype(np.float64)
            sample = target[second*rate:(second+2)*rate].astype(np.float64)
            sample -= sample.mean()
            length = 1 << (len(search)+len(sample)-1).bit_length()
            correlation = np.fft.irfft(np.fft.rfft(search,length)*np.fft.rfft(sample[::-1],length))
            peak = int(np.argmax(correlation[len(sample)-1:len(search)]))
            offset = (peak+start-second*rate)/rate
            similarity = float(np.corrcoef(search[peak:peak+len(sample)],sample)[0,1])
            offsets.append({"second":second,"offset_seconds":offset,"correlation":similarity})
        tolerance = .002 if label == "review" else .5/FPS
        assert all(abs(row["offset_seconds"])<=tolerance and row["correlation"]>.99 for row in offsets)
        results[label] = offsets
    return results


def proof(frame):
    y, x = np.indices((H,W))
    grid = np.where((x//24+y//24)%2, 158, 98)
    alpha = frame[:,:,3:4].astype(np.float32)/255
    front = frame[:,:,:3].astype(np.float32)
    return np.clip(front+grid[:,:,None]*(1-alpha),0,255).astype(np.uint8)


def label(frame, text):
    out = cv.resize(frame,(426,240),interpolation=cv.INTER_AREA)
    cv.rectangle(out,(0,0),(425,22),(26,26,26),-1)
    cv.putText(out,text,(6,15),cv.FONT_HERSHEY_SIMPLEX,.48,(255,255,255),1,cv.LINE_AA)
    return out


def unique_shots():
    return json.loads((ROOT/"data/ae02_yellow_manifest.json").read_text())["segments"]


def main():
    cv.setNumThreads(2)
    video = stats(VIDEO,783)
    stats(YELLOW,432)
    stats(MOMMY,399)
    all_review = probe(REVIEW)
    review_video = next(s for s in all_review if s["codec_type"]=="video")
    review_audio = next(s for s in all_review if s["codec_type"]=="audio")
    assert review_video["codec_name"]=="h264" and review_video["nb_frames"]=="783"
    assert float(review_audio["start_time"])==0 and abs(float(review_audio["duration"])-32.625)<.01

    yellow_cuts = [s["start_frame"] for s in unique_shots()][1:]
    mommy_cuts = [420,474,540,608,681,735]
    boundaries = sorted(set(yellow_cuts+mommy_cuts))
    handoff_samples = list(range(360,433,6))
    captures = set([i for t in boundaries for i in (t-1,t)]+handoff_samples)
    review_frames = {i:f for i,f in enumerate(decoded(VIDEO)) if i in captures}
    paired = {i:f for i,f in enumerate(islice(decoded(REFERENCE,"bgr24"),432)) if i in captures}
    yellow_proofs = {i:f for i,f in enumerate(decoded(YELLOW)) if i in captures}
    rows = []
    for t in yellow_cuts:
        for i in (t-1,t):
            rows.append(np.hstack([label(paired[i],f"VT06 | {i/FPS:.3f}s | {i}"),
                                   label(proof(yellow_proofs[i]),f"AE02 Yellow | {i/FPS:.3f}s | {i}")]))
    for start in (0,6):
        assert cv.imwrite(str(QA/f"yellow_boundary_comparison_{start//6+1}.jpg"),np.vstack(rows[start:start+6]))
    hands = [label(proof(review_frames[i]),f"AE02 | {i/FPS:.3f}s | {i}") for i in handoff_samples]
    while len(hands)%4:
        hands.append(np.zeros_like(hands[0]))
    assert cv.imwrite(str(QA/"handoff_comparison.jpg"),
                      np.vstack([np.hstack(hands[i:i+4]) for i in range(0,len(hands),4)]))
    moms = []
    for b in mommy_cuts:
        moms.append(np.hstack([label(proof(review_frames[b-1]),f"Mommy before cut | {(b-1)/FPS:.3f}s"),
                               label(proof(review_frames[b]),f"Mommy after cut | {b/FPS:.3f}s")]))
    assert cv.imwrite(str(QA/"mommy_boundary_comparison.jpg"),np.vstack(moms))

    # Compare the isolated AE character renders so the upper layer cannot hide
    # an intersection. The left exit is the sole spatial timing correction.
    mom = [f[:,:,0].copy() for f in islice(decoded(MOMMY,"gray"),48)]
    overlap, any_alpha_overlap, yellow_visible, ious = [], [], [], []
    for i,(y,reference) in enumerate(zip(decoded(YELLOW,"gray"),decoded(GUIDE,"gray"),strict=True)):
        ya, gt = y[:,:,0] >= 128, reference[:,:,0] >= 128
        if ya.any():
            yellow_visible.append(i)
        if i <= 369 and (ya|gt).any():
            ious.append(float((ya&gt).sum()/(ya|gt).sum()))
        if i>=MOMMY_START:
            mm = mom[i-MOMMY_START]
            if (ya&(mm>=128)).any():
                overlap.append(i)
            if ((y[:,:,0]>0)&(mm>0)).any():
                any_alpha_overlap.append(i)
    assert not overlap and not any_alpha_overlap, (overlap,any_alpha_overlap)
    assert yellow_visible[0] == 10 and yellow_visible[-1] >= 424

    alpha_min,alpha_max,mixed,transparent,blank = 255,0,0,0,[]
    edge_alpha_bounds = []
    for i,frame in enumerate(decoded(VIDEO,"gray")):
        a=frame[:,:,0]
        lo,hi=int(a.min()),int(a.max())
        alpha_min,alpha_max=min(alpha_min,lo),max(alpha_max,hi)
        mixed += hi!=lo
        transparent += int(np.count_nonzero(a==0))
        if hi==0:
            blank.append(i)
        if i in captures:
            edge_alpha_bounds.append([i,lo,hi])
    assert i == 782 and alpha_min==0 and alpha_max==255 and mixed>700
    assert all(frame not in blank for cut in mommy_cuts for frame in (cut-1,cut))
    assert all(frame not in blank for cut in yellow_cuts[:-1] for frame in (cut-1,cut))
    assert np.median(ious)>.95

    report={
        "actual_ae_alpha_render":video,
        "review_video":{"width":review_video["width"],"height":review_video["height"],
                        "frames":int(review_video["nb_frames"]),"audio_start":float(review_audio["start_time"]),
                        "audio_duration":float(review_audio["duration"])},
        "alpha_min_max":[alpha_min,alpha_max],"mixed_alpha_frames":mixed,"transparent_fraction":transparent/(783*W*H),
        "fully_transparent_frames":blank,"sampled_alpha_bounds":edge_alpha_bounds,
        "yellow_cuts":yellow_cuts,"mommy_cuts":mommy_cuts,"handoff_intersection_frames":overlap,
        "handoff_nonzero_alpha_intersection_frames":any_alpha_overlap,
        "first_last_visible_yellow_frame":[yellow_visible[0],yellow_visible[-1]],
        "first_visible_mommy_frame":MOMMY_START+next(i for i,a in enumerate(mom) if (a>=128).any()),
        "ae_yellow_median_matte_iou_before_handoff":float(np.median(ious)),
        "ae_yellow_scored_frames":len(ious),
        "audio_alignment_to_source":audio_alignment(),
    }
    (QA/"render_verification_metrics.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="sampled_alpha_bounds"},indent=2))


if __name__=="__main__":
    main()
