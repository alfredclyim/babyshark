#!/usr/bin/env python3
"""Measure front artwork comparisons and generate a compact preliminary contact sheet."""
from pathlib import Path
import json
import numpy as np
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[2]
out = root / 'output/BS01-B01'
names = ['smile', 'wide teeth', 'oval', 'narrow', 'downturned teeth', 'small smile', 'open teeth']
report=[]
sheet=Image.new('RGB',(1400,7*250),'white'); draw=ImageDraw.Draw(sheet)
for i,name in enumerate(names):
    original=Image.open(out/f'original_{i}.png').convert('RGBA')
    prepared=Image.open(out/f'prepared_{i}.png').convert('RGBA')
    body=Image.open(out/f'body_{i}.png').convert('RGBA')
    mouth=Image.open(out/f'mouth_{i}.png').convert('RGBA')
    reconstructed=Image.alpha_composite(body,mouth)
    a=np.asarray(original,dtype=np.int16); b=np.asarray(prepared,dtype=np.int16); c=np.asarray(reconstructed,dtype=np.int16)
    d=np.abs(a-b); z=np.abs(b-c)
    report.append(dict(name=name,source_vs_prepared_changed_pixels=int(np.any(d,axis=2).sum()),source_vs_prepared_alpha_pixels=int((d[:,:,3]>0).sum()),source_vs_prepared_mean_channel_difference=float(d.mean()),reconstruction_changed_pixels=int(np.any(z,axis=2).sum()),reconstruction_alpha_pixels=int((z[:,:,3]>0).sum()),reconstruction_max_difference=int(z.max())))
    draw.text((10,i*250+5),f'{i}: {name}  |  source original (left) / prepared (right)',fill='black')
    for k,img in enumerate((original,prepared)):
        canvas=Image.new('RGBA',img.size,(230,230,230,255)); canvas.alpha_composite(img); canvas.convert('RGB').thumbnail((675,225));
        canvas=canvas.convert('RGB');canvas.thumbnail((675,225));sheet.paste(canvas,(k*700,i*250+25))
sheet.save(out/'original_prepared_comparison.png')
(out/'artwork_metrics.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
