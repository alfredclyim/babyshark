"""Measure AE-rendered facial states and create local review evidence."""
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
import hashlib
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-B01-R2-R2C-R1'; q=out/'qa_frames'
def read(p): return np.array(Image.open(p).convert('RGBA'))
def file(m,g,b): return q/f'm{m}_g{g}_b{b}.png'
base=read(file(0,4,0)); permit=np.zeros(base.shape[:2],bool);permit[630:960,850:1100]=True;permit[680:960,1350:1600]=True;permit[900:1300,850:1600]=True
fail=[]; blanks=[]
for m in range(7):
 for g in range(9):
  for b in range(3):
   path=file(m,g,b)
   if not path.exists(): fail.append((m,g,b,'missing'));continue
   a=read(path); diff=np.any(a!=base,axis=2); outside=int((diff & ~permit).sum())
   if outside: fail.append((m,g,b,outside))
   if not np.any(a[:,:,3]): blanks.append((m,g,b))
print('states',189-len([x for x in fail if x[3]=='missing']),'outside failures',len(fail),'blank',len(blanks));print('failures',fail)
for label,paths in [('mouth',[file(m,4,0) for m in range(7)]),('gaze',[file(0,g,0) for g in range(9)])]:print(label,'distinct',len({hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))
ref=read(root/'output/BS01-B01-R2-R2B-R1/qa_frames/closure_0.png');print('neutral changed pixels',np.any(base!=ref,axis=2).sum())
def sheet(rows,path):
 w,h=430,250; canvas=Image.new('RGB',(w*len(rows[0]),h*len(rows)), '#e9e9e6'); draw=ImageDraw.Draw(canvas)
 for y,row in enumerate(rows):
  for x,(label,p) in enumerate(row):
   im=Image.open(p).convert('RGBA').crop((780,610,1660,1300)); im.thumbnail((w,h-30)); bg=Image.new('RGBA',im.size,'#e9e9e6');bg.alpha_composite(im);canvas.paste(bg.convert('RGB'),(x*w,y*h+25));draw.text((x*w+8,y*h+5),label,fill='black')
 canvas.save(path)
sheet([[(f'mouth {m} / blink {b*50}%',file(m,4,b)) for m in range(7)] for b in range(3)],out/'facial_contact_sheet.png')
sheet([[(f'gaze {g}',file(0,g,0)) for g in range(y*3,y*3+3)] for y in range(3)],out/'gaze_limits_comparison.png')
sheet([[('combined neutral',file(0,4,0)),('R2B-R1 neutral',root/'output/BS01-B01-R2-R2B-R1/qa_frames/closure_0.png')]],out/'original_neutral_comparison.png')
