#!/usr/bin/env python3
"""Compare A01 Illustrator PNG exports without changing alignment or source artwork."""
import json
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont
import numpy as np
root=Path(__file__).resolve().parents[2]; out=root/'output/BS01-A01'
inv=json.loads((root/'output/BS01-A00/inventory.json').read_text(encoding='utf-8-sig')); objs={o['id']:o for o in inv['objects']}; base=objs['L1/p0']; names=['small smile','open teeth','narrow','oval','wide smile']
def image(name):
 im=Image.open(out/name).convert('RGBA')
 if im.getchannel('A').getbbox() is None: raise ValueError('Transparent render contains no artwork: '+name)
 return im
def diff(a,b):
 a=np.array(a,dtype=np.int16); b=np.array(b,dtype=np.int16)
 # Treat RGB under fully transparent pixels as irrelevant.
 a[:,:,:3][a[:,:,3]==0]=0; b[:,:,:3][b[:,:,3]==0]=0
 d=np.abs(a-b); changed=np.any(d!=0,axis=2)
 return {'changed_pixels':int(changed.sum()),'total_pixels':int(changed.size),'max_channel_delta':int(d.max()),'mean_absolute_channel_delta':float(d.mean()),'alpha_changed_pixels':int(np.count_nonzero(d[:,:,3]))}
report={'master':'L1/p0','units':'Illustrator points; offsets are variant minus master','comparisons':[]}
masterbody=image('body_source_0.png')
font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',16)
contact=Image.new('RGB',(1200,5*330),'white'); cd=ImageDraw.Draw(contact)
compare=Image.new('RGB',(1200,5*400),'white'); dd=ImageDraw.Draw(compare)
for i in range(5):
 src=image(f'expression_source_{i}.png'); prep=image(f'expression_master_{i}.png'); body=image(f'body_source_{i}.png'); clone=image(f'body_original_{i}.png')
 p=objs[f'L1/p{i}']; off=[p['visible_bounds'][0]-base['visible_bounds'][0],p['visible_bounds'][1]-base['visible_bounds'][1]]
 ac=[v for v in inv['objects'] if v['parent']==base['id']]; bc=[v for v in inv['objects'] if v['parent']==p['id']]
 maxdev=max(abs(a['visible_bounds'][k]-(b['visible_bounds'][k]-off[k%2])) for a,b in zip(ac,bc) for k in range(4))
 report['comparisons'].append({'body':p['id'],'mouth':'L0/p'+str(i),'name':names[i],'offset_xy':off,'child_types_match':[a['type'] for a in ac]==[b['type'] for b in bc],'max_normalized_child_bounds_delta_pt':maxdev,'original_body_vs_master':diff(masterbody,body),'original_body_vs_duplicated_body':diff(body,clone),'original_expression_vs_prepared':diff(src,prep)})
 for j,im in enumerate((src,prep)):
  white=Image.new('RGBA',im.size,'white'); white.alpha_composite(im); tile=white.convert('RGB').resize((600,300)); contact.paste(tile,(j*600,i*330+24)); cd.text((j*600+10,i*330+3),f'{names[i]}: '+('source' if j==0 else 'prepared master'),font=font,fill='black')
 # Enlarged mouth and tail/fin crops from source and prepared; both images share coordinates.
 for j,im in enumerate((src,prep)):
  white=Image.new('RGBA',im.size,'white'); white.alpha_composite(im); im=white.convert('RGB')
  for k,crop in enumerate(((720,200,1050,410),(100,90,450,440),(560,10,780,450))):
   part=im.crop(crop); part.thumbnail((195,340)); compare.paste(part,(j*600+k*200,i*400+35))
  dd.text((j*600+5,i*400+5),f'{names[i]}: '+('source' if j==0 else 'prepared')+' | mouth, tail, fin',font=font,fill='black')
contact.save(out/'side_expression_contact_sheet.png'); compare.save(out/'side_original_comparison.png'); (out/'body_registration_report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
