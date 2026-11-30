#!/usr/bin/env python3
"""Flag silhouette irregularities and measure a fixed tail-region proxy for R3."""
from pathlib import Path
from PIL import Image,ImageDraw
from scipy.ndimage import binary_fill_holes, binary_closing, label
import numpy as np, json
root=Path(__file__).resolve().parents[2];o=root/'output/BS01-A02-R3';report={}; series={}
canvas=Image.new('RGB',(1200,750),'white');dr=ImageDraw.Draw(canvas)
for row,name in enumerate(['GENTLE','NATURAL','MUSICAL']):
 files=sorted((o/f'FINAL_{name}_frames').glob('frame_*.png'));assert len(files)==60,(name,len(files))
 frames=[np.asarray(Image.open(f).convert('RGBA')) for f in files]; metrics=[]
 for i,a in enumerate(frames):
  alpha=a[:,:,3]; mask=alpha>127; holes=binary_fill_holes(mask)&~mask;labs,n=label(holes);sizes=np.bincount(labs.ravel())[1:];roi=mask[120:510,80:310];ys,xs=np.nonzero(roi)
  tail_suspects=binary_closing(roi,structure=np.ones((3,3)),iterations=1)&~roi
  edge=int(np.count_nonzero(alpha[0])+np.count_nonzero(alpha[-1])+np.count_nonzero(alpha[:,0])+np.count_nonzero(alpha[:,-1])); metrics.append({'frame':i,'tail_region_width_px':int(xs.max()-xs.min()+1),'tail_centroid_y_px':float(ys.mean()+120),'hole_pixels':int(holes.sum()),'tail_close_candidate_pixels':int(tail_suspects.sum()),'largest_hole':int(sizes.max()) if len(sizes) else 0,'border_pixels':edge})
 widths=[x['tail_region_width_px'] for x in metrics]; ys=[x['tail_centroid_y_px'] for x in metrics];series[name]=(ys,widths)
 pairs=[]
 for i in range(60):
  a=frames[i].astype('int16');b=frames[(i+1)%60].astype('int16');pairs.append(float(np.abs(a-b).mean()))
 report[name]={'frames':metrics,'width_range_px':[min(widths),max(widths)],'centroid_y_range_px':[min(ys),max(ys)],'max_enclosed_hole_pixels':max(x['hole_pixels'] for x in metrics),'max_tail_close_candidate_pixels':max(x['tail_close_candidate_pixels'] for x in metrics),'max_largest_hole':max(x['largest_hole'] for x in metrics),'max_border_pixels':max(x['border_pixels'] for x in metrics),'boundary_mean_rgba_difference':pairs[-1],'max_adjacent_mean_rgba_difference':max(pairs),'method':'tail ROI x=80..309,y=120..509, alpha >127; width and centroid are whole-composite screen-coordinate proxies, including root rotation/bob, not tracked anatomy.'}
 for col,idx in enumerate([0,15,30,45]):
  im=Image.fromarray(frames[idx]).resize((300,150));bg=Image.new('RGBA',im.size,'#eee');bg.alpha_composite(im);canvas.paste(bg.convert('RGB'),(col*300,row*250+25));dr.text((col*300+4,row*250+5),f'{name} frame {idx}',fill='black')
chart=Image.new('RGB',(1200,640),'white');d=ImageDraw.Draw(chart);d.text((15,10),'Screen-space tail region proxies; includes root movement',fill='black')
colors={'GENTLE':'#147da0','NATURAL':'#d06724','MUSICAL':'#a43a80'}
for row,title in enumerate(['Centroid y (px)','Projected region width (px)']):
 values=[v for pair in series.values() for v in pair[row]];lo=min(values)-2;hi=max(values)+2;y0=60+row*280
 d.rectangle((70,y0,1140,y0+220),outline='#888');d.text((75,y0+5),title+' range %.1f - %.1f'%(lo,hi),fill='black')
 for name,pair in series.items():
  pts=[(70+i*1070/59,y0+220-(val-lo)/(hi-lo)*220) for i,val in enumerate(pair[row])];d.line(pts,fill=colors[name],width=3)
for i,name in enumerate(series):d.text((100+i*250,615),name,fill=colors[name])
chart.save(o/'tail_motion_analysis.png');canvas.save(o/'frame_contact_sheet.png');(o/'metrics.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:{x:v[x] for x in ['width_range_px','centroid_y_range_px','max_largest_hole','max_border_pixels','boundary_mean_rgba_difference']} for k,v in report.items()},indent=2))
