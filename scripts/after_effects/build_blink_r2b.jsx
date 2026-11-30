#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName, out=new Folder(root+'/output/BS01-B01-R2-R2B'), logfile=new File(out.fsName+'/build.log');
 function log(s){logfile.open('a');logfile.writeln(s);logfile.close();}
 function find(n){for(var i=1;i<=app.project.numItems;i++){var q=app.project.item(i);if(q instanceof CompItem && q.name===n)return q;}throw Error('Missing '+n);}
 function setStatic(p,v){while(p.numKeys)p.removeKey(1);p.setValue(v);}
 try{
  app.open(new File(root+'/output/BS01-B01-R2-R2A/BlueShark_EyeRig.aep'));
  var art=find('FRONT_LOOK_ART').duplicate(); art.name='FRONT_BLINK_ART'; art.duration=4;
  for(var j=1;j<=art.numLayers;j++) art.layer(j).outPoint=4;
  var ctl=art.layer('EYE_CONTROL'), effects=ctl.property('ADBE Effect Parade');
  setStatic(effects.property('EYE_LOOK_X').property(1),0);setStatic(effects.property('EYE_LOOK_Y').property(1),0);
  var e=effects.addProperty('ADBE Slider Control');e.name='BLINK';var blink=e.property(1);
  var times=[0,0.90,1.00,1.133333,2.50,2.60,2.733333,3.99], vals=[0,0,100,0,0,100,0,0];
  for(var k=0;k<times.length;k++){blink.setValueAtTime(times[k],vals[k]);blink.setTemporalEaseAtKey(k+1,[new KeyframeEase(0,50)],[new KeyframeEase(0,50)]);}
  var sides=['left','right'], bounds=[[665,875],[709,929]];
  for(var s=0;s<2;s++){
   var side=sides[s], matte=art.layer('EYE_BOUNDARY_'+side.toUpperCase());
   matte.replaceSource(app.project.importFile(new ImportOptions(new File(out.fsName+'/matte_'+side+'_aa.png'))),false);
   var lid=art.layers.add(app.project.importFile(new ImportOptions(new File(out.fsName+'/eyelid_'+side+'.png'))));lid.name='EYELID_'+side.toUpperCase();lid.outPoint=4;
   var mask=lid.property('ADBE Mask Parade').addProperty('ADBE Mask Atom');
   mask.property('ADBE Mask Shape').expression='var b=clamp(thisComp.layer("EYE_CONTROL").effect("BLINK")("Slider"),0,100)/100; var y='+bounds[s][0]+'+('+bounds[s][1]+'-'+bounds[s][0]+')*b; createPath([[0,0],[2400,0],[2400,y],[0,y]],[],[],true);';
   lid.property('ADBE Transform Group').property('ADBE Opacity').expression='thisComp.layer("EYE_CONTROL").effect("BLINK")("Slider")<=0 ? 0 : 100';
  }
  var comp=app.project.items.addComp('FRONT_BLINK',1920,1080,1,4,30);var layer=comp.layers.add(art);layer.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);
  var look=art.duplicate();look.name='FRONT_BLINK_LOOK_ART';var fx=look.layer('EYE_CONTROL').property('ADBE Effect Parade'),x=fx.property('EYE_LOOK_X').property(1),y=fx.property('EYE_LOOK_Y').property(1);
  var kt=[0,0.6,1.4,2.1,3.0,3.9], xv=[0,-1,-1,1,1,0], yv=[0,0,1,1,-1,0];
  for(var t=0;t<kt.length;t++){x.setValueAtTime(kt[t],xv[t]);y.setValueAtTime(kt[t],yv[t]);}
  var lc=app.project.items.addComp('FRONT_BLINK_LOOK',1920,1080,1,4,30),ll=lc.layers.add(look);ll.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);
  app.project.save(new File(out.fsName+'/BlueShark_BlinkRig.aep'));log('SAVED');
  var dir=new Folder(out.fsName+'/early_frames');if(!dir.exists)dir.create();for(var f=24;f<=38;f++)comp.saveFrameToPng(f/30,new File(dir.fsName+'/frame_'+('0000'+f).slice(-4)+'.png'));log('EARLY_RENDERED');
 }catch(err){log('ERROR '+err.toString()+' line '+err.line);}
})();
