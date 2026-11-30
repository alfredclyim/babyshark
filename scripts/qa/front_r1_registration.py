#!/usr/bin/env python3
"""Register original front body landmarks by uniform scale and translation."""
import json
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[2]
out=root/'output/BS01-B01-R1'
j=json.loads((root/'output/BS01-A01/front_inventory.json').read_text())
objects={x['id']:x for x in j['objects']}
names=['smile','wide_teeth','oval','narrow','downturn_teeth','small_smile','open_teeth']
def landmarks(i):
 b=objects[f'L1/p{i}']['visible_bounds']
 def bb(p):
  q=objects[f'L1/p{i}/p{p}']['visible_bounds'];return [110+q[0]-b[0],50+b[1]-q[1],110+q[2]-b[0],50+b[1]-q[3]]
 def center(p):
  q=bb(p);return [(q[0]+q[2])/2,(q[1]+q[3])/2]
 head,belly,leftfin,rightfin=bb(9),bb(7),bb(10),bb(13)
 return {'left_eye_iris_bounds_center':center(5),'right_eye_iris_bounds_center':center(4),'head_left_bounds':[head[0],(head[1]+head[3])/2],'head_right_bounds':[head[2],(head[1]+head[3])/2],'belly_upper_bounds_center':[(belly[0]+belly[2])/2,belly[1]],'belly_lower_bounds_center':[(belly[0]+belly[2])/2,belly[3]],'left_fin_root_bounds_proxy':[leftfin[2],leftfin[1]],'right_fin_root_bounds_proxy':[rightfin[0],rightfin[1]]}
reference=landmarks(0);keys=list(reference); target=np.array([reference[k] for k in keys]); data=[]
for i,name in enumerate(names):
 pts=landmarks(i);src=np.array([pts[k] for k in keys]); sm=src.mean(axis=0);tm=target.mean(axis=0); scale=float(((src-sm)*(target-tm)).sum()/((src-sm)**2).sum()); trans=tm-scale*sm; residual=scale*src+trans-target
 data.append({'index':i,'name':name,'landmarks_canvas_points':pts,'uniform_scale':scale,'translation_points':trans.tolist(),'landmark_residual_points':{k:residual[n].tolist() for n,k in enumerate(keys)},'max_landmark_residual_points':float(np.linalg.norm(residual,axis=1).max())})
(out/'mouth_registration.json').write_text(json.dumps({'coordinate_system':'600x400 pt canvas, x right, y down; bounds-center and fin-root proxies, not mesh points','fit':'least-squares uniform scale and translation on listed body landmarks; applies equally to matching mouth; no rotation','variants':data},indent=2)+'\n')
print([(x['name'],round(x['uniform_scale'],6),[round(v,3) for v in x['translation_points']],round(x['max_landmark_residual_points'],3)) for x in data])
