#!/usr/bin/env python3
from pathlib import Path
from PIL import Image,ImageDraw,ImageFilter
import json,numpy as np
r=Path(__file__).resolve().parents[2]; out=r/'output/BS01-B01-R1'; base=r/'output/BS01-B01'
frames=[Image.open(out/'STATIC_frames'/f'frame_{i:04}.png').convert('RGBA') for i in range(7)]
mask=Image.new('L',(2400,1600),0)
for i in range(7):
 alpha=Image.open(base/f'mouth_{i}.png').convert('RGBA').getchannel('A');s=.963001 if i in (1,2,3,4) else 1;tx=2.648*4 if s!=1 else 0;ty=4.152*4 if s!=1 else 0
 transformed=alpha.transform(alpha.size,Image.Transform.AFFINE,(1/s,0,-tx/s,0,1/s,-ty/s),resample=Image.Resampling.BICUBIC)
 mask=Image.fromarray(np.maximum(np.asarray(mask),np.asarray(transformed)))
# Three pixel guard covers resampling kernel; region is constructed from independent mouth alpha, not frame differences.
mask=mask.filter(ImageFilter.MaxFilter(7)); mask=Image.fromarray((np.asarray(mask)>0).astype('uint8')*255);mask.save(out/'mouth_union_mask.png')
a=np.array(frames[0]);ma=np.asarray(mask)>0;rows=[];combined=np.zeros(a.shape[:2],dtype=bool)
for i,im in enumerate(frames):
 b=np.array(im); diff=np.any(a!=b,axis=2);outside=diff&~ma;combined|=outside
 rows.append({'index':i,'changed_total':int(diff.sum()),'outside_mouth':int(outside.sum()),'alpha_changed_outside':int(((a[:,:,3]!=b[:,:,3])&~ma).sum()),'nontransparent_pixels':int((b[:,:,3]>0).sum())})
print(json.dumps(rows,indent=2));(out/'facial_stability_metrics.json').write_text(json.dumps(rows,indent=2))
ref=Image.new('RGBA',a.shape[1::-1],(220,220,220,255));ref.alpha_composite(frames[0]);vis=ref.convert('RGB');shade=np.asarray(vis).copy();shade[combined]=[255,0,0];Image.fromarray(shade).resize((1200,800)).save(out/'facial_stability_difference.png')
sheet=Image.new('RGB',(1800,1200),'white');draw=ImageDraw.Draw(sheet)
for i,im in enumerate(frames):
 bg=Image.new('RGBA',im.size,(230,230,230,255));bg.alpha_composite(im);bg=bg.convert('RGB');bg.thumbnail((600,400));sheet.paste(bg,((i%3)*600,(i//3)*400));draw.text(((i%3)*600+10,(i//3)*400+10),str(i),fill='black')
sheet.save(out/'seven_expression_comparison.png')
