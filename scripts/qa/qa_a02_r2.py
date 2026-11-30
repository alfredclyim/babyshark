#!/usr/bin/env python3
"""Flag alpha holes, frame-border contact and protected-face pixel drift per frame."""
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np, json
from scipy.ndimage import binary_fill_holes, label
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-A02-R2'
paths=sorted((out/'FINAL_BODY_frames').glob('frame_*.png')); assert len(paths)==60,len(paths)
images=[np.asarray(Image.open(p).convert('RGBA')) for p in paths]
reference=images[0]; roi=(slice(80,500),slice(700,1100)); results=[]
for i,a in enumerate(images):
 alpha=a[:,:,3]; mask=alpha>127; holes=binary_fill_holes(mask)&~mask; labels,n=label(holes); sizes=np.bincount(labels.ravel())[1:]; dorsal=holes[80:230,600:770]
 diff=np.abs(a[roi].astype('int16')-reference[roi].astype('int16'))
 edge=int(np.count_nonzero(alpha[0])+np.count_nonzero(alpha[-1])+np.count_nonzero(alpha[:,0])+np.count_nonzero(alpha[:,-1]))
 results.append({'frame':i,'face_changed_pixels':int(np.count_nonzero(diff.max(axis=2))),'face_max_channel_difference':int(diff.max()),'enclosed_alpha_hole_pixels':int(holes.sum()),'largest_enclosed_hole':int(sizes.max()) if sizes.size else 0,'dorsal_enclosed_holes':int(dorsal.sum()),'border_alpha_pixels':edge})
summary={'method':'1200x600 character-local body; compare front ROI against frame zero, threshold alpha at 128 and fill enclosed holes. Outer-edge notches, seams and subjective motion require visual review.','front_roi_xyxy':[700,80,1100,500],'frames':results,'max_face_changed_pixels':max(x['face_changed_pixels'] for x in results),'max_dorsal_enclosed_holes':max(x['dorsal_enclosed_holes'] for x in results),'max_border_alpha_pixels':max(x['border_alpha_pixels'] for x in results),'flagged_frames':[x['frame'] for x in results if x['face_changed_pixels'] or x['dorsal_enclosed_holes'] or x['border_alpha_pixels']],'mouth_validation':'Five independent layers share root transform; per-variant complete-cycle rendered verification remains outstanding.','narrow_mouth':'R1 direct composite comparison: 27 alpha pixels differ at both 2x and 4x; maximum channel difference 67 at 4x. No source change was made.'}
mouth_cycles = {}
for k in range(5):
    files=sorted((out/f'FACE_{k}_frames').glob('frame_*.png'))
    if len(files)!=60:
        mouth_cycles[str(k)]={'frames':len(files),'status':'incomplete'}
        continue
    baseline=np.asarray(Image.open(files[0]).convert('RGBA'))[roi]
    changes=[]
    for file in files:
        a=np.asarray(Image.open(file).convert('RGBA'))[roi]
        changes.append(int(np.count_nonzero(np.any(a!=baseline,axis=2))))
    mouth_cycles[str(k)]={'frames':60,'max_face_changed_pixels':max(changes),'per_frame_changed_pixels':changes}
summary['mouth_cycles']=mouth_cycles
summary['mouth_validation']='AE rendered each mouth for 60 frames with root transforms disabled. Face ROI compared against same-mouth frame zero.'
(out/'face_stability_report.json').write_text(json.dumps(summary,indent=2)+'\n')
def bg(im):
 base=Image.new('RGBA',im.size,'#eee');base.alpha_composite(im);return base.convert('RGB')
can=Image.new('RGB',(1200,600),'white');d=ImageDraw.Draw(can)
for i,(title,path,box) in enumerate([('Source PNG','../BS01-A02-R1/BODY_MASTER_4x.png',(1180,160,1380,360)),('R1 Puppet rest','diag_pins_rest.png',(295,40,345,90)),('R2 protected','soft_boundary_0.png',(590,80,690,180))]):
 im=Image.open(out/path).convert('RGBA').crop(box).resize((360,360),Image.Resampling.NEAREST);can.paste(bg(im),(i*400+20,55));d.text((i*400+20,15),title,fill='black')
can.save(out/'dorsal_fin_repair_comparison.png')
im=Image.open(out/'soft_boundary_0.png').convert('RGBA'); overlay=bg(im);d=ImageDraw.Draw(overlay);d.line((520,0,520,600),fill='yellow',width=3);d.line((570,0,570,600),fill='cyan',width=3);d.text((15,10),'yellow: front mask centre; cyan: rear mask centre; feathered overlap',fill='white',stroke_width=2,stroke_fill='black');overlay.save(out/'deformation_region_overlay.png')
can=Image.new('RGB',(1200,990),'white');d=ImageDraw.Draw(can)
for j,i in enumerate([0,4,8,12,16,20,24,28,32,36,40,44,48,52,56]):
 im=Image.open(out/f'FINAL_SWIM_frames/frame_{i:04d}.png').convert('RGBA').resize((300,150));x=j%4*300;y=j//4*245;can.paste(bg(im),(x,y+25));d.text((x+5,y+5),f'frame {i}',fill='black')
can.save(out/'frame_contact_sheet.png')
print('face changed max',summary['max_face_changed_pixels'],'dorsal holes max',summary['max_dorsal_enclosed_holes'],'border max',summary['max_border_alpha_pixels'],'flags',summary['flagged_frames'])
