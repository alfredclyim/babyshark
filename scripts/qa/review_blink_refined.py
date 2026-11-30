"""Create review sheets and print measurable checks for AE-rendered frames."""
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np, hashlib
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-B01-R2-R2B-R1'; q=out/'qa_frames'; old=root/'output/BS01-B01-R2-R2B/qa_frames'
def img(p): return Image.open(p).convert('RGBA')
def sheet(rows,path):
 w,h=600,290; canvas=Image.new('RGB',(w*len(rows[0]),h*len(rows)),'#292d32'); d=ImageDraw.Draw(canvas)
 for y,row in enumerate(rows):
  for x,(name,im) in enumerate(row):
   im=im.crop((780,610,1660,1000)).convert('RGB'); im.thumbnail((w,h-35)); canvas.paste(im,(x*w,y*h+30)); d.text((x*w+8,y*h+8),name,fill='white')
 canvas.save(path)
a=[img(q/f'closure_{i}.png') for i in range(5)]
sheet([[(str(i*25)+'% closure',im) for i,im in enumerate(a)]],out/'blink_contact_sheet.png')
sheet([[('Prototype '+str(i*25)+'%',img(old/f'closure_{i}.png')),('Refined '+str(i*25)+'%',a[i])] for i in (1,2,3,4)],out/'blink_before_after.png')
sheet([[('A: relaxed',a[4]),('B: cheerful',img(q/'cheerful.png'))]],out/'closed_eye_candidates.png')
base=np.array(a[0]); permit=np.zeros(base.shape[:2],bool);permit[630:900,850:1100]=True;permit[680:960,1350:1600]=True
for i,im in enumerate(a[1:],1):
 diff=np.any(base!=np.array(im),axis=2);print(f'closure {i*25}%: {diff.sum()} changed; {(diff & ~permit).sum()} outside')
ref=np.array(img(old/'closure_0.png')); diff=np.any(base!=ref,axis=2); print('open versus R2B:',diff.sum(),'outside:',(diff & ~permit).sum())
print('unique mouth renders:',len({hashlib.sha256((q/f'mouth_{i}.png').read_bytes()).hexdigest() for i in range(7)}))
