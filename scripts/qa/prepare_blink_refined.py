"""Reconstruct lid colours from the surrounding head; no source artwork is changed."""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import spsolve
root=Path(__file__).resolve().parents[2]
out=root/'output/BS01-B01-R2-R2B-R1'
back=np.array(Image.open(root/'output/BS01-B01-R2-R2A/eye_backing.png').convert('RGBA'))
for side in ('left','right'):
    alpha=np.array(Image.open(root/f'output/BS01-B01-R2-R2B/matte_{side}_aa.png').convert('RGBA'))[:,:,3]
    mask=cv2.dilate((alpha>5).astype('uint8'),np.ones((7,7),np.uint8))>0
    ys,xs=np.where(mask); y0,y1=ys.min()-2,ys.max()+3; x0,x1=xs.min()-2,xs.max()+3
    m=mask[y0:y1,x0:x1]; rgb=back[y0:y1,x0:x1,:3].astype(float); coords=np.argwhere(m); ids=np.full(m.shape,-1,int); ids[m]=np.arange(len(coords))
    A=lil_matrix((len(coords),len(coords))); b=np.zeros((len(coords),3))
    for i,(y,x) in enumerate(coords):
        A[i,i]=4
        for dy,dx in ((-1,0),(1,0),(0,-1),(0,1)):
            yy,xx=y+dy,x+dx
            if m[yy,xx]: A[i,ids[yy,xx]]=-1
            else: b[i]+=rgb[yy,xx]
    A=A.tocsr()
    for c in range(3): rgb[:,:,c][m]=spsolve(A,b[:,c])
    patch=back.copy(); patch[y0:y1,x0:x1,:3]=np.clip(rgb,0,255).astype('uint8'); patch[:,:,3]=0
    feather=cv2.GaussianBlur(mask.astype('float32'),(0,0),1.3)
    patch[:,:,3]=np.uint8(np.clip(feather*255,0,255))
    Image.fromarray(patch).save(out/f'eyelid_{side}.png')
# Soft, restrained blue contours, transparent everywhere else. Supersampling gives smooth curves.
for style in ('A','B'):
    im=Image.new('RGBA',(2400*2,1800*2)); d=ImageDraw.Draw(im)
    for x1,x2,y,arc in [(891,1038,841,12),(1404,1545,895,11)]:
        pts=[]
        for i in range(101):
            t=i/100; yy=y+(arc if style=='A' else -arc*1.5)*4*t*(1-t); pts.append((round((x1+(x2-x1)*t)*2),round(yy*2)))
        d.line(pts,fill=(7,65,105,115),width=6,joint='curve')
    im.resize((2400,1800),Image.Resampling.LANCZOS).save(out/f'contour_{style}.png')
