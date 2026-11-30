"""Derive eye-boundary mattes and inpainted head-colour eyelid overlays from R1 exports."""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
root = Path(__file__).resolve().parents[2]
out = root / 'output/BS01-B01-R2-R2B'
out.mkdir(parents=True, exist_ok=True)
back = np.array(Image.open(root/'output/BS01-B01-R2-R2A/eye_backing.png').convert('RGBA'))
for side, (x1,y1,x2,y2) in {'left':(850,650,1100,950),'right':(1300,680,1600,1000)}.items():
    src = np.array(Image.open(root/f'output/BS01-B01-R1/without_iris_{side}.png').convert('RGBA'))
    crop = src[y1:y2,x1:x2,:3].astype(float)
    # White-to-blue edge coverage, with the local blue estimated from the head.
    coverage = np.clip((crop.min(axis=2)-110)/140, 0, 1)
    binary = (coverage > .5).astype('uint8')
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    label = 1 + np.argmax(stats[1:,cv2.CC_STAT_AREA])
    contour = (labels == label).astype('uint8')
    support = cv2.dilate(contour, np.ones((3,3),np.uint8), iterations=2)
    alpha = np.zeros(back.shape[:2], dtype=np.uint8)
    alpha[y1:y2,x1:x2] = np.round(coverage*support*255).astype(np.uint8)
    rgba = np.full_like(back,255); rgba[:,:,3]=alpha
    Image.fromarray(rgba).save(out/f'matte_{side}_aa.png')
    # Fill the eye from neighbouring head artwork. Include a two-pixel edge apron.
    fillmask = np.zeros(back.shape[:2], dtype=np.uint8)
    fillmask[y1:y2,x1:x2] = cv2.dilate(contour,np.ones((3,3),np.uint8),iterations=3)*255
    rgb = cv2.inpaint(back[:,:,:3],fillmask,5,cv2.INPAINT_TELEA)
    lid = np.dstack((rgb,fillmask))
    Image.fromarray(lid).save(out/f'eyelid_{side}.png')
    print(side, 'boundary', cv2.boundingRect(contour), 'alpha intermediate', int(((alpha>0)&(alpha<255)).sum()))
