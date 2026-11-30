"""Build review sheets and measure rendered differences from the R2A rig."""
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
import hashlib
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-B01-R2-R2B'; q=out/'qa_frames'; prev=root/'output/BS01-B01-R2-R2A/qa_frames'
def image(p): return Image.open(p).convert('RGBA')
def sheet(rows,path):
    width=800; h=230; canvas=Image.new('RGB',(width*len(rows[0]),h*len(rows)), '#272b30'); draw=ImageDraw.Draw(canvas)
    for y,row in enumerate(rows):
        for x,(label,im) in enumerate(row):
            im=im.crop((780,610,1660,1000)).convert('RGB'); im.thumbnail((width,h-35)); canvas.paste(im,(x*width,y*h+30));draw.text((x*width+10,y*h+7),label,fill='white')
    canvas.save(path)
closures=[image(q/f'closure_{i}.png') for i in range(5)]
sheet([[(f'{i*25}% closure',im) for i,im in enumerate(closures)]],out/'blink_contact_sheet.png')
sheet([[('R2A threshold '+name,image(prev/f'gaze_{idx}.png')),('R2B antialiased '+name,image(q/f'gaze_{j}.png'))] for j,(name,idx) in enumerate([('neutral',4),('down',7),('down-right',8)])],out/'eye_matte_comparison.png')
sheet([[('R2A neutral',image(prev/'gaze_4.png')),('R2B neutral',closures[0])]],out/'neutral_comparison.png')
a=np.array(closures[0]); permit=np.zeros(a.shape[:2],bool);permit[630:900,850:1100]=True;permit[680:960,1350:1600]=True
for i,im in enumerate(closures[1:],1):
    b=np.array(im); d=np.any(a!=b,axis=2);print('closure',i*25,'changed',int(d.sum()),'outside eye regions',int((d & ~permit).sum()))
b=np.array(image(prev/'gaze_4.png')); d=np.any(a!=b,axis=2); print('neutral vs R2A',int(d.sum()),'outside',int((d & ~permit).sum()),'max diff',np.abs(a.astype(int)-b.astype(int)).max())
print('mouth unique',len({hashlib.sha256((q/f'mouth_{i}.png').read_bytes()).hexdigest() for i in range(7)}))
