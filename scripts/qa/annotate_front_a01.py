#!/usr/bin/env python3
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-A01'
data=json.loads((out/'front_inventory.json').read_text(encoding='utf-8-sig'))
image=Image.open(root/'output/front_sheet.png').convert('RGBA'); w,h=image.size
left,top,right,bottom=data['artboards'][0]['rect']
def box(b):
 l,t,r,bt=b; return ((l-left)*w/(right-left),(top-t)*h/(top-bottom),(r-left)*w/(right-left),(top-bt)*h/(top-bottom))
overlay=Image.new('RGBA',image.size); draw=ImageDraw.Draw(overlay); font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',15)
draw.rectangle((1,1,w-2,h-2),outline=(30,30,30,255),width=3)
for obj in data['objects']:
 if obj['parent']=='L1' and obj['id'] in ['L1/p'+str(i) for i in range(7)]:
  b=box(obj['visible_bounds']); draw.rectangle(b,outline=(0,95,230,255),width=2); draw.text((b[0],max(0,b[1]-18)),obj['id'],font=font,fill=(0,40,150,255),stroke_width=2,stroke_fill=(255,255,255,255))
 if obj['parent']=='L0' and obj['id'] in ['L0/p'+str(i) for i in [0,1,2,3,4,5,14]]:
  b=box(obj['visible_bounds']); draw.rectangle(b,outline=(230,55,20,255),width=2); draw.text((b[0],b[3]+2),obj['id'],font=font,fill=(170,20,10,255),stroke_width=2,stroke_fill=(255,255,255,255))
Image.alpha_composite(image,overlay).convert('RGB').save(out/'front_annotated_artwork.png')
