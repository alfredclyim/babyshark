#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName, out=new Folder(root+'/output/BS01-B01-R2-R2A'), logFile=new File(out.fsName+'/build.log');
 function log(s){logFile.open('a');logFile.writeln(s);logFile.close();}
 try {
  app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); app.open(new File(root+'/output/BS01-B01-R1/BS01-B01-R1_BlueShark_Front.aep'));
  var original=null; for(var i=1;i<=app.project.numItems;i++)if(app.project.item(i) instanceof CompItem && app.project.item(i).name==='STATIC_SEVEN_EXPRESSIONS') original=app.project.item(i);
  if(!original)throw Error('Missing R1 composition');
  var art=original.duplicate(); art.name='FRONT_LOOK_ART'; art.duration=6; for(var j=1;j<=art.numLayers;j++)art.layer(j).outPoint=6;
  var mouth=art.layer('MOUTH_CONTROL').property('ADBE Effect Parade').property('MOUTH_INDEX').property(1); while(mouth.numKeys)mouth.removeKey(1); mouth.setValue(0);
  function footage(path){return app.project.importFile(new ImportOptions(new File(path)));}
  art.layer('BODY_MASTER').replaceSource(footage(out.fsName+'/eye_backing.png'),false);
  var ctl=art.layers.addNull();ctl.name='EYE_CONTROL';ctl.outPoint=6;
  function slider(name,val){var e=ctl.property('ADBE Effect Parade').addProperty('ADBE Slider Control');e.name=name;e.property(1).setValue(val);return e.property(1);}
  slider('EYE_LOOK_X',0); slider('EYE_LOOK_Y',0); slider('EYE_LOOK_AMOUNT',100); var x=ctl.property('ADBE Effect Parade').property('EYE_LOOK_X').property(1), y=ctl.property('ADBE Effect Parade').property('EYE_LOOK_Y').property(1);
  function keys(p, data){for(var k=0;k<data.length;k++){p.setValueAtTime(data[k][0],data[k][1]);p.setTemporalEaseAtKey(k+1,[new KeyframeEase(0,70)],[new KeyframeEase(0,70)]);}}
  keys(x,[[0,0],[0.8,0],[1.2,-1],[1.8,-1],[2.2,1],[2.8,1],[3.2,0],[5.8,0]]);
  keys(y,[[0,0],[2.8,0],[3.2,-1],[3.8,-1],[4.2,1],[4.8,1],[5.2,0],[5.8,0]]);
  var sides=['left','right']; for(var s=0;s<2;s++){
   var iris=art.layers.add(footage(root+'/output/BS01-B01-R1/component_iris_'+sides[s]+'.png')); iris.name='IRIS_'+sides[s].toUpperCase(); iris.outPoint=6;
   iris.property('ADBE Transform Group').property('ADBE Position').expression='var c=thisComp.layer("EYE_CONTROL"); var a=clamp(c.effect("EYE_LOOK_AMOUNT")("Slider"),0,100)/100; var x=clamp(c.effect("EYE_LOOK_X")("Slider"),-1,1); var y=clamp(c.effect("EYE_LOOK_Y")("Slider"),-1,1); value+[x*12*a,y*10*a];';
   var matte=art.layers.add(footage(out.fsName+'/matte_'+sides[s]+'.png'));matte.name='EYE_BOUNDARY_'+sides[s].toUpperCase();matte.outPoint=6; iris.setTrackMatte(matte,TrackMatteType.ALPHA);
  }
  var comp=app.project.items.addComp('FRONT_LOOK',1920,1080,1,6,30), layer=comp.layers.add(art);layer.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);
  app.project.save(new File(out.fsName+'/BlueShark_EyeRig.aep')); log('SAVED');
  var dir=new Folder(out.fsName+'/preview_frames');if(!dir.exists)dir.create();for(var f=0;f<90;f++)comp.saveFrameToPng(f/30,new File(dir.fsName+'/frame_'+('0000'+f).slice(-4)+'.png'));log('PREVIEW_RENDERED');
 }catch(e){log('ERROR '+e.toString()+' line '+e.line);}
})();
