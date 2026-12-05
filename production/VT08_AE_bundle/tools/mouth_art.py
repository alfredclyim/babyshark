import cv2 as c
import numpy as np
S=4; W=100; H=64
shapes=['smile','open','wide','round','narrow','smile']
def sprite(name):
 a=np.zeros((H*S,W*S,4),np.uint8); col=(77,10,155,255); dark=(37,12,68,255); tongue=(126,88,230,255)
 def poly(p,color):c.fillPoly(a,[np.int32(np.array(p)*S)],color,lineType=c.LINE_AA)
 def ell(x,y,rx,ry,color):c.ellipse(a,(int(x*S),int(y*S)),(int(rx*S),int(ry*S)),0,0,360,color,-1,c.LINE_AA)
 if name=='smile':
  x=np.linspace(-26,26,80); top=8*(1-(x/26)**2); bottom=top+3.7*(1-(x/26)**2); poly(np.vstack([np.c_[x+50,top+26],np.c_[x[::-1]+50,bottom[::-1]+26]]),col)
 else:
  rx,ry={'open':(22,12),'wide':(26,8),'round':(12,14),'narrow':(15,5)}[name]; ell(50,32,rx,ry,col);ell(50,32,rx-1.6,ry-1.5,dark)
  if ry>7:ell(50,32+ry*.48,rx*.54,ry*.28,tongue)
 return c.resize(a,(W,H),interpolation=c.INTER_AREA)
sprites={x:sprite(x) for x in set(shapes)}

for name,a in sprites.items():
    ys,xs=np.where(a[:,:,3]>100)
    sprites[name]=c.warpAffine(a,np.float32([[1,0,0],[0,1,32-(ys.min()+ys.max())/2]]),(W,H))
