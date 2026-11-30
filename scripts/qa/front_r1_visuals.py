#!/usr/bin/env python3
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np,json
r=Path(__file__).resolve().parents[2];out=r/'output/BS01-B01-R1';base=r/'output/BS01-B01';j=json.loads((r/'output/BS01-A01/front_inventory.json').read_text());o={x['id']:x for x in j['objects']};bb=o['L1/p0']['visible_bounds'];bg=Image.new('RGBA',(2400,1600),(238,238,238,255));bg.alpha_composite(Image.open(base/'prepared_0.png').convert('RGBA')); im=bg.convert('RGB');draw=ImageDraw.Draw(im);font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',32)
for n,label,color in [(5,'left iris: p5', '#ff55aa'),(4,'right iris: p4','#ff55aa'),(6,'left eye: p6','#ffff33'),(8,'right eye: p8','#ffff33'),(10,'left fin: p10','#21cf51'),(13,'right fin: p13','#21cf51'),(14,'dorsal: p14','#00caff'),(9,'head mesh: p9','#ff9e30'),(7,'belly mesh: p7','#bd8bff')]:
 b=o[f'L1/p0/p{n}']['visible_bounds'];box=[round(4*(110+b[0]-bb[0])),round(4*(50+bb[1]-b[1])),round(4*(110+b[2]-bb[0])),round(4*(50+bb[1]-b[3]))];draw.rectangle(box,outline=color,width=5);draw.text((box[0],max(0,box[1]-32)),label,font=font,fill=color)
# Bounding-box proxies, not validated joints
for x,y in [(246,212),(332,216)]:
 x*=4;y*=4;draw.ellipse((x-14,y-14,x+14,y+14),fill='#ff3333');draw.line((x-24,y,x+24,y),fill='#fff',width=4);draw.line((x,y-24,x,y+24),fill='#fff',width=4)
im.resize((1200,800)).save(out/'component_boundary_overlay.png')
frames=[Image.open(out/'STATIC_frames'/f'frame_{i:04}.png').convert('RGBA') for i in range(7)];sheet=Image.new('RGB',(1800,850),'white');d=ImageDraw.Draw(sheet)
for i,fr in enumerate(frames):
 crop=fr.crop((750,800,1550,1350));bg=Image.new('RGBA',crop.size,(235,235,235,255));bg.alpha_composite(crop);bg=bg.convert('RGB');bg.thumbnail((450,300));sheet.paste(bg,((i%4)*450,(i//4)*400+35));d.text(((i%4)*450+10,(i//4)*400+8),f'Expression {i}',fill='black')
sheet.save(out/'mouth_alignment_detail.png')
