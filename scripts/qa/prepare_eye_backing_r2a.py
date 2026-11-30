"""Prepare the two-eye backing and conservative eye mattes from R1 exports."""
from pathlib import Path
import numpy as np
from PIL import Image
root = Path(__file__).resolve().parents[2]
src = root / 'output/BS01-B01-R1'
out = root / 'output/BS01-B01-R2-R2A'
out.mkdir(parents=True, exist_ok=True)
a = np.array(Image.open(src / 'without_iris_left.png').convert('RGBA'))
b = np.array(Image.open(src / 'without_iris_right.png').convert('RGBA'))
a[:, 1200:] = b[:, 1200:]
Image.fromarray(a).save(out / 'eye_backing.png')
for side, (x1, y1, x2, y2) in [('left', (850, 650, 1100, 950)), ('right', (1300, 680, 1600, 1000))]:
    pixels = np.array(Image.open(src / f'without_iris_{side}.png').convert('RGBA'))
    mask = np.zeros(pixels.shape[:2], dtype='uint8')
    region = pixels[y1:y2, x1:x2]
    mask[y1:y2, x1:x2] = ((region[:, :, :3].min(2) > 245) & (region[:, :, 3] > 250)) * 255
    matte = Image.fromarray(mask)
    rgba = Image.new('RGBA', matte.size, (255, 255, 255, 0))
    rgba.putalpha(matte)
    rgba.save(out / f'matte_{side}.png')
