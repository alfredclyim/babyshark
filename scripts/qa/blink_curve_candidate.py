"""Offline visual prototype only; does not modify or validate the AE rig."""
from pathlib import Path
import math
import numpy as np
import cv2
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'output/BS01-B01-R2-R2B-R1'
OUT = ROOT / 'output/BS01-B01-R2-R2C_candidate'
base = Image.open(SOURCE / 'qa_frames/closure_0.png').convert('RGBA')
lids = [Image.open(SOURCE / f'eyelid_{side}.png').convert('RGBA') for side in ('left', 'right')]
contour = Image.open(SOURCE / 'contour_A.png').convert('RGBA').crop((0, 100, 2400, 1700))

def pose(amount):
    result = base.copy()
    if amount <= 0:
        return result
    for lid, (x1, x2, top, bottom) in zip(lids, [(850, 1075, 650, 900), (1360, 1590, 690, 950)]):
        # A deeper curved leading edge; this is a visual hypothesis, not AE artwork.
        y = top + (bottom - top) * amount
        depth = 60 * math.sin(math.pi * amount)
        points = [(x1, 0), (x2, 0)]
        points += [(round(x2 - (x2-x1)*i/100), round(y + depth*4*(i/100)*(1-i/100))) for i in range(101)]
        mask = Image.new('L', base.size)
        ImageDraw.Draw(mask).polygon(points, fill=255)
        rgba = np.asarray(lid).copy()
        rgba[:, :, 3] = (rgba[:, :, 3].astype(np.uint16) * np.asarray(mask).astype(np.uint16) // 255).astype(np.uint8)
        result = Image.alpha_composite(result, Image.fromarray(rgba))
    if amount > .85:
        rgba = np.asarray(contour).copy()
        rgba[:, :, 3] = (rgba[:, :, 3].astype(float) * min(1, (amount-.85)/.15)).astype(np.uint8)
        result = Image.alpha_composite(result, Image.fromarray(rgba))
    return result

def review_frame(im):
    # Match the original comp framing: 2400x1600 artwork at 60% in 1920x1080.
    im = im.resize((1440, 960), Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (1920, 1080), (0, 0, 0, 255))
    canvas.alpha_composite(im, (240, 60))
    return canvas.convert('RGB')

OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'staging_frames').mkdir(exist_ok=True)
for frame in range(120):
    cycle = frame - 27 if frame < 70 else frame - 75
    if 0 <= cycle <= 4:
        amount = (1-math.cos(math.pi*cycle/4))/2
    elif 4 < cycle <= 9:
        amount = (1+math.cos(math.pi*(cycle-4)/5))/2
    else:
        amount = 0
    review_frame(pose(amount)).save(OUT / 'staging_frames' / f'frame_{frame:04d}.png')
sheet = Image.new('RGB', (600*5, 290), '#292d32')
draw = ImageDraw.Draw(sheet)
for i, amount in enumerate([0, .25, .5, .75, 1]):
    crop = pose(amount).crop((780, 610, 1660, 1000)).convert('RGB')
    crop.thumbnail((600, 255))
    sheet.paste(crop, (600*i, 30))
    draw.text((600*i+8, 8), f'Candidate {int(amount*100)}%', fill='white')
sheet.save(OUT / 'candidate_contact_sheet.png')
