#!/usr/bin/env python3
"""Measure R1 raster registration and produce review overlays; inputs remain local."""
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np, json
R=Path(__file__).resolve().parents[2]; O=R/'output/BS01-A02-R1'; A=R/'output/BS01-A02'
names=['MOUTH_SMALL_SMILE','MOUTH_OPEN_TEETH','MOUTH_NARROW','MOUTH_OVAL','MOUTH_WIDE_SMILE']
def rgba(p): return Image.open(p).convert('RGBA')
def delta(a,b):
 x=np.asarray(a).astype('int16'); y=np.asarray(b).astype('int16'); d=np.abs(x-y)
 return {'changed_pixels':int(np.any(d,axis=2).sum()),'mean_abs_channel':float(d.mean()),'max_channel':int(d.max()),'alpha_changed_pixels':int((d[:,:,3]>0).sum())}
report={'reconstruction':{},'neutral_workflows':{},'motion':{}}
for scale in [2,4]:
 body=rgba(O/f'BODY_MASTER_{scale}x.png')
 for n in names:
  rec=Image.alpha_composite(body,rgba(O/f'{n}_{scale}x.png')); direct=rgba(O/f'COMPOSITE_{n}_{scale}x.png')
  report['reconstruction'][f'{n}_{scale}x']=delta(rec,direct)
ref=rgba(O/'COMPOSITE_MOUTH_SMALL_SMILE_4x.png').resize((600,300),Image.Resampling.LANCZOS)
for n,p in [('illustrator_import',A/'neutral_ae_full.png'),('png_layers',O/'neutral_png_workflow.png')]:report['neutral_workflows'][n]=delta(rgba(p),ref)
for v in ['SUBTLE','MEDIUM','EXPRESSIVE']:
 folder=O/f'V1_{v}_frames'; frames=[rgba(folder/f'frame_{i:04}.png') for i in range(60)]
 report['motion'][v]={'frames':len(frames),'boundary_step':delta(frames[59],frames[0]),'first_step':delta(frames[0],frames[1]),'half_cycle':delta(frames[0],frames[15]),'edge_pixels':max(int((np.asarray(f)[:,:,3][[0,-1],:]>0).sum()+(np.asarray(f)[:,:,3][:,[0,-1]]>0).sum()) for f in frames)}
(O/'metrics.json').write_text(json.dumps(report,indent=2)+'\n')
def bg(im,col):
 out=Image.new('RGBA',im.size,col);out.alpha_composite(im);return out.convert('RGB')
def title(canvas,xy,text):ImageDraw.Draw(canvas).text(xy,text,fill='black')
canvas=Image.new('RGB',(1200,680),'white')
for i,(label,p) in enumerate([('Illustrator reference 4x, downsampled',None),('AE Illustrator import, 600px',A/'neutral_ae_full.png'),('AE separate 4x PNG layers, 600px',O/'neutral_png_workflow.png')]):
 im=ref if p is None else rgba(p);x=(i%2)*600;y=(i//2)*340;title(canvas,(x+8,y+5),label);canvas.paste(bg(im,'#eeeeee'),(x,y+25))
canvas.save(O/'artwork_resolution_comparison.png')
pins=[(108.56,157.67),(155.08,157.67),(232.62,160.25),(323.09,168.01),(431.65,175.76)]
can=Image.new('RGB',(900,540),'white'); base=rgba(O/'BODY_MASTER_2x.png').resize((900,450),Image.Resampling.LANCZOS);can.paste(bg(base,'#e5e5e5'),(0,60));d=ImageDraw.Draw(can);d.text((12,12),'Actual Puppet pin positions: 600 x 300 composition coordinates',fill='black');
for i,(x,y) in enumerate(pins,1):
 x*=1.5;y=y*1.5+60;d.ellipse((x-6,y-6,x+6,y+6),fill='#ffdf00',outline='black',width=2);d.text((x+8,y-18),str(i),fill='black')
can.save(O/'puppet_pin_overlay.png')
can=Image.new('RGB',(1200,680),'white')
for i,(frame,color,label) in enumerate([(0,'#f5f5f5','frame 0 / light'),(15,'#f5f5f5','frame 15 / light'),(0,'#191919','frame 0 / dark'),(15,'#191919','frame 15 / dark')]):
 x=i%2*600;y=i//2*340;title(can,(x+8,y+5),label);can.paste(bg(rgba(O/f'V1_MEDIUM_frames/frame_{frame:04}.png'),color),(x,y+25))
can.save(O/'edge_inspection.png')
print(json.dumps(report,indent=2))
