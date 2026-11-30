#!/usr/bin/env python3
"""Candidate bounding boxes and hypothetical pivots, not cut outlines."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-A01'
d=json.loads((root/'output/BS01-A00/inventory.json').read_text(encoding='utf-8-sig')); items={o['id']:o for o in d['objects']}; art=d['artboards'][0]['rect']; image=Image.open(root/'output/side_sheet.png').convert('RGBA'); w,h=image.size
l,t,r,b=art
def box(v):
 x,y,xx,yy=v; return ((x-l)*w/(r-l),(t-y)*h/(t-b),(xx-l)*w/(r-l),(t-yy)*h/(t-b))
master=items['L1/p0']['visible_bounds']; crop=tuple(round(x) for x in box(master)); pad=20; crop=(crop[0]-pad,crop[1]-pad,crop[2]+pad,crop[3]+pad)
base=image.crop(crop); overlay=Image.new('RGBA',base.size); draw=ImageDraw.Draw(overlay); font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',14)
for idx,color,label in [(12,(255,50,40,255),'p12 body + tail'),(11,(245,155,0,255),'p11 belly'),(10,(0,190,60,255),'p10 dorsal'),(9,(230,30,210,255),'p9 near fin'),(8,(0,160,220,255),'p8 far fin?'),(6,(120,60,240,255),'p6 eye')]:
 bb=box(items['L1/p0/p'+str(idx)]['visible_bounds']); bb=tuple(bb[i]-crop[i%2] for i in range(4)); draw.rectangle(bb,outline=color,width=3); draw.text((bb[0]+2,bb[1]+2),label,font=font,fill=color,stroke_width=2,stroke_fill='white')
Image.alpha_composite(base,overlay).convert('RGB').save(out/'component_boundary_overlay.png')
piv=Image.new('RGBA',base.size); pd=ImageDraw.Draw(piv)
# Proposals derived visually from the unmodified image; no rig or mesh split implied.
for x,y,label in [(0.24,0.51,'tail?'),(0.57,0.24,'dorsal'),(0.60,0.76,'near fin'),(0.20,0.70,'far fin?')]:
 px=pad+(crop[2]-crop[0]-2*pad)*x; py=pad+(crop[3]-crop[1]-2*pad)*y
 pd.ellipse((px-5,py-5,px+5,py+5),fill=(255,210,0,255),outline=(0,0,0,255),width=2); pd.text((px+7,py-12),label,font=font,fill=(0,0,0,255),stroke_width=2,stroke_fill='white')
Image.alpha_composite(base,piv).convert('RGB').save(out/'proposed_pivots.png')
