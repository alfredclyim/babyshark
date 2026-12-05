"""Generate native-resolution straight-alpha media plus editable AE source/transform map.
Run without flags to prepare MOVs; --manifest-only verifies timing without encoding.
"""
from pathlib import Path
import csv,json,math,subprocess,sys
import cv2 as c
import numpy as np
from mouth_art import sprites
R=Path(__file__).resolve().parents[1]; D=R/'data'; M=R/'media'; Q=R/'qa'; c.setNumThreads(2)
M.mkdir(exist_ok=True);Q.mkdir(exist_ok=True); ONLY='--manifest-only' in sys.argv
FPS=24;W,H=1280,720; start=16.;cue=19.76;beat=60/115.0016
names=['PS01','PT01','PV06_mouthless','PV07_mouthless','PV08_mouthless','PT02','PS02']; lengths=[36,54,66,68,73,54,48]
tracks=[None,None,'VT07E1R1_tracking.csv','VT07E3_PV07_tracking.csv','VT07E3_PV08_tracking.csv',None,None]
ranges=json.loads((D/'VT07F2_ranges.json').read_text());notes=['open','wide','open','round','round','round','round','round']
def key(f):
 b,g,r=c.split(f.astype(np.float32));a=np.clip((55-(g-np.maximum(b,r)))/45,0,1);m=np.uint8(a>.7);n,l,st,_=c.connectedComponentsWithStats(m);assert n>1
 m=np.uint8(l==1+np.argmax(st[1:,4]));a*=c.dilate(m,np.ones((5,5),np.uint8));d=c.distanceTransform(m,c.DIST_L2,5);rad=d.max();ys,xs=np.where(d>rad*.67);return a,np.array([xs.mean(),ys.mean(),rad])
def straight(f,a):
 ff=f.copy();b,g,r=c.split(ff);ff[:,:,1]=np.where(a<.99,np.minimum(g,np.maximum(b,r)),g);ff[a<=0]=0;return np.dstack((ff,np.round(a*255).astype(np.uint8)))
def encode(path,w,h,frames):
 p=subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','bgra','-s',f'{w}x{h}','-r','24','-i','-','-an','-c:v','prores_ks','-profile:v','4','-pix_fmt','yuva444p10le','-alpha_bits','16','-threads','2',str(path)],stdin=subprocess.PIPE);n=0
 try:
  for f in frames: assert f.shape==(h,w,4);p.stdin.write(np.ascontiguousarray(f).tobytes());n+=1
 finally:p.stdin.close()
 assert p.wait()==0,path
 j=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,pix_fmt,nb_frames,codec_name','-of','json',str(path)]))['streams'][0];assert 'yuva' in j['pix_fmt'] and int(j['nb_frames'])==n,j
 return j

def smooth(u):return u*u*(3-2*u)
def checker(f,a):
 yy,xx=np.indices(a.shape);bg=np.where((yy//32+xx//32)%2,170,110).astype(np.float32);return np.uint8(np.clip(f*a[:,:,None]+bg[:,:,None]*(1-a[:,:,None]),0,255))
def tile(f,label):
 t=c.resize(f,(320,180));c.putText(t,label,(8,18),0,.44,(255,255,255),1,c.LINE_AA);return t
def sheet(tiles,name,cols=3):
 while len(tiles)%cols:tiles.append(np.zeros_like(tiles[0]))
 assert c.imwrite(str(Q/name),np.vstack([np.hstack(tiles[k:k+cols]) for k in range(0,len(tiles),cols)]))
for name,s in sprites.items():assert c.imwrite(str(M/('mouth_'+name+'.png')),s)
old=list(csv.DictReader(open(D/'VT07F2_timeline.csv')));shots=[];idx=0;checks=[];tiles=[];err=0.;mom_bboxes=[]
# Keep the supplied F2 geometry authoritative across video decoders.
approved=json.loads((D/'ae_manifest.approved.json').read_text())
assert approved['version']=='VT08-AE-01' and approved['fps']==FPS
assert len(approved['shots'])==len(names)
decoder_scale_difference=0.
for k,(name,N,ab,track) in enumerate(zip(names,lengths,ranges,tracks)):
 cap=c.VideoCapture(str(R/'source/mommy'/f'{name}.mp4'));assert cap.isOpened() and abs(cap.get(c.CAP_PROP_FPS)-FPS)<.01;frames=[]
 while True:
  ok,f=cap.read()
  if not ok:break
  assert f.shape==(480,640,3);frames.append(f)
 cap.release();ids=np.rint(np.linspace(*ab,N)).astype(int);assert max(ids)<len(frames)
 out=M/(name+'_alpha.mov');p=encode(out,640,480,(straight(f,key(f)[0]) for f in frames)) if not ONLY else {'decoded_frames':len(frames)}
 stats={j:key(frames[j])[1] for j in set(ids)};med=np.median([stats[j] for j in ids],0);scale=112/med[2]
 rows=list(csv.DictReader(open(D/track))) if track else None;shot={'name':name,'media':'media/'+out.name,'original':'source/mommy/'+name+'.mp4','start_frame':idx,'frame_count':N,'source_count':len(frames),'frames':[]}
 approved_shot=approved['shots'][k]
 for field in ('name','media','original','start_frame','frame_count','source_count'):
  assert approved_shot[field]==shot[field],(name,field)
 assert len(approved_shot['frames'])==N
 for j,si in enumerate(ids):
  f=frames[si];time=start+idx/FPS;mouth=None;shape='native';gain=1.
  if rows:
   row=rows[si];shape='smile';rel=time-cue
   if 0<=rel<16*beat:
    q=(rel%(4*beat))/beat*2;shape=notes[min(7,int(q))];u=q%1
    if u>.84:shape='narrow'
    else:gain=.78+.22*math.sin(math.pi*min(1,u/.84))
   x,y,sx,sy,ang=[float(row[v]) for v in ['mouth_x','mouth_y','scale_x','scale_y','roll_deg']];rad=math.radians(ang);co,sn=math.cos(rad),math.sin(rad);A=np.array([[co*sx,-sn*sy*gain],[sn*sx,co*sy*gain]]);T=np.column_stack([A,np.array([x,y])-A@np.array([50,32])]);v=c.warpAffine(sprites[shape],T,(640,480));al=v[:,:,3:4].astype(np.float32)/255;f=np.uint8(np.round(f*(1-al)+v[:,:,:3]*al));mouth={'shape':shape,'position':[x,y],'scale':[100*sx,100*sy*gain],'rotation':ang}
  a,geo=key(f);u=j/max(1,N-1);cx=640.;cy=365.
  if k==0:cx=-240+880*smooth(u)
  if k==6:cx=640-880*smooth(u)
  wt=max(0,1-min(j,N-1-j)/10);anchor=med[:2]*(1-wt)+geo[:2]*wt;sc=scale*(1-wt)+112/geo[2]*wt
  row=old[idx];assert int(row['source_frame'])==si and row['mouth']==shape and abs(float(row['song_time'])-time)<1e-7
  frame=approved_shot['frames'][j]
  assert frame['source_frame']==si and bool(frame['mouth'])==bool(mouth),(name,j)
  if mouth:
   assert frame['mouth']['shape']==shape,(name,j)
   for field in ('position','scale','rotation'):
    assert np.allclose(frame['mouth'][field],mouth[field],rtol=0,atol=1e-9),(name,j,field)
  decoder_scale_difference=max(decoder_scale_difference,abs(sc-frame['scale']/100))
  anchor=frame['anchor'];cx,cy=frame['position'];sc=frame['scale']/100
  err=max(err,abs(float(row['scale'])-sc),abs(float(row['x'])-cx),abs(float(row['y'])-cy));mat=np.float32([[sc,0,cx-sc*anchor[0]],[0,sc,cy-sc*anchor[1]]])
  if idx<48:
   aa=c.warpAffine(a,mat,(W,H));ys,xs=np.where(aa>.5);mom_bboxes.append([int(xs.min()),int(ys.min()),int(xs.max()),int(ys.max())] if len(xs) else None)
  shot['frames'].append(frame)
  if j in (0,N//2,N-1):
   aa=c.warpAffine(a,mat,(W,H));fg=straight(f,a)[:,:,:3].astype(np.float32);pre=c.warpAffine(fg*a[:,:,None],mat,(W,H));yy,xx=np.indices((H,W));bg=np.where((yy//32+xx//32)%2,170,110).astype(np.float32);outf=np.uint8(np.clip(pre+bg[:,:,None]*(1-aa[:,:,None]),0,255));tiles.append(tile(outf,f'{name} | {time:.2f}s | src {si}'))
  idx+=1
 shots.append(shot);checks.append({'clip':name,**p});print('Prepared',name,len(frames),'frames',flush=True);del frames
assert idx==399 and err<1e-6,(idx,err);sheet(tiles,'mommy_alpha_review.jpg')
# Yellow proxy: reference-derived; never claim original green-screen quality.
proxy_n=432;proxy=M/'yellow_VT06_PROXY_alpha.mov';pp=None;first=-1;last=-1;overlap=[]
if not ONLY:
 cap=c.VideoCapture(str(R/'source/reference/VT06D8R1_preview.mp4'));assert cap.isOpened();empty=[]
 for i in [0,1,2,3,4,5,6,7,8,9,426,427,428,429,430,695,696,697,698,699,700,701]:
  cap.set(c.CAP_PROP_POS_FRAMES,i);ok,f=cap.read();assert ok;empty.append(f)
 bg=np.median(np.stack(empty),axis=0).astype(np.uint8);del empty;cap.set(c.CAP_PROP_POS_FRAMES,0);proxy_tiles=[]
 def proxy_frames():
  global last,first
  for i in range(proxy_n):
   ok,f=cap.read();assert ok,i;b,g,r=c.split(f.astype(np.int16));d=np.max(np.abs(f.astype(np.int16)-bg.astype(np.int16)),axis=2);m=np.uint8(d>30);m=c.morphologyEx(m,c.MORPH_CLOSE,np.ones((5,5),np.uint8));n,l,st,_=c.connectedComponentsWithStats(m);q=np.zeros(m.shape,np.uint8);seed=(r>130)&(g>100)&(r-b>45)&(g-b>35);counts=np.bincount(l[seed],minlength=n);counts[0]=0;j=counts.argmax()
   if counts[j]>4:
    q=np.uint8(l==j)*255;cs,_=c.findContours(q,c.RETR_EXTERNAL,c.CHAIN_APPROX_SIMPLE);q[:]=0;c.drawContours(q,cs,-1,255,-1)
   a=c.GaussianBlur(q,(3,3),.55).astype(np.float32)/255;ff=np.uint8(np.clip((f.astype(np.float32)-bg*(1-a[:,:,None]))/np.maximum(a[:,:,None],.02),0,255));ff[a<=0]=0;ys,xs=np.where(a>.5)
   if len(xs):
    if first<0:first=i
    last=i;mi=i-int(start*FPS)
    if 0<=mi<len(mom_bboxes) and mom_bboxes[mi]:
     bb=mom_bboxes[mi];xx=max(0,min(xs.max(),bb[2])-max(xs.min(),bb[0])+1);yy=max(0,min(ys.max(),bb[3])-max(ys.min(),bb[1])+1)
     if xx*yy>0:overlap.append({'frame':i,'time':i/FPS,'bbox_overlap_px':int(xx*yy)})
   if i in [0,12,24,48,100,150,220,300,360,390,410,420]:proxy_tiles.append(tile(checker(ff,a),f'Yellow proxy | {i/FPS:.2f}s'))
   yield np.dstack((ff,np.round(a*255).astype(np.uint8)))
 pp=encode(proxy,W,H,proxy_frames());cap.release();sheet(proxy_tiles,'yellow_proxy_review.jpg',4)
audio=R/'source/audio/Baby_shark_extended_2.mp3';duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(audio)]));manifest={'version':'VT08-AE-01','fps':FPS,'width':W,'height':H,'master_frames':math.ceil(duration*FPS),'audio':'source/audio/Baby_shark_extended_2.mp3','mommy_start_frame':int(start*FPS),'mommy_frame_count':idx,'shots':shots,'yellow_proxy':{'media':'media/'+proxy.name,'start_frame':0,'frame_count':proxy_n,'first_visible_frame':first,'last_visible_frame':last,'status':'PROVISIONAL flattened reference extraction; replace using original Yellow sources and frame maps'},'references':['source/reference/VT06D8R1_preview.mp4','source/reference/VT07F2_preview.mp4'],'mouth_shapes':sorted(sprites),'mouth_anchor':[50,32]};(D/'ae_manifest.json').write_text(json.dumps(manifest,separators=(',',':')))
report={'manifest_only':ONLY,'source_checks':checks,'yellow_proxy':pp,'mommy_timeline_frames':idx,'max_F2_transform_difference':err,'max_local_decoder_scale_difference':decoder_scale_difference,'audio_duration':duration,'yellow_first_last_visible_frame':[first,last],'possible_bbox_overlap_frames':overlap,'notes':['Yellow proxy is approximate.','Bounding-box overlap is not exact silhouette intersection.','AE execution/render pending local validation.','F2 beat-grid mouth timing retained; phoneme timing unverified.']};(Q/'prepare_report.json').write_text(json.dumps(report,indent=2));print('Done',idx,'max transform error',err,'yellow visible',first,last,'bbox overlap',len(overlap),flush=True)
