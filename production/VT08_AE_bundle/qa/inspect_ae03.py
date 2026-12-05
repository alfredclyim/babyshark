"""Check the rendered size comparison, transparent work area, and handoff."""
import json
import math
from statistics import median
from itertools import islice

import cv2 as cv
import numpy as np
from inspect_ae02 import QA as AE02_QA, ROOT, decoded, probe, proof

QA = ROOT / "qa/ae03"
yellow = QA / "AE03_yellow.mov"
mommy = AE02_QA / "VT08_AE02_mommy_alpha.mov"


def still(path, index):
    reader = decoded(path)
    try:
        return next(islice(reader, index, index+1))
    finally:
        reader.close()


def main():
    config = json.loads((ROOT/"data/ae03_character_scale.json").read_text())
    baby, mom = (config["characters"][name]["samples"] for name in ("baby","mommy"))
    bw,bh = (median(row[i] for row in baby) for i in (1,2))
    mw,mh = (median(row[i] for row in mom) for i in (1,2))
    scale = .70*math.sqrt(mw*mh/(bw*bh))
    cols = []
    for path, frame, text in ((yellow,152,"Yellow Baby | 70% target"), (mommy,90,"Purple Mommy | 100% reference")):
        image = proof(still(path,frame))[145:585,380:900].copy()
        cv.rectangle(image,(0,0),(519,31),(28,28,28),-1)
        cv.putText(image,text,(12,22),0,.65,(255,255,255),1,cv.LINE_AA)
        cols.append(image)
    assert cv.imwrite(str(QA/"frontal_size_comparison.jpg"),np.hstack(cols))

    mom_reader = decoded(mommy,"gray")
    visible, collisions = [], []
    for i, a in enumerate(decoded(yellow,"gray")):
        if np.any(a>=128):
            visible.append(i)
        if 384<=i<432 and np.any((a>0)&(next(mom_reader)>0)):
            collisions.append(i)
    mom_reader.close()
    assert not collisions, collisions
    assert 8<=visible[0]<=13 and 422<=visible[-1]<=429, visible
    alphas = [(int(a.min()),int(a.max())) for a in decoded(QA/"AE03_alpha.mov","gray")]
    assert len(alphas)==783 and min(x[0] for x in alphas)==0 and max(x[1] for x in alphas)==255
    review = probe(QA/"AE03_review.mp4")
    video = next(s for s in review if s["codec_type"]=="video")
    audio = next(s for s in review if s["codec_type"]=="audio")
    assert video["nb_frames"]=="783" and video["duration"]=="32.625000" and float(audio["start_time"])==0
    results = {
        "baseline_median_body_px":{"baby":[bw,bh],"mommy":[mw,mh]},
        "applied_baby_scale":scale,
        "normalized_estimated_body_px":[scale*bw,scale*bh],
        "estimated_width_ratio":scale*bw/mw,"estimated_height_ratio":scale*bh/mh,
        "visible_yellow_frames":[visible[0],visible[-1]],"collision_frames":collisions,
        "render_frames":len(alphas),"alpha_range":[0,255],"review_seconds":32.625,
    }
    (QA/"scale_verification.json").write_text(json.dumps(results,indent=2)+"\n")
    print(json.dumps(results,indent=2))


if __name__=="__main__":
    main()
