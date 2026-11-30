#!/usr/bin/env python3
"""Overlay Illustrator inventory bounds on a local PDF rendering of the side sheet."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
root = Path(__file__).resolve().parents[2]
out = root / 'output/BS01-A00'
data = json.loads((out/'inventory.json').read_text(encoding='utf-8-sig'))
items = {x['id']: x for x in data['objects']}
base = Image.open(root/'output/side_sheet.png').convert('RGBA')
width,height = base.size
left,top,right,bottom = data['artboards'][0]['rect']
def box(bounds):
    l,t,r,b = bounds
    return ((l-left)*width/(right-left), (top-t)*height/(top-bottom), (r-left)*width/(right-left), (top-b)*height/(top-bottom))
overlay = Image.new('RGBA',base.size)
draw = ImageDraw.Draw(overlay)
font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',16)
draw.rectangle((1,1,width-2,height-2),outline=(35,35,35,255),width=3)
labels=[('L1/p4','L0/p4','wide tooth smile'),('L1/p0','L0/p0','small tooth smile'),('L1/p3','L0/p3','oval'),('L1/p2','L0/p2','narrow'),('L1/p1','L0/p1','open teeth')]
for body,mouth,label in labels:
    b=box(items[body]['visible_bounds']); m=box(items[mouth]['visible_bounds'])
    draw.rectangle(b,outline=(0,100,220,255),width=3)
    draw.rectangle(m,outline=(225,50,30,255),width=3)
    text=f'{body}  |  {mouth}: {label}'
    x,y=b[0],max(2,b[1]-21)
    bb=draw.textbbox((x,y),text,font=font)
    draw.rectangle((bb[0]-2,bb[1]-2,bb[2]+2,bb[3]+2),fill=(255,255,255,230))
    draw.text((x,y),text,font=font,fill=(0,40,100,255))
base=Image.alpha_composite(base,overlay).convert('RGB')
base.save(out/'annotated_artwork.png')
overlay.save(out/'diagnostic_overlay.png')
